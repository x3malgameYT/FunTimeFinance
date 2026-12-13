#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -v
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/make_icons.py
.venv/bin/python -m PyInstaller --noconfirm FunTimeFinance.spec
.venv/bin/python scripts/check_bundle.py
.venv/bin/python scripts/collect_licenses.py
cp README.md THIRD_PARTY_NOTICES.md dist/FunTimeFinance/
cp scripts/install-linux.sh dist/install-linux.sh
chmod +x dist/install-linux.sh dist/FunTimeFinance/FunTimeFinance
tar -C dist -czf dist/FunTimeFinance-linux-x86_64.tar.gz FunTimeFinance install-linux.sh
printf 'Ready: dist/FunTimeFinance-linux-x86_64.tar.gz\n'
