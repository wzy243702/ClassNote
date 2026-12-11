from pathlib import Path
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

repo = Path(SPECPATH).parent
runtime = Path(os.environ['CLASSNOTE_BUILD_RUNTIME'])
data = [(str(repo/'assets'), 'assets'), (str(repo/'LICENSE'), '.'),
        (str(repo/'THIRD_PARTY_NOTICES.md'), '.'), (str(repo/'docs'/'licenses'), 'licenses')]
data += collect_data_files('faster_whisper')
libs = [item for item in collect_dynamic_libs('ctranslate2') if 'cudnn' not in Path(item[0]).name.lower()]
libs += [(str(path), 'classnote_ffmpeg') for path in (runtime/'classnote_ffmpeg').glob('*.dll')]

a = Analysis([str(repo/'packaging'/'entry.py')], pathex=[str(runtime),str(repo/'scripts')],
             binaries=libs, datas=data, hiddenimports=['classnote_settings','psutil','tokenizers','onnxruntime'],
             hookspath=[], hooksconfig={}, runtime_hooks=[],
             excludes=['pytest','unittest','IPython','matplotlib','torch','tensorflow','transformers',
                       'hf_xet','pip','setuptools','wheel','av.__main__'], noarchive=False)
a.binaries=[item for item in a.binaries if 'cudnn' not in item[0].lower() and 'cublas' not in item[0].lower()]
# Python uses its self-contained ONNX extension, not the separately shipped C API.
# NumPy's DLL directory is registered by its initialization code; keep one BLAS copy.
a.binaries=[item for item in a.binaries if Path(item[0]).name.lower()!='onnxruntime.dll'
            and not (Path(item[0]).parent==Path('.') and Path(item[0]).name.startswith('libscipy_openblas'))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ClassNote',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          icon=str(repo/'assets'/'classnote.ico'), version=os.environ['CLASSNOTE_VERSION_INFO'])
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ClassNote')
