"""Verify all first-party source bytecode matches the PyInstaller PYZ archive."""
from pathlib import Path
import types
import sys
from PyInstaller.archive.readers import ZlibArchiveReader

root=Path(__file__).resolve().parents[1]
archive=ZlibArchiveReader(str(Path(sys.argv[1]) if len(sys.argv)>1 else root/'build/FunTimeFinance/PYZ-00.pyz'))

def signature(code):
    return (code.co_code, code.co_names, code.co_varnames,
            tuple(signature(value) if isinstance(value,types.CodeType) else value for value in code.co_consts))

checked=0
for path in (root/'funtime_finance').rglob('*.py'):
    relative=path.relative_to(root).with_suffix('')
    parts=list(relative.parts)
    if parts[-1]=='__init__':parts.pop()
    name='.'.join(parts)
    if name not in archive.toc:
        if path.name in ('__main__.py','features.py'):continue
        raise SystemExit(f'Missing module: {name}')
    source=compile(path.read_bytes(),str(path),'exec')
    bundled=archive.extract(name)
    if signature(source)!=signature(bundled):raise SystemExit(f'Stale module: {name}')
    checked+=1
print(f'Bundle matches source: {checked} modules')
