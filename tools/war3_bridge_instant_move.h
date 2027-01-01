/* One frame for camera, terrain, bounds and placement. The PositionWork prefix
   is consumed unchanged by BridgePositionQuery, including its group cleanup. */
typedef struct InstantMoveWork {
    PositionWork position;
    CameraWork camera;
    TerrainWork terrain;
    MapBoundsWork bounds;
    uint8_t bounds_padding[48];
    uint32_t width, height, px, py, preview, samples;
    float heights[16];
} InstantMoveWork;
_Static_assert(sizeof(InstantMoveWork) == 1912, "InstantMoveWork ABI");
__declspec(dllexport) const uint32_t instant_move_abi[3] = {0x242680A2u, 216u, 1912u};

static double MoveAbs(double x) { return x < 0 ? -x : x; }
static double MoveMax(double a, double b) { return a > b ? a : b; }
static uint32_t MoveBits(float value) {
    union { float value; uint32_t bits; } v;
    v.value = value;
    return v.bits;
}

/* The bridge has no C runtime. Reduce to [-pi/4, pi/4] before evaluating
   both series. Inputs are bounded camera angles in radians. */
static void MoveSinCos(double angle, double *s, double *c) {
    const double half_pi = 1.57079632679489661923;
    int k = (int)(angle / half_pi + (angle < 0 ? -0.5 : 0.5));
    double x = angle - k * half_pi;
    double sin_term = x, cos_term = 1, sine = x, cosine = 1;
    for (int i = 2; i <= 18; i += 2) {
        sin_term *= -x*x / (i*(i+1));
        cos_term *= -x*x / (i*(i-1));
        sine += sin_term;
        cosine += cos_term;
    }
    switch ((unsigned)k & 3) {
        case 0: *s = sine; *c = cosine; break;
        case 1: *s = cosine; *c = -sine; break;
        case 2: *s = -sine; *c = -cosine; break;
        default: *s = -cosine; *c = sine; break;
    }
}

static int MoveRay(InstantMoveWork *w, double *step) {
    CameraWork *cam = &w->camera;
    for (int i=0; i<3; ++i) {
        if (!(MoveAbs(cam->eye[i]) <= 1e6 && MoveAbs(cam->target[i]) <= 1e6 &&
              MoveAbs(cam->local_fields[i]) <= 1e6)) return 0;
    }
    for (int i=0; i<8; ++i) if (!(MoveAbs(cam->fields[i]) <= 1e6)) return 0;
    for (int i=0; i<4; ++i) if (!(MoveAbs(cam->margins[i]) <= 1e9)) return 0;
    const double tau = 6.28318530717958647692;
    for (int i=0; i<2; ++i) {
        double roll = MoveAbs(i ? cam->local_fields[2] : cam->fields[4]);
        if (MoveAbs(roll - (int)(roll / tau + 0.5) * tau) > 1e-5) return 0;
    }
    double fov = cam->fields[3], attack = cam->fields[2];
    if (!(fov > 0.1 && fov < tau / 2 - 0.1)) return 0;
    double sp, cp, sy, cy, sa, ca;
    MoveSinCos(attack, &sa, &ca);
    MoveSinCos(attack + cam->local_fields[0], &sp, &cp);
    MoveSinCos((double)cam->fields[5] + cam->local_fields[1], &sy, &cy);
    double scale = .0524*fov*fov*fov - .0283*fov*fov + 1.061*fov;
    double u = .4 + ((double)w->px / w->width - .5)*.6*((double)w->width / w->height);
    double v = .6*(1 - (double)w->py / w->height);
    double right = (u - .4)*scale, down = (.42625 - .1284*ca - v)*scale;
    double dx = cp*cy + right*sy + down*sp*cy;
    double dy = cp*sy - right*cy + down*sp*sy;
    double dz = sp - down*cp;
    if (dz*dz <= 1e-18*(dx*dx + dy*dy + dz*dz)) return 0;
    step[2] = (double)cam->target[2] - cam->eye[2];
    double distance = step[2]/dz;
    if (!(distance > 0 && MoveAbs(step[2]) > 1e-9)) return 0;
    step[0] = dx*distance;
    step[1] = dy*distance;
    return 1;
}

/* Same safeguarded secant and three stopping criteria as mouse_terrain.py.
   Squared distances avoid depending on a CRT sqrt implementation. */
