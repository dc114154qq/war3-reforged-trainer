from war3_adapter.profile import current_profile
"""Standalone Windows loader-backed 24268 bridge transport. No analysis-script dependency."""
import ctypes as c
import hashlib,json,os,struct,time,traceback,uuid
from pathlib import Path
from functools import lru_cache
import pefile
from war3_remote_exports import RemoteExportResolver,ApiSetNamespace,RemoteExportError
from war3_protocols.hero import ABI,validate_work
P,U,Z=c.c_void_p,c.c_ulong,c.c_size_t
k=c.WinDLL('kernel32',use_last_error=True)
u=c.WinDLL('user32',use_last_error=True)
nt=c.WinDLL('ntdll',use_last_error=True)
def api(lib,name,result,*args):
    f=getattr(lib,name);f.restype=result;f.argtypes=args;return f
open_process=api(k,'OpenProcess',P,U,c.c_int,U)
close=api(k,'CloseHandle',c.c_int,P)
read=api(k,'ReadProcessMemory',c.c_int,P,P,P,Z,c.POINTER(Z))
write=api(k,'WriteProcessMemory',c.c_int,P,P,P,Z,c.POINTER(Z))
alloc=api(k,'VirtualAllocEx',P,P,P,Z,U,U)
free=api(k,'VirtualFreeEx',c.c_int,P,P,Z,U)
create_thread=api(k,'CreateRemoteThread',P,P,P,Z,P,P,U,c.POINTER(U))
wait=api(k,'WaitForSingleObject',U,P,U)
get_exit_code=api(k,'GetExitCodeThread',c.c_int,P,c.POINTER(U))
get_mitigation=api(k,'GetProcessMitigationPolicy',c.c_int,P,c.c_int,P,Z)
get_module=api(k,'GetModuleHandleExW',c.c_int,U,P,c.POINTER(P))
current_process=api(k,'GetCurrentProcess',P)
module_name=api(k,'K32GetModuleBaseNameW',U,P,P,c.c_wchar_p,U)
module_path=api(k,'K32GetModuleFileNameExW',U,P,P,c.c_wchar_p,U)
create_file=api(k,'CreateFileW',P,c.c_wchar_p,U,U,P,U,U,P)
create_mapping=api(k,'CreateFileMappingW',P,P,P,U,U,U,c.c_wchar_p)
map_section=api(nt,'NtMapViewOfSection',c.c_long,P,P,c.POINTER(P),Z,Z,P,c.POINTER(Z),U,U,U)
unmap_section=api(nt,'NtUnmapViewOfSection',c.c_long,P,P)
register_message=api(u,'RegisterWindowMessageW',U,c.c_wchar_p)
window_thread=api(u,'GetWindowThreadProcessId',U,P,c.POINTER(U))
send_message_timeout=api(u,'SendMessageTimeoutW',Z,P,U,Z,c.c_ssize_t,U,U,c.POINTER(Z))
post_thread_message=api(u,'PostThreadMessageW',c.c_int,U,U,Z,c.c_size_t)

def bytes_at(handle,address,size):
    data=c.create_string_buffer(size);actual=Z()
    if not read(handle,address,data,size,c.byref(actual)) or actual.value!=size:
        raise c.WinError(c.get_last_error())
    return data.raw

def module_base(memory,name,refresh=False):
    if refresh and hasattr(memory,'modules'):
        delattr(memory,'modules')
    if not hasattr(memory,'modules'):
        class Entry(c.Structure):
            _fields_=[('size',U),('id',U),('pid',U),('global_usage',U),('usage',U),
                ('base',P),('module_size',U),('module',P),('name',c.c_wchar*256),('path',c.c_wchar*260)]
        snapshot=api(k,'CreateToolhelp32Snapshot',P,U,U)(8,memory.pid)
        if snapshot==P(-1).value:raise c.WinError(c.get_last_error())
        try:
            first=api(k,'Module32FirstW',c.c_int,P,c.POINTER(Entry))
            next_entry=api(k,'Module32NextW',c.c_int,P,c.POINTER(Entry))
            e=Entry();e.size=c.sizeof(e);modules={}
            if not first(snapshot,c.byref(e)):raise c.WinError(c.get_last_error())
            for _ in range(4096):
                modules[e.name.lower()]=int(e.base)
                if not next_entry(snapshot,c.byref(e)):break
            else:raise RuntimeError('System module enumeration exceeded bound')
            memory.modules=modules
        finally:close(snapshot)
    return memory.modules.get(name.lower())
# Transport uses only Windows exports and fresh process-local module bases.
p=dict(api=api,open_process=open_process,close=close,read=read,write=write,alloc=alloc,free=free,
    create_thread=create_thread,wait=wait,get_exit_code=get_exit_code,
    get_module=get_module,current_process=current_process,module_path=module_path,
    bytes_at=bytes_at)
h=dict(u=u,module_name=module_name,module_base=module_base,send=send_message_timeout)
x=dict(create_file=create_file,create_mapping=create_mapping,map_section=map_section,unmap_section=unmap_section)

def remote_entry_valid(data):
    return len(data)==16 and any(data)

def _target_api_set_host(memory,contract,importer=None):
    namespace=getattr(memory,'_target_api_sets',None)
    if namespace is None:
        # Current transport is x64. This is Windows PEB/API-set layout, not a
        # game-build address; reject unsupported schemas rather than guessing.
        basic=c.create_string_buffer(48)
        query=api(nt,'NtQueryInformationProcess',c.c_long,P,c.c_int,P,U,P)
        status=query(memory.handle,0,basic,len(basic),None)
        if status<0:raise RemoteExportError('Target PEB query failed: '+hex(status&0xffffffff))
        peb=struct.unpack_from('<Q',basic.raw,8)[0]
        if not 0x10000<=peb<0x800000000000:raise RemoteExportError('Invalid target PEB address')
        address=struct.unpack('<Q',p['bytes_at'](memory.handle,peb+0x68,8))[0]
        if not 0x10000<=address<0x800000000000:raise RemoteExportError('Invalid target API-set address')
        version,size=struct.unpack('<2I',p['bytes_at'](memory.handle,address,8))
        if version!=6 or not 28<=size<=2*1024*1024:
            raise RemoteExportError('Unsupported target API-set schema')
        namespace=ApiSetNamespace(p['bytes_at'](memory.handle,address,size))
        memory._target_api_sets=namespace
    return namespace.host(contract,importer)


