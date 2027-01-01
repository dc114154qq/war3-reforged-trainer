/* Current-build 24268 camera snapshot. */
typedef struct CameraWork {
    uint32_t (*target_x)(void), (*target_y)(void), (*target_z)(void);
    uint32_t (*eye_x)(void), (*eye_y)(void), (*eye_z)(void);
    uint32_t (*get_field)(uint64_t);
    uint64_t (*convert_field)(uint32_t);
    uint32_t (*get_margin)(uint32_t);
    int32_t (*screen_x)(void), (*screen_y)(void);
    void *expected_tls;
    float target[3], eye[3], fields[8], margins[4];
    uint32_t screen[2], changed, error, completed, reserved;
    float local_fields[3];
    uint8_t padding[52];
} CameraWork;
_Static_assert(sizeof(CameraWork) == 256, "CameraWork ABI");
__declspec(dllexport) const uint32_t camera_batch_abi[3] = {0x24268079u, 216u, 256u};
static float CameraReal(uint32_t bits){union{uint32_t bits;float value;}v;v.bits=bits;return v.value;}

static uint64_t ReadCamera(CameraWork *w) {
    uint32_t index;
    if (!w) return 0;
    if (w->expected_tls != g_dispatch->tls_value || !w->target_x || !w->target_y ||
        !w->target_z || !w->eye_x || !w->eye_y || !w->eye_z || !w->get_field ||
        !w->convert_field || !w->get_margin || !w->screen_x || !w->screen_y) {
        w->error = 100;
        return 0;
    }
    __try {
        w->target[0] = CameraReal(w->target_x()); w->target[1] = CameraReal(w->target_y()); w->target[2] = CameraReal(w->target_z());
        w->eye[0] = CameraReal(w->eye_x()); w->eye[1] = CameraReal(w->eye_y()); w->eye[2] = CameraReal(w->eye_z());
        for (index = 0; index < 8; ++index) {
            uint64_t field = w->convert_field(index);
            /* Zero is a valid camera-field enum, not an absent handle. */
            w->fields[index] = CameraReal(w->get_field(field));
        }
        /* 8/9/10 are local pitch/yaw/roll; 7 is the near clipping plane. */
        for (index = 0; index < 3; ++index)
            w->local_fields[index] = CameraReal(w->get_field(w->convert_field(index+8)));
        for (index = 0; index < 4; ++index) w->margins[index] = CameraReal(w->get_margin(index));
        w->screen[0] = (uint32_t)w->screen_x();
        w->screen[1] = (uint32_t)w->screen_y();
        w->changed = 1;
        w->completed = 1;
    } __except(EXCEPTION_EXECUTE_HANDLER) {
        w->error = GetExceptionCode();
        return 0;
    }
    return (uint64_t)w->screen[0] | ((uint64_t)w->screen[1] << 32);
}

__declspec(dllexport) uint64_t BridgeCameraQuery(void) {
    return ReadCamera((CameraWork *)g_dispatch->work);
}
