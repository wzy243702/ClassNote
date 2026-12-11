"""Build in workplace; reuse an existing runtime. Never downloads models or touches user data."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent.parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--iscc',default=os.environ.get('CLASSNOTE_ISCC',''))
    parser.add_argument('--tools',default=str(ROOT/'workplace'/'build-tools'/'python'))
    parser.add_argument('--app-only',action='store_true')
    parser.add_argument('--clean',action='store_true',help='Recreate PyInstaller analysis and cache')
    args=parser.parse_args()
    out=ROOT/'workplace'/'release-build'
    analysis_dir=out/'build'
    if analysis_dir.exists():
        if analysis_dir.resolve().parent!=out.resolve() or analysis_dir.is_symlink() or analysis_dir.is_junction():
            raise SystemExit('Refusing to delete an unexpected analysis cache path.')
        shutil.rmtree(analysis_dir)
    env=os.environ.copy()
    env['PYTHONPATH']=args.tools+os.pathsep+env.get('PYTHONPATH','')
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    env['PYINSTALLER_CONFIG_DIR']=str(out/'cache')
    (out/'tmp').mkdir(parents=True,exist_ok=True)
    env.update(TEMP=str(out/'tmp'),TMP=str(out/'tmp'))
    command=[sys.executable,'-B','-m','PyInstaller','--noconfirm',
             '--distpath',str(out/'dist'),'--workpath',str(out/'build'),str(ROOT/'packaging'/'ClassNote.spec')]
    if args.clean:command.insert(4,'--clean')
    subprocess.run(command,env=env,cwd=ROOT,check=True)
    if args.app_only:return
    compiler=args.iscc or shutil.which('iscc') or str(ROOT/'workplace'/'build-tools'/'InnoSetup'/'ISCC.exe')
    if not Path(compiler).is_file():raise SystemExit('Inno Setup compiler not found; specify --iscc.')
    subprocess.run([compiler,'/Qp',str(ROOT/'packaging'/'ClassNote.iss')],cwd=ROOT,check=True)

if __name__=='__main__':main()
