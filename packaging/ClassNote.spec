from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

repo = Path(SPECPATH).parent
data = [(str(repo/'assets'), 'assets'), (str(repo/'LICENSE'), '.'),
        (str(repo/'THIRD_PARTY_NOTICES.md'), '.'), (str(repo/'docs'/'licenses'), 'licenses')]
data += collect_data_files('faster_whisper')
libs = [item for item in collect_dynamic_libs('ctranslate2') if 'cudnn' not in Path(item[0]).name.lower()]

a = Analysis([str(repo/'packaging'/'entry.py')], pathex=[str(repo/'scripts')],
             binaries=libs, datas=data, hiddenimports=['classnote_settings','psutil','tokenizers','onnxruntime'],
             hookspath=[], hooksconfig={}, runtime_hooks=[],
             excludes=['pytest','unittest','IPython','matplotlib','torch','tensorflow','transformers',
                       'hf_xet','pip','setuptools','wheel','av.__main__'], noarchive=False)
a.binaries=[item for item in a.binaries if 'cudnn' not in item[0].lower() and 'cublas' not in item[0].lower()]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ClassNote',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          icon=str(repo/'assets'/'classnote.ico'), version=str(repo/'packaging'/'version_info.py'))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ClassNote')