def resolve(memory,library,name):
    resolver=getattr(memory,'_target_exports',None)
    if resolver is None:
        resolver=RemoteExportResolver(lambda address,size:p['bytes_at'](memory.handle,address,size),
            lambda module:h['module_base'](memory,module),
            lambda contract,importer:_target_api_set_host(memory,contract,importer))
        memory._target_exports=resolver
    if not hasattr(memory,'remote_api_resolution'):memory.remote_api_resolution={}
    tag=str(library)+'!'+str(name)
    try:
        address=resolver.resolve(library,name)
        # Validate target bytes, not equality to this process's patched entry.
        if not remote_entry_valid(p['bytes_at'](memory.handle,address,16)):
            raise RemoteExportError('Target system API entry is unreadable: '+tag)
        memory.remote_api_resolution[tag]=dict(method='target_pe_exports',address=hex(address),
            chain=list(resolver.last_chain),completed=True)
        return address
    except Exception as exc:
        memory.remote_api_resolution[tag]=dict(method='target_pe_exports',
            chain=list(resolver.last_chain),completed=False,error=repr(exc))
        raise


def fields(handle,address):
    v=struct.unpack('<7QIIQ6I',p['bytes_at'](handle,address,96))
    state=dict(zip(('hook','target_tid','message','nonce','stage','last_error','callback_tid','callback_count','detached','active'),v[6:]))
    extra=struct.unpack('<9Q6I',p['bytes_at'](handle,address+112,96))
    state.update(query_result=hex(extra[6]),bridge_install_trace=hex(extra[6]),tls_value=hex(extra[7]),query_stage=extra[11],exception_code=hex(extra[12]),unwind_registered=extra[13],unwind_removed=extra[14])
    return state


def remote_module_path(handle,address):
    buffer=c.create_unicode_buffer(32768)
    length=p['module_path'](handle,address,buffer,len(buffer))
    if not length:
        raise c.WinError(c.get_last_error())
    return buffer.value


def normalized_path(value):
    text=os.path.normpath(os.path.abspath(str(value)))
    if text.startswith("\\\\?\\"):
        text=text[4:]
    return os.path.normcase(text)


def never_started_cleanup_complete(completed, state, lifecycle):
    """A queued message is not a callback; require actual unhook/drain proof."""
    if not completed or not isinstance(lifecycle,dict):return False
    return bool(state.get('stage')==2 and state.get('hook')
        and state.get('detached')==1 and state.get('active')==0
        and state.get('callback_tid')==0 and state.get('callback_count')==0
        and state.get('query_stage')==0 and state.get('exception_code')=='0x0'
        and state.get('bridge_install_trace')=='0x6'
        and state.get('unwind_registered') in (0,1)
        and (not state.get('unwind_registered') or state.get('unwind_removed')==1)
        and all(lifecycle.get(key)==0 for key in
            ('phase','owned_messages','forwarded_messages','forward_exception',
             'cleanup_timed_out','callback_exits','reserved'))
        and isinstance(lifecycle.get('cleanup_wait_ms'),int)
        and 0<=lifecycle['cleanup_wait_ms']<=500)


def can_release(completed, delivered, state):
    if never_started_cleanup_complete(completed,state,state.get('callback_lifecycle')):
        return True
    return bool(completed and state.get('active',0)==0 and (not state['hook'] or
        delivered and state['stage'] == 3 and state['detached'] and state['active'] == 0)
        and (not state.get('unwind_registered') or state.get('unwind_removed')))


def decode_fault(data):
    if len(data)!=96:raise ValueError('Incomplete bridge fault record')
    magic,version,code,access,*regs=struct.unpack('<4I10Q',data)
    if not magic:return None
    if magic!=0x24268012 or version!=1:raise ValueError('Bridge fault ABI differs')
    return dict(code=hex(code),access=access,**dict(zip(
        ('instruction','address','rcx','rdx','r8','r9','rax','rbx','rsp','rbp'),map(hex,regs))))

def query_completed(state):
    return state.get('query_stage') == 2 and state.get('exception_code') == '0x0'


class FaultMemoryRegion(c.Structure):
    _fields_=[('base',P),('allocation_base',P),('allocation_protect',U),
              ('partition',c.c_ushort),('size',Z),('state',U),('protect',U),('type',U)]


def describe_fault_instruction(handle, fault):
    """Attribute a captured fault before unmapping; never replace its error."""
    if not fault:
        return None
    description={}
    try:
        address=int(fault['instruction'],16)
        query=api(k,'VirtualQueryEx',Z,P,P,c.POINTER(FaultMemoryRegion),Z)
        region=FaultMemoryRegion()
        if query(handle,address,c.byref(region),c.sizeof(region))!=c.sizeof(region):
            raise c.WinError(c.get_last_error())
        base=int(region.allocation_base or 0)
        description.update(allocation_base=hex(base),region_base=hex(region.base or 0),
                           region_size=int(region.size),state=hex(region.state),
                           protect=hex(region.protect),type=hex(region.type))
        if base and address>=base:
            description['allocation_offset']=hex(address-base)
        if region.type in (0x1000000,0x40000):
            mapped=api(k,'K32GetMappedFileNameW',U,P,P,c.c_wchar_p,U)
            name=c.create_unicode_buffer(32768)
            if mapped(handle,address,name,len(name)):
                description['mapped_file']=name.value
                if region.type==0x1000000:
                    description['module_rva']=hex(address-base)
            else:
                description['mapped_file_error']=c.get_last_error()
    except Exception as exc:
        description['lookup_error']=repr(exc)
    return description


