#!/usr/bin/env bash
# End-user installer. Requires a Linux binary distribution alongside this file.
# No Python, pip, sudo or network access required.
set -euo pipefail
source_dir="$(cd -- "$(dirname -- "$0")" && pwd)/FunTimeFinance"
target_dir="${XDG_DATA_HOME:-$HOME/.local/share}/FunTimeFinance/app"
desktop_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if [[ ! -f "$source_dir/FunTimeFinance" ]]; then
    printf 'Extract the Linux archive first. Expected: %s\n' "$source_dir/FunTimeFinance" >&2
    exit 1
fi
mkdir -p "$target_dir" "$desktop_dir"
cp -a "$source_dir/." "$target_dir/"
chmod +x "$target_dir/FunTimeFinance"
cat > "$desktop_dir/funtime-finance.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FunTime Finance
Comment=Учёт торговли, ресурсов и производства
Exec="$target_dir/FunTimeFinance"
Icon=$target_dir/_internal/funtime_finance/assets/logo.svg
Terminal=false
Categories=Office;Finance;
StartupWMClass=FunTimeFinance
EOF
chmod +x "$desktop_dir/funtime-finance.desktop"
printf 'Installed. Launch FunTime Finance from the application menu.\n'
