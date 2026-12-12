"""Windows Shell/OLE drops, including MTP phones. Standard library only."""
import ctypes as c
import hashlib
from pathlib import Path
import shutil
import traceback
import uuid

P=c.c_void_p;U=c.c_uint32;H=c.c_long

class GUID(c.Structure):
    _fields_=[('a',U),('b',c.c_uint16),('d',c.c_uint16),('tail',c.c_ubyte*8)]
    def __init__(self,value):super().__init__();c.memmove(c.byref(self),uuid.UUID(value).bytes_le,16)

class PropertyKey(c.Structure):_fields_=[('fmtid',GUID),('pid',U)]
class Point(c.Structure):_fields_=[('x',c.c_long),('y',c.c_long)]
class Target(c.Structure):_fields_=[('vtable',c.POINTER(P))]

IID_UNKNOWN=GUID('00000000-0000-0000-c000-000000000046')
IID_DROP=GUID('00000122-0000-0000-c000-000000000046')
IID_ARRAY=GUID('b63ea76d-1f85-456f-a19c-48159efa858b')
IID_ITEM=GUID('43826d1e-e718-42ee-bc55-a1e261c37bfe')
IID_ITEM2=GUID('7e9fb0d3-919f-4307-ab2e-9b1860310c93')
IID_OPERATION=GUID('947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8')
CLSID_OPERATION=GUID('3ad05575-8857-4850-9277-11b85bdb8e09')
SIZE_KEY=PropertyKey(GUID('b725f130-47ef-101a-a5f1-02608c9eebac'),12)
NAME_KEY=PropertyKey(GUID('41cf5ae0-f75a-4806-bd87-59c7d9248eb9'),100)
ole=c.WinDLL('ole32');shell=c.WinDLL('shell32');user=c.WinDLL('user32')

def api(dll,name,result,args):
    fn=getattr(dll,name);fn.restype=result;fn.argtypes=args;return fn

initialize=api(ole,'OleInitialize',H,[P]);uninitialize=api(ole,'OleUninitialize',None,[])
register=api(ole,'RegisterDragDrop',H,[P,P]);revoke=api(ole,'RevokeDragDrop',H,[P])
free=api(ole,'CoTaskMemFree',None,[P])
create=api(ole,'CoCreateInstance',H,[c.POINTER(GUID),P,U,c.POINTER(GUID),c.POINTER(P)])
array_from_data=api(shell,'SHCreateShellItemArrayFromDataObject',H,[P,c.POINTER(GUID),c.POINTER(P)])
get_pidl=api(shell,'SHGetIDListFromObject',H,[P,c.POINTER(P)])
pidl_size=api(shell,'ILGetSize',U,[P])
item_from_pidl=api(shell,'SHCreateItemFromIDList',H,[P,c.POINTER(GUID),c.POINTER(P)])
item_from_path=api(shell,'SHCreateItemFromParsingName',H,[c.c_wchar_p,P,c.POINTER(GUID),c.POINTER(P)])
ancestor=api(user,'GetAncestor',P,[P,U])

def check(hr,operation):
    if hr<0:raise OSError(f'{operation}（Windows 错误 0x{hr&0xffffffff:08X}）')

def call(ptr,index,result,args,*values):
    table=c.cast(ptr,c.POINTER(c.POINTER(P))).contents
    return c.WINFUNCTYPE(result,P,*args)(table[index])(ptr,*values)

def release(ptr):
    if ptr:call(ptr,2,U,[])

def name_of(item,kind):
    text=P()
    check(call(item,5,H,[U,c.POINTER(P)],kind,c.byref(text)),'读取文件名称')
    try:return c.wstring_at(text)
    finally:free(text)

