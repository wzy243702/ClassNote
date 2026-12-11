"""Prepare a separate distribution runtime; never modify the installed environment.

PyAV and NumPy retain their original licenses. Only DLL import names and the
PyAV DLL search path are changed (ClassNote, 2026-12-11).
"""
import argparse
import ctypes
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-bin',required=True,type=Path)
    parser.add_argument('--microsoft-crt',required=True,type=Path)
    parser.add_argument('--output',type=Path,default=Path(__file__).resolve().parents[1]/'workplace/release-runtime')
    args=parser.parse_args()
    stage=args.output.resolve()
    if stage.exists() and any(stage.iterdir()):
        raise SystemExit('Use an empty output directory; existing files are never overwritten.')
    assert importlib.metadata.version('av')=='16.1.0', 'Review and test new PyAV versions before relinking.'
    stage.mkdir(parents=True,exist_ok=True)
    records=[]
    for package in ('av','numpy'):
        source=Path(importlib.metadata.distribution(package).locate_file(package)).resolve()
        assert not stage.is_relative_to(source) and not source.is_relative_to(stage)
        shutil.copytree(source,stage/package,ignore=shutil.ignore_patterns('__pycache__'))
    numpy_libs=Path(importlib.metadata.distribution('numpy').locate_file('numpy.libs'))
    shutil.copytree(numpy_libs,stage/'numpy.libs',ignore=shutil.ignore_patterns('msvcp*.dll'))
    ffmpeg=stage/'classnote_ffmpeg'
    ffmpeg.mkdir()
    for name in ('avcodec-62','avdevice-62','avfilter-11','avformat-62','avutil-60','swresample-6','swscale-9'):
        source=args.ffmpeg_bin/(name+'.dll')
        shutil.copy2(source,ffmpeg/source.name)
    with os.add_dll_directory(str(ffmpeg)):
        library=ctypes.CDLL(str(ffmpeg/'avcodec-62.dll'))
        library.avcodec_license.restype=ctypes.c_char_p
        library.avcodec_configuration.restype=ctypes.c_char_p
        license_text=library.avcodec_license().decode()
        configuration=library.avcodec_configuration().decode()
        assert license_text=='LGPL version 2.1 or later',license_text
        assert '--enable-gpl' not in configuration and '--enable-nonfree' not in configuration
    patterns=[re.compile(rb'(avcodec|avdevice|avfilter|avformat|avutil|swresample|swscale)-(\d+)-[0-9a-f]+\.dll'),
              re.compile(rb'(msvcp140)-[0-9a-f]+\.dll',re.I)]
    for path in [*stage.rglob('*.pyd'),*(stage/'numpy.libs').glob('*.dll')]:
        data=path.read_bytes()
        original=hashlib.sha256(data).hexdigest()
        changes={}
        for pattern in patterns:
            for match in pattern.finditer(data):
                old=match.group()
                new=(match.group(1)+b'-'+match.group(2)+b'.dll') if pattern is patterns[0] else b'msvcp140.dll'
                changes[old]=new
        for old,new in changes.items():
            assert len(new)<=len(old)
            data=data.replace(old+b'\0',new+b'\0'*(len(old)+1-len(new)))
        if changes:
            path.write_bytes(data)
            records.append({'file':str(path.relative_to(stage)),'original_sha256':original,'sha256':digest(path),
                            'import_names':{a.decode():b.decode() for a,b in changes.items()}})
    init=stage/'av/__init__.py'
    text=init.read_text(encoding='utf8')
    start=text.index('# start delvewheel patch')
    end=text.index('# end delvewheel patch')+len('# end delvewheel patch')
    replacement="""# ClassNote: replaceable LGPL FFmpeg DLLs (2026-12-11).
import os as _os
from pathlib import Path as _Path
_classnote_dll_directory = _os.add_dll_directory(str(_Path(__file__).resolve().parent.parent / 'classnote_ffmpeg'))"""
    init.write_text(text[:start]+replacement+text[end:],encoding='utf8')
    numpy_init=stage/'numpy/__init__.py'
    text=numpy_init.read_text(encoding='utf8')
    marker='# start delvewheel patch'
    position=text.index(marker)
    text=text[:position]+"""# ClassNote: use official, unmodified Microsoft CRT files (2026-12-11).
import os as _classnote_os
_classnote_crt_path = _classnote_os.path.join(_classnote_os.path.dirname(__file__), '..', 'microsoft_crt')
if _classnote_os.path.isdir(_classnote_crt_path):
    _classnote_crt_handle = _classnote_os.add_dll_directory(_classnote_crt_path)
"""+text[position:]
    numpy_init.write_text(text,encoding='utf8')
    crt=stage/'microsoft_crt'
    crt.mkdir()
    for path in args.microsoft_crt.glob('*.dll'):
        shutil.copy2(path,crt/path.name)
    assert (crt/'vcruntime140.dll').is_file() and (crt/'msvcp140.dll').is_file()
    files={str(path.relative_to(stage)):digest(path) for path in stage.rglob('*') if path.is_file()}
    manifest={'pyav':importlib.metadata.version('av'),'numpy':importlib.metadata.version('numpy'),
              'ffmpeg_license':license_text,'ffmpeg_configuration':configuration,'changes':records,'files':files}
    (stage/'runtime-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print('Prepared distribution runtime:',len(files),'files;',len(records),'relinked modules')


if __name__=='__main__':main()
