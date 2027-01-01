"""Read-only grouping. Never reuse native handles between public operations."""
from war3_protocols.panel_read import MAX_GROUPS


def supported(engine):
    check = getattr(engine, 'supports_panel_read', None)
    try:
        return callable(check) and check() is True
    except (OSError, ValueError):
        return False


def try_read(engine, refs, groups, *, strict_selection, panel):
    if not groups or len(groups) > MAX_GROUPS or not supported(engine):
        return None
    try:
        return engine.panel_read(refs, groups, strict_selection=strict_selection, panel=panel)
    except Exception as exc:
        # Only a verified, read-only rejection can return to per-field diagnostics.
        # Never hide a changed selection, lost context or uncertain cleanup.
        report = getattr(exc, 'report', None) or {}
        # A missing optional native or unsupported combined operation must
        # not disable the existing independent field readers on older builds.
        from war3_adapter.profile import ProfileError
        if (report.get('dispatch_attempted') is False and not report.get('dispatch')
                and (isinstance(exc.__cause__, ProfileError)
                     or str(exc).startswith('Missing native registrations: '))):
            return None
        failure = report.get('business_status') or {}
        if (failure.get('session_continuable') and failure.get('read_only_rejection')
                and failure.get('error') in (9, 10, 11)):
            return None
        dispatch = report.get('dispatch') or {}
        fault = dispatch.get('fault') or {}
        if (not panel and dispatch.get('cleanup_verified') is True
                and not dispatch.get('allocations_retained')
                and fault.get('code') == '0xc0000005' and fault.get('access') == 0):
            return None
        raise