def snapshot(item):
    """Copy PIDL bytes now; do not retain the drag IDataObject after Drop."""
    try:path=name_of(item,0x80058000)
    except OSError:path=None
    # MTP's parsing name is often an object GUID, not the visible filename.
    name=Path(path).name if path else name_of(item,0)
    result={'name':name,'path':path,'size':None}
    if not path:
        pidl=P();check(get_pidl(item,c.byref(pidl)),'读取手机文件标识')
        try:result['pidl']=c.string_at(pidl,pidl_size(pidl))
        finally:free(pidl)
        extended=P()
        if call(item,0,H,[c.POINTER(GUID),c.POINTER(P)],c.byref(IID_ITEM2),c.byref(extended))>=0:
            try:
                filename=P()
                if call(extended,17,H,[c.POINTER(PropertyKey),c.POINTER(P)],c.byref(NAME_KEY),c.byref(filename))>=0 and filename:
                    try:result['name']=c.wstring_at(filename) or name
                    finally:free(filename)
                size=c.c_uint64()
                if call(extended,19,H,[c.POINTER(PropertyKey),c.POINTER(c.c_uint64)],c.byref(SIZE_KEY),c.byref(size))>=0 and size.value>0:
                    result['size']=size.value
            finally:release(extended)
    return result

def read_drop(data):
    array=P();check(array_from_data(data,c.byref(IID_ARRAY),c.byref(array)),'读取拖入文件')
    try:
        count=U();check(call(array,7,H,[c.POINTER(U)],c.byref(count)),'读取文件数量')
        entries=[]
        for i in range(count.value):
            item=P();check(call(array,8,H,[U,c.POINTER(P)],i,c.byref(item)),'读取录音')
            try:entries.append(snapshot(item))
            finally:release(item)
        if not entries:raise ValueError('没有收到文件，请将录音文件拖入蓝色区域。')
        return entries
    finally:release(array)

class NativeFileDrop:
    def __init__(self,widgets,events,enabled):
        check(initialize(None),'初始化 Windows 拖放');self.initialized=True
        self.events=events;self.enabled=enabled;self.accepted=False;self.refs=1;self.handles=[]
        Q=c.WINFUNCTYPE(H,P,c.POINTER(GUID),c.POINTER(P))
        R=c.WINFUNCTYPE(U,P)
        E=c.WINFUNCTYPE(H,P,P,U,Point,c.POINTER(U))
        O=c.WINFUNCTYPE(H,P,U,Point,c.POINTER(U))
        L=c.WINFUNCTYPE(H,P)
        self.callbacks=[Q(self.query),R(self.addref),R(self.release),E(self.enter),O(self.over),L(self.leave),E(self.drop)]
        self.table=(P*7)(*(c.cast(fn,P).value for fn in self.callbacks));self.target=Target(self.table)
        handles=[]
        for widget in widgets:
            hwnd=widget.winfo_id();handles.extend((ancestor(hwnd,2),hwnd))
        try:
            for hwnd in dict.fromkeys(handles):
                if hwnd:check(register(hwnd,c.byref(self.target)),'注册录音拖放区域');self.handles.append(hwnd)
        except Exception:self.close();raise

    def query(self,this,iid,out):
        if bytes(iid.contents) in (bytes(IID_UNKNOWN),bytes(IID_DROP)):
            out[0]=this;self.refs+=1;return 0
        out[0]=None;return -2147467262

    def addref(self,this):self.refs+=1;return self.refs
    def release(self,this):self.refs=max(0,self.refs-1);return self.refs

    def enter(self,this,data,keys,point,effect):
        array=P();self.accepted=False
        try:
            if self.enabled():
                hr=array_from_data(data,c.byref(IID_ARRAY),c.byref(array))
                self.accepted=hr>=0
        except Exception:self.accepted=False
        finally:release(array)
        effect[0]=(effect[0]&1) if self.accepted else 0
        self.events.put(('drop_hover',self.accepted));return 0

    def over(self,this,keys,point,effect):effect[0]=(effect[0]&1) if self.accepted and self.enabled() else 0;return 0
    def leave(self,this):self.accepted=False;self.events.put(('drop_hover',False));return 0

    def drop(self,this,data,keys,point,effect):
        allowed=effect[0]&1;effect[0]=0;self.events.put(('drop_hover',False))
        try:
            if allowed and self.enabled():
                entries=read_drop(data);self.events.put(('drop_items',entries));effect[0]=1
        except Exception:self.events.put(('drop_error',traceback.format_exc()))
        self.accepted=False;return 0

    def close(self):
        for hwnd in reversed(self.handles):revoke(hwnd)
        self.handles.clear()
        if self.initialized:uninitialize();self.initialized=False