def remote_thread_call(handle,address,parameter,timeout_ms):
    """Run a target-process API and return its DWORD result and thread id."""
    worker_tid=U()
    thread=p['create_thread'](handle,None,0,address,parameter,0,c.byref(worker_tid))
    if not thread:
        raise c.WinError(c.get_last_error())
    try:
        wait_result=int(p['wait'](thread,timeout_ms))
        if wait_result != 0:
            if wait_result == 0x102:
                raise TimeoutError('Remote thread did not finish within the timeout')
            raise RuntimeError('Remote thread wait failed: '+hex(wait_result))
        exit_code=U()
        if not p['get_exit_code'](thread,c.byref(exit_code)):
            raise c.WinError(c.get_last_error())
        return int(exit_code.value),int(worker_tid.value)
    finally:
        p['close'](thread)


def remote_free_library(memory,module,address,timeout_ms=1500):
    result,thread_id=remote_thread_call(memory.handle,address,module,timeout_ms)
    return dict(result=result,thread_id=thread_id,unloaded=bool(result))


def target_mitigation_policies(handle):
    policies={}
    for name,number in (('dynamic_code',2),('extension_point',6),
                        ('signature',8),('image_load',10)):
        flags=U()
        if get_mitigation(handle,number,c.byref(flags),c.sizeof(flags)):
            policies[name]=hex(flags.value)
        else:
            policies[name+'_error']=c.get_last_error()
    return policies


def initialize_mapped_imports(memory, image_base, pe):
    """Bind only existing Windows dependencies, before executing mapped code.

    SEC_IMAGE maps sections but does not run the loader's import fixups.
    Make only each IAT slot writable, then restore its original protection.
    Do not change apphelp, game code, or process mitigation policies.
    """
    if getattr(pe, 'DIRECTORY_ENTRY_DELAY_IMPORT', ()):
        raise RuntimeError('Mapped bridge delay imports are unsupported')
    plan = []
    image_size = int(pe.OPTIONAL_HEADER.SizeOfImage)
    preferred_base = int(pe.OPTIONAL_HEADER.ImageBase)
    seen = set()
    for descriptor in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', ()):
        library = descriptor.dll.decode('ascii')
        if library.lower() not in ('kernel32.dll', 'ntdll.dll', 'user32.dll'):
            raise RuntimeError('Mapped bridge dependency is unsupported: ' + library)
        for item in descriptor.imports:
            rva = int(item.address) - preferred_base
            if not item.name or rva < 0 or rva + 8 > image_size or rva % 8 or rva in seen:
                raise RuntimeError('Invalid mapped bridge import slot')
            seen.add(rva)
            name = item.name.decode('ascii')
            # Resolve the export in the target, never copy a local function pointer.
            target = resolve(memory, library, name)
            plan.append((image_base+rva, target, library, name))
    protect = api(k, 'VirtualProtectEx', c.c_int, P, P, Z, U, c.POINTER(U))
    result = []
    for slot, target, library, name in plan:
        original = U()
        if not protect(memory.handle, slot, 8, 4, c.byref(original)):
            raise c.WinError(c.get_last_error())
        try:
            value = c.c_ulonglong(target); written = Z()
            if not p['write'](memory.handle, slot, c.byref(value), 8, c.byref(written)) or written.value != 8:
                raise RuntimeError('Incomplete mapped bridge import write: '+name)
            if p['bytes_at'](memory.handle, slot, 8) != struct.pack('<Q', target):
                raise RuntimeError('Mapped bridge import readback differs: '+name)
        finally:
            ignored = U()
            if not protect(memory.handle, slot, 8, original.value, c.byref(ignored)):
                raise RuntimeError('Mapped bridge IAT protection restore failed: '+name)
        result.append({'library':library, 'name':name, 'slot':hex(slot),
                       'target':hex(target), 'original_protect':hex(original.value),
                       'readback_verified':True, 'protection_restored':True})
    return result


def diagnose_mapped_loader(handle,entry,path,load,error,ldr_load,free_library, *, unwind=None, keep_loaded=False):
    size = 112 if unwind else 56
    block=p['alloc'](handle,None,size,0x3000,4)
    if not block:raise c.WinError(c.get_last_error())
    completed=False;started=False
    result={}
    try:
        payload = struct.pack('<4QIIQi4x',path,load,error,0,0,0,ldr_load,0)
        if unwind:
            payload += struct.pack('<5Q4I', *unwind, 0, 0, 0)
        value=c.create_string_buffer(payload,size)
        written=Z()
        if not p['write'](handle,block,value,size,c.byref(written)) or written.value!=size:
            raise c.WinError(c.get_last_error())
        started=True
        exit_code,tid=remote_thread_call(handle,entry,block,5000)
        completed=True
        data=p['bytes_at'](handle,block,size)
        module,last_error,stage=struct.unpack_from('<QII',data,24)
        ntstatus=struct.unpack_from('<I',data,48)[0]
        result={'thread_id':tid,'exit_code':hex(exit_code),'module':hex(module),
                'last_error':last_error,'ldr_status':hex(ntstatus),
                'stage':stage,'completed':exit_code==1 and stage==2}
        if unwind:
            count, registered, removed, exception = struct.unpack_from('<4I',data,96)
            result['unwind'] = {'count':count, 'registered_manually':bool(registered),
                                'removed':bool(removed), 'exception_code':hex(exception)}
            result['completed'] = bool(result['completed'] and registered and removed and not exception)
            result['image_must_remain_mapped'] = bool(registered and not removed)
        if module and keep_loaded and result['completed']:
            result['ownership_transferred'] = True
        elif module:
            try:
                result['cleanup']=remote_free_library(type('Memory',(),{'handle':handle})(),module,free_library)
            except Exception as exc:
                result['cleanup_error']=repr(exc)
        return result
    except Exception as exc:
        result.update(completed=False,error=repr(exc),allocations_retained=started and not completed)
        return result
    finally:
        if completed or not started:
            try:
                result['command_freed']=bool(p['free'](handle,block,0,0x8000))
            except Exception as exc:
                result['command_freed']=False
                result['command_free_error']=repr(exc)
            if not result['command_freed']:
                result['allocations_retained']=True



