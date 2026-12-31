"""Install a verified portable build at the launching trainer's original path."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from war3_metadata import APP_VERSION

# 2.2.14 shipped before the explicit update handoff. Accept only the published
# binary and the two local catalog test builds, never a filename match alone.
LEGACY_DIGESTS = {
    '3dc2768d7dc8ff1f04b23da463d522c370efaf283036607666f63c97a0ab0647',
    'b646e05d7127c637aab3f35fb39ed99e358d85a08229ced0e46ef76fc8a82c78',
    '0e381080a8a972adfc032c1a462f37c95288e840fa3da7c5220b679766970ed4',
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def release_name(checksum):
    return f'War3ReforgedTrainer-v{APP_VERSION}-{checksum[:12].upper()}.exe'


def launcher_pid():
    # The one-file bootloader is our parent. Its creator is the updating UI,
    # which can already have exited by the time extraction finishes.
    import _winapi
    handle = _winapi.OpenProcess(0x1000, False, os.getppid())  # QUERY_LIMITED_INFORMATION
    try:
        info = (ctypes.c_size_t * 6)()  # PROCESS_BASIC_INFORMATION on x64
        query = ctypes.WinDLL('ntdll').NtQueryInformationProcess
        status = query(ctypes.c_void_p(handle), 0, ctypes.byref(info), ctypes.sizeof(info), None)
        return info[5] if status == 0 else 0
    finally:
        _winapi.CloseHandle(handle)


def legacy_target(source, pid):
    roots = [Path(os.environ.get('LOCALAPPDATA') or Path.home()), Path(tempfile.gettempdir())]
    for root in roots:
        folder = root / 'War3Trainer/log'
        for log in sorted(folder.glob(f'desktop-startup-*-pid{pid}.log'), reverse=True):
            try:
                with log.open(encoding='utf8') as stream:
                    data = json.loads(stream.readline(16384).split('startup_environment ', 1)[1])
                target = Path(data['executable'])
                if (data['pid'] == pid and data['app_version'] == '2.2.14' and data['frozen']
                        and data['exe_sha256'] in LEGACY_DIGESTS and target.parent == source.parent
                        and target != source and target.is_file() and digest(target) == data['exe_sha256']):
                    return target, data['exe_sha256']
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                continue
    return None


def handoff_environment(target, checksum):
    handoff = dict(pid=os.getpid(), name=target.name, old=digest(target), new=checksum,
                   safe='--safe-render' in sys.argv)
    return dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1', WAR3_UPDATE_FROM=json.dumps(handoff))


def replace_when_closed(pending, target, expected, retired=None):
    # A mapped EXE can be renamed on Windows even when replacing it directly
    # fails with ERROR_ACCESS_DENIED. Give normal shutdown a short head start.
    started = time.monotonic()
    deadline = started + 40
    while True:
        if target.is_symlink() or digest(target) != expected:
            raise ValueError('Trainer changed during installation')
        try:
            os.replace(pending, target)
            return
        except PermissionError:
            if retired is not None and time.monotonic() - started >= 1.5:
                try:
                    target.rename(retired)
                except PermissionError:
                    # A handle denying FILE_SHARE_DELETE blocks even a rename.
                    pass
                else:
                    try:
                        pending.rename(target)
                    except OSError:
                        retired.rename(target)
                        raise
                    return
            if time.monotonic() >= deadline:
                from war3_desktop_runtime import message
                if not message('原程序仍被占用。请关闭其他修改器窗口，然后点“是”重试。\n'
                               '点“否”取消本次替换。\n\n' + str(target), question=True):
                    raise InterruptedError('Update cancelled')
                deadline = time.monotonic() + 40
            time.sleep(.35)


def install(source, target, old, new, safe):
    if (source == target or target.parent != source.parent or target.suffix.lower() != '.exe'
            or target.is_symlink() or ':' in target.name or target.samefile(source)):
        raise ValueError('Invalid portable update destination')
    token = uuid.uuid4().hex
    backup = source.parent / f'.war3-{token}.bak'
    pending = source.parent / f'.war3-{token}.tmp'
    retired = source.parent / f'.war3-{token}.old'
    try:
        shutil.copyfile(source, pending)
        shutil.copyfile(target, backup)
        if digest(pending) != new or digest(backup) != old:
            raise ValueError('Update copy failed verification')
        replace_when_closed(pending, target, old, retired)
    except Exception:
        if target.exists():
            backup.unlink(missing_ok=True)
        raise
    finally:
        pending.unlink(missing_ok=True)
    try:
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1', WAR3_UPDATE_READY=token)
        if retired.exists():
            env['WAR3_RETIRED_SHA256'] = old
        args = [str(target)] + (['--safe-render'] if safe else [])
        child = subprocess.Popen(args, cwd=target.parent, env=env)
        # Only a painted frontend with a working bridge removes the backup.
        while backup.exists():
            try:
                child.wait(timeout=.4)
            except subprocess.TimeoutExpired:
                continue
            if backup.exists():
                raise RuntimeError('Updated trainer exited before startup completed')
    except Exception:
        if backup.exists() and digest(backup) == old:
            if retired.exists() and digest(retired) == old:
                replace_when_closed(retired, target, new)
                backup.unlink()
            else:
                replace_when_closed(backup, target, new)
        raise


def confirm_startup():
    token = os.environ.pop('WAR3_UPDATE_READY', '')
    if not getattr(sys, 'frozen', False) or not re.fullmatch('[a-f0-9]{32}', token):
        return
    target = Path(sys.executable).resolve()
    backup = target.parent / f'.war3-{token}.bak'
    if not backup.is_file():
        return
    backup.unlink()

    # Another window may still be using the renamed image. Never terminate
    # that window or block new trainer shutdown waiting for it to exit.
    retired = backup.with_suffix('.old')
    old = os.environ.pop('WAR3_RETIRED_SHA256', '')
    if old and retired.is_file() and not retired.is_symlink() and digest(retired) == old:
        def clean_retired():
            while retired.exists():
                try:
                    retired.unlink(missing_ok=True)
                    return
                except PermissionError:
                    time.sleep(1)
        threading.Thread(target=clean_retired, name='trainer-retired-cleanup', daemon=True).start()

    def clean_download():
        checksum = digest(target)
        source = target.parent / release_name(checksum)
        if source == target or source.is_symlink() or not source.is_file() or digest(source) != checksum:
            return
        for _ in range(60):
            try:
                source.unlink(missing_ok=True)
                return
            except PermissionError:
                time.sleep(.25)
    threading.Thread(target=clean_download, name='trainer-update-cleanup', daemon=False).start()


def run_update():
    if not getattr(sys, 'frozen', False) or len(sys.argv) != 1:
        return None
    source = Path(sys.executable).resolve()
    handoff = os.environ.pop('WAR3_UPDATE_FROM', '')
    if os.environ.get('WAR3_UPDATE_READY') or not re.fullmatch(
            rf'War3ReforgedTrainer-v{re.escape(APP_VERSION)}-[A-F0-9]{{12}}\.exe', source.name):
        return None
    try:
        pid = launcher_pid()
        if not pid or Path.cwd().resolve() != source.parent:
            return None
        safe = False
        if handoff:
            data = json.loads(handoff)
            if data['pid'] != pid or not data['name'] or Path(data['name']).name != data['name']:
                raise ValueError('Mismatched update launcher')
            target = source.parent / data['name']
            old, safe = data['old'], data['safe']
            import pefile
            with pefile.PE(str(target), fast_load=True) as image:
                image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
                if not any(table.entries.get(b'InternalName', b'').startswith(b'War3ReforgedTrainer-v')
                           for group in image.FileInfo for entry in group for table in getattr(entry, 'StringTable', [])):
                    raise ValueError('Destination is not the trainer')
        else:
            legacy = legacy_target(source, pid)
            if not legacy:
                return None
            target, old = legacy
        new = digest(source)
        if source.name != release_name(new) or (handoff and data['new'] != new):
            raise ValueError('Unexpected download checksum')
        # Two windows can request the same upgrade. Keep a single installer
        # for this destination until the replacement confirms startup.
        lock_id = hashlib.sha256(target.name.casefold().encode('utf8')).hexdigest()[:20]
        lock_path = target.parent / f'.war3-{lock_id}.updating'
        try:
            lock = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_TEMPORARY)
        except FileExistsError:
            return 0
        try:
            install(source, target, old, new, safe)
        finally:
            os.close(lock)
        return 0
    except InterruptedError:
        return 1
    except Exception as exc:
        from war3_desktop_runtime import message
        message('更新未完成。请关闭其他修改器窗口，并检查原文件夹能否写入。\n\n' + str(exc))
        return 1
