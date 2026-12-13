"""Compile an offline, per-user Windows installer alongside the portable ZIP."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from funtime_finance import __version__
from funtime_finance.updates import version_tuple
from scripts.package_release import release_files

APP_ID='{6E5820B1-560E-44E5-AF42-F6567D4334F0}'
UNINSTALL_KEY=rf'Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}_is1'

def find_compiler():
    candidates=[os.environ.get('ISCC_PATH'),shutil.which('ISCC.exe'),shutil.which('iscc')]
    for name in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
        value=os.environ.get(name)
        if value:
            candidates.extend((str(Path(value)/'Inno Setup 6/ISCC.exe'),str(Path(value)/'Programs/Inno Setup 6/ISCC.exe')))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():return Path(candidate).resolve()
    raise ValueError('Inno Setup 6 compiler not found. Install it or set ISCC_PATH; it is needed only for building, not by application users.')

def build_installer(bundle,output,compiler=None):
    version_tuple(__version__)
    bundle=Path(bundle).resolve()
    output=Path(output).resolve()
    release_files(bundle,'windows-x64')
    archive=output/f'FunTimeFinance-{__version__}-windows-x64.zip'
    if not archive.is_file():raise ValueError('Build the portable ZIP first; releases must include both formats')
    name=f'FunTimeFinance-{__version__}-windows-x64-setup.exe'
    installer=output/name
    if installer.exists():raise FileExistsError(f'Installer already exists: {installer}')
    compiler=Path(compiler).resolve() if compiler else find_compiler()
    script=Path(__file__).resolve().parents[1]/'installer/FunTimeFinance.iss'
    subprocess.run([str(compiler),'/Qp',f'/DAppVersion={__version__}',f'/DBundleDir={bundle}',f'/DOutputDir={output}',str(script)],check=True)
    if not installer.is_file() or installer.stat().st_size==0:raise ValueError('Installer compilation produced no output')
    with installer.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    sums=output/'SHA256SUMS-windows-x64.txt'
    previous=sums.read_text(encoding='ascii') if sums.exists() else ''
    sums.write_text(previous.rstrip()+'\n'+f'{sha}  {name}\n',encoding='ascii')
    (output/'manifest-windows-installer.json').write_text(json.dumps({'version':__version__,'platform':'windows-x64','type':'per-user-installer','file':name,'sha256':sha,'size':installer.stat().st_size},indent=2)+'\n',encoding='utf-8')
    return installer

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--bundle',type=Path,default=Path('dist/FunTimeFinance'))
    parser.add_argument('--output',type=Path,default=Path('dist/release-assets'))
    args=parser.parse_args()
    print(build_installer(args.bundle,args.output))