@lru_cache(maxsize=2)
def bridge_metadata(contents):
    """Reuse only the local file's parsed metadata, keyed by its exact bytes."""
    pe = pefile.PE(data=contents, fast_load=True)
    pe.parse_data_directories(directories=[
        pefile.DIRECTORY_ENTRY[name] for name in (
            'IMAGE_DIRECTORY_ENTRY_EXPORT', 'IMAGE_DIRECTORY_ENTRY_IMPORT',
            'IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT',
        )
    ])
    exports = {symbol.name: symbol.address for symbol in pe.DIRECTORY_ENTRY_EXPORT.symbols}
    return pe, exports, hashlib.sha256(contents).hexdigest()


def _dispatch_once(pid,hwnd,tid,image,tls_index,work_payload,kind="hero",attempt=1,delivery_mode=None,hook_api='user32'):
    from war3_operations import prepare_operation
    expected_abi,marker_name,query_name=prepare_operation(kind,work_payload)
    owner=U()
    if window_thread(hwnd,c.byref(owner))!=tid or owner.value!=pid:
        raise RuntimeError('Bridge target window/thread identity changed')
    # Synchronous CallWndProc delivery is the validated route for the current
    # build. A posted message can remain queued while the render thread is
    # busy, which leaves the remote hook allocation live and quarantines the
    # session before the game native is called.
    query_mode=kind
    if delivery_mode is None:
        delivery_mode = 'send'
    thread_posted = delivery_mode == 'thread_posted'
    hook_kind = 3 if delivery_mode in ('posted','thread_posted') else 4
    if thread_posted: hook_kind |= 0x20000000
    hook_name = 'WH_GETMESSAGE' if delivery_mode in ('posted','thread_posted') else 'WH_CALLWNDPROC'
    if hook_api not in ('user32','win32u'):
        raise ValueError('Unsupported hook installer')
    pe, exports, image_digest = bridge_metadata(image.read_bytes())
    if hook_api=='win32u':
        native_marker=exports.get(b'bridge_native_hook_abi')
        if native_marker is None or pe.get_data(native_marker,12)!=struct.pack('<3I',0x24268049,216,6):
            raise ValueError('Bridge lacks verified native hook installer ABI')
        hook_kind |= 0x40000000
    marker=exports.get(marker_name)
    if marker is None or pe.get_data(marker,len(expected_abi))!=expected_abi:
        raise ValueError('24268 bridge ABI differs; rebuild the current-engine module')
    profile = current_profile()
    profile_payload = profile.bridge_bytes()
    profile_rva = exports.get(b'bridge_profile')
    profile_marker = exports.get(b'bridge_profile_abi')
    if (profile_rva is None or profile_marker is None
            or pe.get_data(profile_marker, 8) != profile_payload[:8]):
        raise ValueError('Bridge profile ABI differs; use a bridge built for this architecture')
    lifecycle_marker = exports.get(b'bridge_callback_lifecycle_abi')
    if (lifecycle_marker is None or b'bridge_callback_lifecycle' not in exports
            or pe.get_data(lifecycle_marker, 12) != struct.pack('<3I', 0x2426804a, 216, 32)):
        raise ValueError('Bridge callback lifecycle ABI differs; rebuild the architecture bridge')
    install_rva=exports[b'BridgeInstall'];uninstall_rva=exports[b'BridgeUninstall']
    report={'pid':pid,'hwnd':hex(hwnd),'expected_callback_tid':tid,
            'target_window':{'hwnd':hex(hwnd),'pid':pid,'thread_id':tid},
            'process_access':'0x43a','hook_kind':hook_name,
            'message_delivery':delivery_mode,
            'route_policy':('target_LoadLibraryW+WH_GETMESSAGE+PostThreadMessage'
                            if thread_posted
                            else 'target_LoadLibraryW+WH_GETMESSAGE+PostMessage'
                            if delivery_mode == 'posted'
                            else 'target_LoadLibraryW+WH_CALLWNDPROC+SendMessageTimeout'),
            'image':str(image),
            'image_sha256':image_digest,
            'calls_game_handlers':True,'query_mode':query_mode,'delivery_mode':delivery_mode,
            'image_route':'target_loadlibrary','route_attempt':attempt}
    report['hook_install_api']='NtUserSetWindowsHookEx' if hook_api=='win32u' else 'SetWindowsHookExW'
    if hook_api=='win32u':
        report['route_policy']='target_loader_or_SEC_IMAGE+NtUserSetWindowsHookEx+SendMessageTimeout'
    handle=file=section=block=thread=work=None
    load_path=None;memory=None
    image_base=0;remote_module=0;free_library_address=0
    view=P();manual_mapped=False;image_unmapped=False
    loader_completed=False;loader_succeeded=False
    remote_thread_active=False;safe=True
    stage='open_game'
    try:
        handle=p['open_process'](0x43a,False,pid)
        if not handle:raise c.WinError(c.get_last_error())
        memory=type('Memory',(),{'handle':handle,'pid':pid})()
        from war3_adapter.session import verify_opened_process
        verify_opened_process(memory)
        stage='prepare_system_apis'
        hook_export=('win32u','NtUserSetWindowsHookEx') if hook_api=='win32u' else ('user32','SetWindowsHookExW')
        addresses=[resolve(memory,lib,name) for lib,name in [hook_export,
            ('user32','UnhookWindowsHookEx'),('user32','CallNextHookEx'),
            ('kernel32','GetCurrentThreadId'),('kernel32','GetLastError')]]
        sleep_address=resolve(memory,'kernel32','Sleep')
        load_library_address=resolve(memory,'kernel32','LoadLibraryW')
        free_library_address=resolve(memory,'kernel32','FreeLibrary')
        stage='load_component'
        # Load the bridge through the target's normal loader. The previous
        # SEC_IMAGE/manual-map route could execute its first instruction but
        # die before SetWindowsHookEx on some Windows configurations, leaving
        # the command permanently at stage 1. A normal module load supplies
        # the loader's relocation, import, CFG and unwind bookkeeping.
        image_path=c.create_unicode_buffer(str(image))
        load_path=p['alloc'](handle,None,c.sizeof(image_path),0x3000,4)
        if not load_path:raise c.WinError(c.get_last_error())
        written=Z()
        if not p['write'](handle,load_path,image_path,c.sizeof(image_path),c.byref(written)) or written.value!=c.sizeof(image_path):
            raise c.WinError(c.get_last_error())
        report['image_loader']={'method':'LoadLibraryW','completed':False}
        remote_thread_active=True
        try:
            load_exit,load_tid=remote_thread_call(handle,load_library_address,load_path,5000)
        except Exception:
            report['image_loader']['thread_completed']=False
            safe=False
            raise
        remote_thread_active=False
        loader_completed=True
        report['image_loader']={'method':'LoadLibraryW','thread_id':load_tid,'exit_code':hex(load_exit),'completed':True}
        if not load_exit:
            report['target_mitigations']=target_mitigation_policies(handle)
        loader_succeeded=bool(load_exit)
        if not load_exit:
            # Some game launches reject unsigned remote DLL loads even when
            # trainer and game have the same integrity level. Fall back only
            # after a completed LoadLibraryW call returned NULL; this keeps
            # the loader route primary while retaining the validated SEC_IMAGE
            # compatibility path.
            report['image_loader']['fallback'] = 'SEC_IMAGE'
            file=x['create_file'](str(image),0x80000000,5,None,3,0x80,None)
            if file==P(-1).value:
                file=None
                raise c.WinError(c.get_last_error())
            section=x['create_mapping'](file,None,0x1000002,0,0,None)
            if not section:
                raise c.WinError(c.get_last_error())
            size=Z()
            status=x['map_section'](section,handle,c.byref(view),0,0,None,c.byref(size),2,0,2)
            if status < 0:
                raise RuntimeError('Image map failed '+hex(status & 0xffffffff))
            image_base=int(view.value or 0)
            if not image_base:
                raise RuntimeError('Image map returned a null base')
            manual_mapped=True
            report['image_route']='sec_image_fallback'
            report['image_map']={'method':'NtMapViewOfSection','status':hex(status & 0xffffffff),
                                 'size':int(size.value),'completed':True}
            report['mapped_imports'] = initialize_mapped_imports(memory, image_base, pe)
            diagnostic_rva=exports.get(b'BridgeDiagnoseLoadSafe')
            if diagnostic_rva:
                directory=pe.OPTIONAL_HEADER.DATA_DIRECTORY[3]
                if not directory.Size or directory.Size % 12:
                    raise RuntimeError('Unwind table missing before loader diagnostic')
                diagnostic=diagnose_mapped_loader(
                    handle,image_base+diagnostic_rva,load_path,load_library_address,
                    addresses[4],resolve(memory,'ntdll','LdrLoadDll'),free_library_address,
                    unwind=(resolve(memory,'ntdll','RtlAddFunctionTable'),
                            resolve(memory,'ntdll','RtlDeleteFunctionTable'),
                            resolve(memory,'ntdll','__C_specific_handler'),
                            image_base+directory.VirtualAddress,image_base,directory.Size//12),
                    keep_loaded=True)
                report['image_loader']['diagnostic']=diagnostic
                if diagnostic.get('ownership_transferred'):
                    remote_module=int(diagnostic['module'],16)
                    loader_succeeded=True
                if diagnostic.get('allocations_retained') or diagnostic.get('image_must_remain_mapped') or diagnostic.get('module') not in (None,'0x0') and not diagnostic.get('ownership_transferred') and not diagnostic.get('cleanup',{}).get('unloaded'):
                    remote_thread_active=True
                    loader_completed=False
                    safe=False
                    raise RuntimeError('Remote loader diagnostic resources must remain allocated')
                if not diagnostic.get('completed'):
                    if b'bridge_fault' in exports:
                        report['fault']=decode_fault(bytes_at(handle,image_base+exports[b'bridge_fault'],96))
                    raise RuntimeError('Protected loader diagnostic failed; no business callback executed')
                if remote_module:
                    # A successful LdrLoadDll result is a loader-owned image.
                    # Do not unload it only to install a hook from the manual map.
                    status=int(x['unmap_section'](handle,view)) & 0xffffffff
                    report['diagnostic_image_unmap_status']=hex(status)
                    if status:
                        safe=False
                        raise RuntimeError('Protected loader diagnostic image could not be released')
                    manual_mapped=False
                    view=P()
                    image_base=remote_module
                    report['image_route']='target_loader_recovered'
            else:
                report['image_loader']['diagnostic']={'skipped':True,
                    'reason':'bridge_has_no_protected_loader_diagnostic'}
        else:
            report['image_route']='target_loadlibrary'
        # module_base caches the initial module list while resolving the API
        # addresses above; force a fresh snapshot after LoadLibraryW.
        if not manual_mapped:
            observed_base=h['module_base'](memory,image.name,refresh=True) or 0
            if remote_module and observed_base != remote_module:
                raise RuntimeError('Recovered module does not match target module list')
            image_base=observed_base
            if not image_base:
                safe=False
                raise RuntimeError('Target loader returned but bridge module is absent from the target module list')
            remote_module=image_base
        report['image_base']=hex(image_base)
        if not manual_mapped:
            loaded_path=remote_module_path(handle,image_base)
            report['loaded_image_path']=loaded_path
            if normalized_path(loaded_path)!=normalized_path(image):
                raise RuntimeError('Loaded bridge path differs from the requested image')
        if not p['free'](handle,load_path,0,0x8000):
            report['image_path_freed']=False
            raise c.WinError(c.get_last_error())
        else:
            report['image_path_freed']=True
            load_path=None
        # Configure before installing a callback; never edit configuration in flight.
        profile_address = image_base + profile_rva
        written = c.c_size_t()
        if not p['write'](handle, profile_address, profile_payload, len(profile_payload), c.byref(written)) or written.value != len(profile_payload):
            raise RuntimeError('Bridge profile initialization write failed')
        if p['bytes_at'](handle, profile_address, len(profile_payload)) != profile_payload:
            raise RuntimeError('Bridge profile initialization readback differs')
        stage='prepare_request'
        report['profile'] = {'id': profile.id, 'digest': profile.digest,
            'bridge_version': profile.data['bridge_profile_version'],
            'game_version': profile.data['game_version'],
            'adapter_selection': profile.selection_report()}
        report['loaded_exports' if not manual_mapped else 'mapped_exports']={
            'BridgeInstall':p['bytes_at'](handle,image_base+install_rva,16).hex(),
            'BridgeUninstall':p['bytes_at'](handle,image_base+uninstall_rva,16).hex(),
        }
        block=p['alloc'](handle,None,216,0x3000,4)
        if not block:raise c.WinError(c.get_last_error())
        report['command_address']=hex(block)
        message=register_message('Codex.War3.DispatchProbe.'+str(uuid.uuid4()))
        if not message:raise c.WinError(c.get_last_error())
        nonce=int.from_bytes(os.urandom(8),'little') & 0x7fffffffffffffff
        payload=struct.pack('<7QIIQ6IQII', hwnd, *addresses, 0, tid, message, nonce,
            0, 0, 0, 0, 0, 0, sleep_address, 0, hook_kind)
        query=image_base+exports[query_name]
        # The normal loader has already registered the image's .pdata. Keep
        # the old fields in the wire ABI, but set unwind_count to zero so the
        # bridge does not register/delete the same table a second time.
        if manual_mapped:
            directory=pe.OPTIONAL_HEADER.DATA_DIRECTORY[3]
            if not directory.Size or directory.Size % 12:
                raise RuntimeError('Unwind table missing')
            payload+=struct.pack('<9Q6I',resolve(memory,'kernel32','TlsGetValue'),
                resolve(memory,'ntdll','RtlAddFunctionTable'),
                resolve(memory,'ntdll','RtlDeleteFunctionTable'),
                image_base+directory.VirtualAddress,image_base,query,0,0,
                resolve(memory,'ntdll','__C_specific_handler'),directory.Size//12,
                tls_index,0,0,0,0)
            report['image_unwind']={'method':'RtlAddFunctionTable',
                                    'count':directory.Size//12,
                                    'registered_by_loader':False}
        else:
            payload+=struct.pack('<9Q6I',resolve(memory,'kernel32','TlsGetValue'),
                0,0,0,image_base,query,0,0,
                resolve(memory,'ntdll','__C_specific_handler'),0,tls_index,0,0,0,0)
        if work_payload:
            if len(work_payload) > 1024 * 1024:raise ValueError('Current-engine work block exceeds bound')
            work=p['alloc'](handle,None,len(work_payload),0x3000,4)
            if not work:raise c.WinError(c.get_last_error())
            buf=c.create_string_buffer(bytes(work_payload));n=Z()
            if not p['write'](handle,work,buf,len(work_payload),c.byref(n)) or n.value!=len(work_payload):raise c.WinError(c.get_last_error())
            report['work_address']=hex(work)
        payload+=struct.pack('<Q',work or 0)
        written=Z();buffer=c.create_string_buffer(payload)
        if not p['write'](handle,block,buffer,216,c.byref(written)) or written.value!=216:raise c.WinError(c.get_last_error())
        safe=False
        remote_thread_active=True
        stage='start_request'
        worker_tid=U()
        thread=p['create_thread'](handle,None,0,image_base+install_rva,block,0,c.byref(worker_tid))
        if not thread:
            remote_thread_active=False
            safe=True
            raise c.WinError(c.get_last_error())
        report['install_thread']={'tid':worker_tid.value,'created':True}
        deadline=time.monotonic()+1.5
        state=fields(handle,block)
        while state['stage'] < 2 and time.monotonic() < deadline:
            if p['wait'](thread,0)==0:break
            time.sleep(0.005);state=fields(handle,block)
        report['after_install']=state
        delivered=False
        stage='send_request'
        if state['stage']==2 and state['hook']:
            reply=Z();c.set_last_error(0)
            if thread_posted:
                delivered=bool(post_thread_message(tid,message,nonce,0))
                report['post_thread']={'completed':True,'enqueued':delivered,'error':c.get_last_error()}
                deadline=time.monotonic()+1.5
                while delivered and state['stage']!=3 and time.monotonic()<deadline:
                    time.sleep(.005);state=fields(handle,block)
            elif delivery_mode == 'posted':
                post=p['api'](h['u'],'PostMessageW',c.c_int,P,U,Z,c.c_ssize_t)
                delivered=bool(post(hwnd,message,nonce,0))
                report['post']={'enqueued':delivered,'error':c.get_last_error()}
                deadline=time.monotonic()+1.5
                while delivered and state['stage']!=3 and time.monotonic()<deadline:
                    time.sleep(.005);state=fields(handle,block)
            else:
                delivered=bool(h['send'](hwnd,message,nonce,0,3,1500,c.byref(reply)))
                report['send']={'completed':delivered,'error':c.get_last_error()}
        stage='read_result'
        state=fields(handle,block);report['after_send']=state
        stage='finish_request'
        stop=c.c_ulong(1);written=Z()
        if not p['write'](handle,block+104,c.byref(stop),4,c.byref(written)):
            raise c.WinError(c.get_last_error())
        completed=p['wait'](thread,1500)==0
        remote_thread_active=not completed
        report['install_thread']['completed']=completed
        state=fields(handle,block);report['after_cleanup']=state
        if b'bridge_callback_lifecycle' in exports:
            values=struct.unpack('<8I',bytes_at(handle,image_base+exports[b'bridge_callback_lifecycle'],32))
            report['callback_lifecycle']=dict(zip(
                ('phase','owned_messages','forwarded_messages','forward_exception',
                 'cleanup_wait_ms','cleanup_timed_out','callback_exits','reserved'),values))
            state['callback_lifecycle']=report['callback_lifecycle']
        report['unstarted_cleanup_verified']=never_started_cleanup_complete(
            completed,state,report.get('callback_lifecycle'))
        if manual_mapped:
            report['image_unwind'].update(
                registered_manually=bool(state.get('unwind_registered')),
                removed=bool(state.get('unwind_removed')))
        safe=can_release(completed, delivered, state) and not remote_thread_active
        report['callback_received']=bool(state['callback_tid']==tid and state['callback_count']==1)
        report['callback_exited']=bool(report['callback_received'] and state['stage']==3 and state['active']==0)
        report['cleanup_verified']=bool(safe)
        report['callback_verified']=bool(safe and report['callback_received'])
        report['query_completed']=query_completed(state)
        if b'bridge_fault' in exports:
            report['fault']=decode_fault(bytes_at(handle,image_base+exports[b'bridge_fault'],96))
            if report['fault']:
                report['fault']['instruction_mapping']=describe_fault_instruction(handle,report['fault'])
                report['fault']['access_address_mapping']=describe_fault_instruction(
                    handle, {'instruction':report['fault']['address']})
                report['fault']['access_kind']={0:'read',1:'write',8:'execute'}.get(report['fault']['access'],'unknown')
                address=int(report['fault']['address'],16)
                iat=pe.OPTIONAL_HEADER.DATA_DIRECTORY[12]
                report['fault']['access_in_bridge_iat']=bool(
                    iat.Size and image_base+iat.VirtualAddress <= address < image_base+iat.VirtualAddress+iat.Size)
        if b'bridge_recovered_faults' in exports:
            report['recovered_tail_faults']=struct.unpack('<I',bytes_at(handle,image_base+exports[b'bridge_recovered_faults'],4))[0]
        if work:report['work_result_hex']=p['bytes_at'](handle,work,len(work_payload)).hex()
    except Exception as exc:
        report['error']=repr(exc)
        report['failure_stage']=stage
        report['winerror']=getattr(exc,'winerror',None)
        report['traceback']=traceback.format_exc()
    finally:
        module_unloaded=not remote_module
        if manual_mapped:
            if safe and handle and not remote_thread_active:
                try:
                    status=int(x['unmap_section'](handle,view)) & 0xffffffff
                    report['image_unmap_status']=hex(status)
                    image_unmapped=(status == 0)
                    module_unloaded=image_unmapped
                    if not image_unmapped:
                        report['image_mapping_retained']=True
                        report['allocations_retained']=True
                        safe=False
                except Exception as exc:
                    report['image_unmap_error']=repr(exc)
                    report['image_mapping_retained']=True
                    report['allocations_retained']=True
                    module_unloaded=False
                    safe=False
            else:
                report['image_mapping_retained']=True
                report['allocations_retained']=True
                module_unloaded=False
        if loader_succeeded and not remote_module:
            # LoadLibraryW succeeded but the module could not be identified;
            # do not claim that the target image was released.
            module_unloaded=False
            report['image_module_unknown']=True
            report['allocations_retained']=True
            safe=False
        if remote_thread_active:
            # A timed-out remote thread may still be executing after its
            # handle is closed. Keep all target allocations quarantined.
            report['remote_thread_retained']=True
            report['allocations_retained']=True
            safe=False
        if handle and memory is not None and remote_module and safe:
            try:
                module_report=remote_free_library(memory,remote_module,free_library_address)
                report['image_unload']=module_report
                module_unloaded=bool(module_report['unloaded'])
                if module_unloaded:
                    try:
                        remaining=h['module_base'](memory,image.name,refresh=True) or 0
                    except Exception as exc:
                        report['image_unload_verify_error']=repr(exc)
                        remaining=1
                    report['image_unload']['remaining_base']=hex(remaining)
                    module_unloaded=not remaining
            except Exception as exc:
                report['image_unload_error']=repr(exc)
                module_unloaded=False
        if load_path and loader_completed and handle:
            try:
                path_freed=bool(p['free'](handle,load_path,0,0x8000))
            except Exception as exc:
                report['image_path_free_error']=repr(exc)
                path_freed=False
            report['image_path_freed_on_cleanup']=path_freed
            if path_freed:
                load_path=None
        if load_path:
            report['image_path_retained']=True
            report['allocations_retained']=True
            safe=False
        if remote_module and not module_unloaded:
            report['image_module_retained']=True
            report['allocations_retained']=True
        if file:
            p['close'](file)
        if section:
            p['close'](section)
        if thread:p['close'](thread)
        if handle:
            if safe and not remote_thread_active and module_unloaded:
                for label,address in (('work_freed',work),('block_freed',block)):
                    if address:
                        try:
                            released=bool(p['free'](handle,address,0,0x8000))
                        except Exception as exc:
                            report[label+'_error']=repr(exc)
                            released=False
                        report[label]=released
                        if not released:
                            safe=False
                            report['allocations_retained']=True
                if safe:
                    report['image_unmap_status']='0x0'
            elif work or block:
                report['allocations_retained']=True
            p['close'](handle)
        if memory is not None:
            report['remote_api_resolution']=dict(getattr(memory,'remote_api_resolution',{}))
        report['safe_to_release']=bool(
            safe and not remote_thread_active and module_unloaded and
            not load_path and not report.get('allocations_retained'))
        report['cleanup_verified']=report['safe_to_release']
    return report
def _retryable_hook_install_failure(report):
    state=report.get('after_cleanup') or report.get('after_send') or {}
    trace=state.get('bridge_install_trace','')
    return bool(
        report.get('safe_to_release') and not report.get('allocations_retained')
        and state.get('stage') == 2 and not state.get('hook')
        and state.get('callback_count') == 0 and state.get('callback_tid') == 0
        and state.get('query_stage') == 0
        and state.get('active',0) == 0
        and (not state.get('unwind_registered') or state.get('unwind_removed'))
        and (trace in ('0x105','0x106') or state.get('last_error') in (126,))
    )


def _retry_summary(report):
    state=report.get('after_cleanup') or report.get('after_send') or {}
    return dict(
        route_attempt=report.get('route_attempt'),
        image_route=report.get('image_route'),
        hook_install_api=report.get('hook_install_api'),
        image_unwind=report.get('image_unwind'),
        image_loader=report.get('image_loader'),
        bridge_install_trace=state.get('bridge_install_trace'),
        last_error=state.get('last_error'),
        exception_code=state.get('exception_code'),
        fault=report.get('fault'),
        transport_error=report.get('error'),
        remote_api_resolution=report.get('remote_api_resolution'),
        post_thread=report.get('post_thread'),
        unstarted_cleanup_verified=report.get('unstarted_cleanup_verified'),
        safe_to_release=report.get('safe_to_release'),
    )


def _apphelp_install_read_fault(report):
    """Only recover the observed pre-callback SHIM null-read, after cleanup."""
    if not _retryable_hook_install_failure(report):
        return False
    fault=report.get('fault') or {}
    mapping=fault.get('instruction_mapping') or {}
    name=str(mapping.get('mapped_file','')).replace('\\','/').lower().rsplit('/',1)[-1]
    try:
        address=int(str(fault.get('address','')),16)
    except ValueError:
        return False
    return bool(report.get('image_route')=='sec_image_fallback' and name=='apphelp.dll'
        and report.get('hook_install_api')!='NtUserSetWindowsHookEx'
        and fault.get('code')=='0xc0000005' and fault.get('access')==0
        and 0 <= address < 0x1000)


def dispatch(pid,hwnd,tid,image,tls_index,work_payload,kind="hero"):
    first=_dispatch_once(
        pid,hwnd,tid,image,tls_index,work_payload,kind=kind,attempt=1,
        delivery_mode='thread_posted',
    )
    # A thread can expose a queue only after its first message-pump turn. If
    # posting fails, the route has already cleaned up or quarantined itself;
    # a window-send fallback is allowed only after that evidence is complete.
    if (not first.get('callback_verified') and first.get('safe_to_release')
            and not first.get('allocations_retained')
            and first.get('message_delivery')=='thread_posted'
            and first.get('post_thread') is not None
            and (first.get('post_thread') or {}).get('completed') is True
            and (not (first.get('post_thread') or {}).get('enqueued',False)
                 or first.get('unstarted_cleanup_verified') is True)):
        fallback=_dispatch_once(pid,hwnd,tid,image,tls_index,work_payload,kind=kind,
            attempt=2,delivery_mode='send')
        fallback['same_route_retry']={'attempted':True,
            'reason':('thread_message_not_consumed_after_cleanup'
                if (first.get('post_thread') or {}).get('enqueued')
                else 'thread_queue_unavailable_after_cleanup'),
            'fallback_route':fallback.get('route_policy'),
            'first_attempt':_retry_summary(first)}
        return fallback
    if not _retryable_hook_install_failure(first):
        first['same_route_retry']={'attempted':False}
        return first
    if _apphelp_install_read_fault(first):
        second=_dispatch_once(pid,hwnd,tid,image,tls_index,work_payload,kind=kind,
            attempt=2,delivery_mode='send',hook_api='win32u')
        second['same_route_retry']={'attempted':True,
            'reason':'clean_apphelp_install_read_fault',
            'fallback_route':second.get('route_policy'),'first_attempt':_retry_summary(first)}
        return second
    # Reinitialize only after the first route proved that no callback ran and
    # every resource was released. The compatibility route changes both the
    # hook delivery mechanism and message delivery; normal calls stay on the
    # synchronous route and pay no fallback cost.
    time.sleep(0.02)
    second=_dispatch_once(
        pid,hwnd,tid,image,tls_index,work_payload,kind=kind,attempt=2,
        delivery_mode='posted',
    )
    second['same_route_retry']={
        'attempted':True,
        'reason':'clean_getmessage_compatibility_fallback',
        'fallback_route':second.get('route_policy'),
        'first_attempt':_retry_summary(first),
    }
    return second