static int MoveIntersection(InstantMoveWork *w, const double *step, double *x, double *y) {
    double time[16], residual[16], t = 1, limit = 1e300;
    double horizontal2 = step[0]*step[0] + step[1]*step[1];
    float *eye = w->camera.eye;
    for (int i=0; i<3; ++i) {
        if (!step[i]) continue;
        double edge = ((step[i] > 0 ? 1e6 : -1e6) - eye[i]) / step[i];
        if (edge < limit) limit = edge;
    }
    if (limit < 1) return 0;
    for (int i=0; i<16; ++i) {
        *x = eye[0] + step[0]*t;
        *y = eye[1] + step[1]*t;
        TerrainWork *terrain = &w->terrain;
        terrain->x_bits = MoveBits((float)*x);
        terrain->y_bits = MoveBits((float)*y);
        terrain->completed = 0;
        ReadTerrain(terrain);
        if (terrain->error || !terrain->completed) return 0;
        double z = CameraReal(terrain->z_bits);
        if (!(MoveAbs(z) <= 1e6)) return 0;
        w->heights[i] = (float)z;
        w->samples = i + 1;
        time[i] = t;
        double f = residual[i] = eye[2] + step[2]*t - z;
        if (f == 0) return 1;
        if (!i) {
            t = (z - eye[2])/step[2];
        } else {
            double difference = f - residual[i-1];
            double rise = f*(t - time[i-1]);
            if (MoveAbs(f) <= .05 && f*f*horizontal2 <= .0025*step[2]*step[2] &&
                difference && rise*rise*horizontal2 <= .0025*difference*difference) return 1;
            int a = i-1, b = i, bracket = 0;
            for (int j=0; j<=i; ++j) {
                for (int k=0; k<=i; ++k) {
                    if (time[j] < time[k] && (residual[j]<0) != (residual[k]<0) &&
                        (!bracket || time[k]-time[j] < time[b]-time[a])) {
                        a=j; b=k; bracket=1;
                    }
                }
            }
            double width = time[b]-time[a], denom = residual[b]-residual[a];
            double threshold = 1e-12*MoveMax(1, MoveMax(MoveAbs(residual[a]), MoveAbs(residual[b])));
            t = MoveAbs(denom) > threshold ? time[b]-residual[b]*width/denom :
                                            time[i]*(width >= 0 ? 2 : .5);
            if (bracket && (!(time[a]+width*.02 < t && t < time[b]-width*.02) || i%4==3))
                t = (time[a]+time[b])*.5;
        }
        if (!(MoveAbs(t) <= 1e300)) return 0;
        if (t <= 0) t = time[i]*.5;
        else if (t > limit) t = (time[i]+limit)*.5;
        for (int j=0; j<=i; ++j)
            if (MoveAbs(t-time[j]) <= 1e-12*MoveMax(1,MoveAbs(t))) return 0;
    }
    return 0;
}

__declspec(dllexport) uint64_t BridgeInstantMoveQuery(void) {
    InstantMoveWork *w = (InstantMoveWork *)g_dispatch->work;
    if (!w) return 0;
    PositionWork *p = &w->position;
    if (w->preview > 1 || w->samples || p->reserved_handler ||
        w->px >= w->width || w->py >= w->height ||
        w->width > 65536 || w->height > 65536 || p->expected_tls != g_dispatch->tls_value) {
        p->error = 80;
        return 0;
    }
    double step[3], x, y;
    ReadCamera(&w->camera);
    if (w->camera.error || !w->camera.completed || !MoveRay(w, step)) {
        p->error = 110;
        return 0;
    }
    if (!MoveIntersection(w, step, &x, &y)) {
        p->error = 111;
        return 0;
    }
    MapBoundsWork *b = &w->bounds;
    if (!ReadMapBounds(b)) { p->error = 112; return 0; }
    double left = CameraReal(b->min_x_bits) + 32., right = CameraReal(b->max_x_bits) - 32.;
    double bottom = CameraReal(b->min_y_bits) + 32., top = CameraReal(b->max_y_bits) - 32.;
    if (!(left < right && bottom < top)) { p->error = 112; return 0; }
    x = x < left ? left : x > right ? right : x;
    y = y < bottom ? bottom : y > top ? top : y;
    if (!(MoveAbs(x) <= 1e6 && MoveAbs(y) <= 1e6)) { p->error = 112; return 0; }
    p->x_bits = MoveBits((float)x);
    p->y_bits = MoveBits((float)y);
    if (w->preview) return 1;
    return BridgePositionQuery();
}

#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeInstantMoveTestRun(InstantMoveWork *w) {
    BridgeCommand command = {0};
    command.work = w;
    command.tls_value = w->position.expected_tls;
    g_dispatch = &command;
    uint64_t count = BridgeInstantMoveQuery();
    g_dispatch = NULL;
    return count;
}
#endif
