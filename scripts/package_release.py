"""Create updater-compatible archives from a fresh PyInstaller distribution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from funtime_finance import __version__
from funtime_finance.updates import version_tuple

def release_files(bundle,target):
    version_tuple(__version__)
    if target not in ('windows-x64','linux-x64'):raise ValueError('Unsupported platform')
    bundle=Path(bundle).resolve()
    executable=bundle/('FunTimeFinance.exe' if target=='windows-x64' else 'FunTimeFinance')
    if not executable.is_file() or not (bundle/'_internal').is_dir():raise ValueError('Incomplete PyInstaller bundle')
    files=sorted(p for p in bundle.rglob('*') if p.is_file())
    for path in files:
        relative=path.relative_to(bundle)
        # PyInstaller Linux uses relative library symlinks. ZipFile.write
        # dereferences them into ordinary files; links outside the bundle fail.
        if (path.is_symlink() and not path.resolve().is_relative_to(bundle)) or any(part in {'.git','.aws','.codex','.venv','app-versions','updates'} for part in relative.parts) or path.name.lower().endswith(('.db','.sqlite','.sqlite3','.log','-wal','-shm')) or path.name.startswith('.env') or path.name in ('current-version.json','.funtime-install.json'):
            raise ValueError(f'User data or unsafe file found: {relative}')
    return files

def package_release(bundle,output,target):
    bundle=Path(bundle).resolve()
    output=Path(output)
    files=release_files(bundle,target)
    output.mkdir(parents=True,exist_ok=True)
    name=f'FunTimeFinance-{__version__}-{target}.zip'
    archive=output/name
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in files:z.write(path,'FunTimeFinance/'+path.relative_to(bundle).as_posix())
        if target=='linux-x64':z.write(Path(__file__).parent/'install-linux.sh','install-linux.sh')
    with archive.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    (output/f'SHA256SUMS-{target}.txt').write_text(f'{sha}  {name}\n',encoding='ascii')
    (output/f'manifest-{target}.json').write_text(json.dumps({'version':__version__,'platform':target,'file':name,'sha256':sha,'size':archive.stat().st_size},indent=2)+'\n',encoding='utf-8')
    return archive

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--bundle',type=Path,default=Path('dist/FunTimeFinance'))
    parser.add_argument('--output',type=Path,default=Path('dist/release-assets'))
    parser.add_argument('--platform',required=True,choices=['windows-x64','linux-x64'])
    args=parser.parse_args()
    tag=os.environ.get('GITHUB_REF_NAME','')
    if tag.startswith('v') and tag!='v'+__version__:raise SystemExit('Git tag does not match application version')
    print(package_release(args.bundle,args.output,args.platform))