def shell_copy(entry,destination):
    """IFileOperation copies Shell/MTP items; never requests move or delete."""
    source=P();folder=P();operation=P();buffer=c.create_string_buffer(entry['pidl'])
    try:
        check(item_from_pidl(buffer,c.byref(IID_ITEM),c.byref(source)),'连接手机录音（请保持手机解锁和 USB 连接）')
        check(item_from_path(str(destination.parent),None,c.byref(IID_ITEM),c.byref(folder)),'打开录音副本目录')
        check(create(c.byref(CLSID_OPERATION),None,1,c.byref(IID_OPERATION),c.byref(operation)),'创建手机复制任务')
        # Silent/error UI off, collision renaming on. Destination is a new private
        # staging directory; existing recordings are never overwritten.
        check(call(operation,5,H,[U],0x60c),'设置安全复制参数')
        check(call(operation,16,H,[P,P,c.c_wchar_p,P],source,folder,destination.name,None),'准备复制手机录音')
        hr=call(operation,21,H,[]);aborted=c.c_int()
        check(call(operation,22,H,[c.POINTER(c.c_int)],c.byref(aborted)),'核对复制状态')
        check(hr,'复制手机录音')
        if aborted.value:raise OSError('手机复制未完成，请保持手机解锁并重新拖入。')
        if not destination.is_file():raise OSError('复制未生成完整文件，请检查手机连接。')
        if entry.get('size') is not None and destination.stat().st_size!=entry['size']:
            raise OSError('手机来源与本地副本大小不一致，未加入转写。')
    finally:release(operation);release(folder);release(source)

def import_items(entries,backend,notify,stop):
    paths=[];errors=[];staging=None
    check(initialize(None),'初始化手机复制线程')
    try:
        for index,entry in enumerate(entries,1):
            if stop.is_set():raise backend.JobCancelled()
            if entry.get('path'):paths.append(entry['path']);continue
            key=hashlib.sha256(entry['pidl']).hexdigest()[:24]
            failure=backend.LOG/('手机导入失败_'+key+'.log')
            try:
                name=entry['name']
                if Path(name).name!=name or Path(name).suffix.lower() not in backend.FORMATS:
                    raise ValueError('请拖入 AAC、M4A、MP3、WAV、FLAC 录音或 MP4 视频文件。')
                if staging is None:
                    staging=backend.LOG/('手机导入_'+uuid.uuid4().hex);staging.mkdir()
                directory=staging/str(index);directory.mkdir();target=directory/name
                notify({'type':'phase','stage':f'从手机复制录音 {index}/{len(entries)}','file':name})
                shell_copy(entry,target)
                backend.probe(target)
                copied,_=backend.copy_audio(target)
                paths.append(str(copied))
                failure.unlink(missing_ok=True)
            except Exception as exc:
                # Persist here, before the GUI can close or a later item cancels.
                details=f"{entry['name']}：{exc}"
                failure.write_text(details+'\n\n'+traceback.format_exc(),encoding='utf-8')
                errors.append(details+'\n错误日志：'+str(failure))
    finally:
        try:
            if staging and staging.is_relative_to(backend.LOG) and staging.name.startswith('手机导入_'):
                try:shutil.rmtree(staging)
                except OSError:
                    failure=backend.LOG/(staging.name+'_清理失败.log')
                    failure.write_text(traceback.format_exc(),encoding='utf-8')
                    errors.append('录音已保留，但临时目录未能清理：'+str(staging)+'\n错误日志：'+str(failure))
        finally:uninitialize()
    return {'paths':paths,'errors':errors}
