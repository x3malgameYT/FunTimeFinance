"""Copy actual installed dependency notices into the binary distribution."""
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys

root=Path(__file__).resolve().parents[1]
target=(Path(sys.argv[1]) if len(sys.argv)>1 else root/'dist/FunTimeFinance')/'licenses'
target.mkdir(parents=True,exist_ok=True)
for name in ('PySide6','PySide6_Essentials','PySide6_Addons','shiboken6','pyqtgraph','numpy','regex','pyinstaller'):
    package=distribution(name)
    for entry in package.files or []:
        path=Path(str(entry))
        if any(token in path.name.lower() for token in ('license','copying','notice')) and path.suffix.lower() not in ('.py','.pyc'):
            source=Path(package.locate_file(entry))
            if source.is_file():
                destination=target/name/path
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,destination)
python_license=Path(sys.base_prefix)/'LICENSE.txt'
if python_license.is_file():shutil.copy2(python_license,target/'PYTHON-LICENSE.txt')
print('Dependency license files copied')
