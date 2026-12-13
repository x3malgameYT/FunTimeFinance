# Third-party components

FunTime Finance uses the following independently distributed components:

| Component | Project / license information |
| --- | --- |
| Python 3.12 | https://www.python.org/ — Python Software Foundation license |
| PySide6 / Shiboken6 / Qt | https://www.qt.io/qt-for-python — see the included package license texts; Qt LGPL/GPL/commercial licensing options |
| PyQtGraph | https://www.pyqtgraph.org/ — MIT |
| NumPy | https://numpy.org/ — BSD and bundled third-party notices |
| regex | https://pypi.org/project/regex/ — Apache-2.0 AND CNRI-Python |
| PyInstaller (build and bootloader) | https://pyinstaller.org/ — GPL with bootloader exception; see package license |

The original SVG application mark and navigation paths are authored in this project. No external icon font or remote font is loaded. System UI fonts are used.

`licenses/` in a prepared distribution contains license/notice files copied from the actual build environment, including Python's LICENSE.txt. Shared Qt libraries remain separate files in `_internal/`. Qt source downloads are available at https://download.qt.io/official_releases/qt/ and PySide source at https://code.qt.io/cgit/pyside/pyside-setup.git/ . Check the exact component versions in requirements-build.txt and bundled metadata when preparing a public release.

No license for the project's own source code is assigned by this notice; the project owner may select one before publication.
