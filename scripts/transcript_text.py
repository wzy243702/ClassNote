"""Windows text output: keep ASR words and normalize Chinese glyphs locally."""
import ctypes
from ctypes import wintypes

_kernel=ctypes.WinDLL('kernel32',use_last_error=True)
_map=_kernel.LCMapStringEx
_map.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.LPCWSTR,ctypes.c_int,
               wintypes.LPWSTR,ctypes.c_int,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ssize_t]
_map.restype=ctypes.c_int


def simplified(text):
    if not text:return text
    flags=0x02000000  # LCMAP_SIMPLIFIED_CHINESE
    size=_map('zh-CN',flags,text,-1,None,0,None,None,0)
    if not size:raise ctypes.WinError(ctypes.get_last_error())
    output=ctypes.create_unicode_buffer(size)
    if not _map('zh-CN',flags,text,-1,output,size,None,None,0):
        raise ctypes.WinError(ctypes.get_last_error())
    return output.value


def recognized_segment(segment,offset,end):
    start=max(offset,offset+segment.start)
    finish=min(end,offset+segment.end)
    text=segment.text.strip()
    if finish<=start or not text:return None
    score=getattr(segment,'avg_logprob',0)
    return {'start':round(start,3),'end':round(finish,3),'text':text,
            'needs_review':score<-1.0,'avg_logprob':score}
