"""Build in workplace; reuse an existing runtime. Never downloads models or touches user data."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from string import Template

ROOT=Path(__file__).resolve().parent.parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--iscc',default=os.environ.get('CLASSNOTE_ISCC',''))
    parser.add_argument('--tools',default=str(ROOT/'workplace'/'build-tools'/'python'))
    parser.add_argument('--app-only',action='store_true')
    parser.add_argument('--output-root',type=Path,help='Candidate output directory within workplace')
    parser.add_argument('--runtime',type=Path,default=ROOT/'workplace'/'release-runtime')
    parser.add_argument('--clean',action='store_true',help='Recreate PyInstaller analysis and cache')
    args=parser.parse_args()
    module=ast.parse((ROOT/'scripts'/'classnote_runtime.py').read_text(encoding='utf8'))
    version=next(ast.literal_eval(n.value) for n in module.body if isinstance(n,ast.Assign)
                 and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))
    numbers=tuple(int(n) for n in version.split('.'))
    if not 2<=len(numbers)<=4 or any(n<0 or n>65535 for n in numbers):
        raise SystemExit('Version must contain two to four numeric components.')
    numbers+= (0,)*(4-len(numbers))
    out=(args.output_root or ROOT/'workplace'/'candidates'/version).resolve()
    if not out.is_relative_to((ROOT/'workplace').resolve()) or out.is_junction() or out.is_symlink():
        raise SystemExit('Build output must stay within workplace.')
    out.mkdir(parents=True,exist_ok=True)
    runtime=args.runtime.resolve()
    manifest_path=runtime/'runtime-manifest.json'
    if not manifest_path.is_file():
        raise SystemExit('Prepare the reviewed distribution runtime first; see docs/构建与发布.md.')
    manifest=json.loads(manifest_path.read_text(encoding='utf8'))
    for name,expected in manifest['files'].items():
        path=(runtime/name).resolve()
        if not path.is_relative_to(runtime) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise SystemExit('Distribution runtime changed: '+name)
    analysis_dir=out/'build'
    if analysis_dir.exists():
        if analysis_dir.resolve().parent!=out.resolve() or analysis_dir.is_symlink() or analysis_dir.is_junction():
            raise SystemExit('Refusing to delete an unexpected analysis cache path.')
        shutil.rmtree(analysis_dir)
    env=os.environ.copy()
    env['PYTHONPATH']=str(runtime)+os.pathsep+args.tools+os.pathsep+env.get('PYTHONPATH','')
    env['CLASSNOTE_BUILD_RUNTIME']=str(runtime)
    version_file=out/'version_info.txt'
    version_file.write_text(Template((ROOT/'packaging'/'version_info.txt').read_text(encoding='utf8')).substitute(
        version_tuple=repr(numbers),numeric_version='.'.join(map(str,numbers)),version=version),encoding='utf8',newline='\n')
    env['CLASSNOTE_VERSION_INFO']=str(version_file)
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    env['PYINSTALLER_CONFIG_DIR']=str(out/'cache')
    (out/'tmp').mkdir(parents=True,exist_ok=True)
    env.update(TEMP=str(out/'tmp'),TMP=str(out/'tmp'))
    command=[sys.executable,'-B','-m','PyInstaller','--noconfirm',
             '--distpath',str(out/'dist'),'--workpath',str(out/'build'),str(ROOT/'packaging'/'ClassNote.spec')]
    if args.clean:command.insert(4,'--clean')
    subprocess.run(command,env=env,cwd=ROOT,check=True)
    internal=out/'dist'/'ClassNote'/'_internal'
    if (internal/'av.libs').exists() or any(internal.rglob('msvcp140-*.dll')):
        raise SystemExit('Unreviewed upstream wheel libraries found in bundle.')
    for path in (runtime/'microsoft_crt').glob('*.dll'):
        destination=internal/path.name
        shutil.copy2(path,destination)
    shutil.copy2(manifest_path,internal/'runtime-manifest.json')
    if args.app_only:return
    compiler=args.iscc or shutil.which('iscc') or str(ROOT/'workplace'/'build-tools'/'InnoSetup'/'ISCC.exe')
    if not Path(compiler).is_file():raise SystemExit('Inno Setup compiler not found; specify --iscc.')
    installer_output=out/'installer'
    installer_output.mkdir(exist_ok=True)
    subprocess.run([compiler,'/Qp','/DAppVersion='+version,'/DAppNumericVersion='+'.'.join(map(str,numbers)),
                    '/DAppDist='+str(out/'dist'/'ClassNote'),'/DReleaseOutput='+str(installer_output),
                    str(ROOT/'packaging'/'ClassNote.iss')],cwd=ROOT,check=True)

if __name__=='__main__':main()
