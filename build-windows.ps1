$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$TaskPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $TaskPython)) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Для разработки требуется Python 3.12' }
}
& $TaskPython -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить зависимости' }
& $TaskPython -m unittest discover -v
if ($LASTEXITCODE -ne 0) { throw 'Тесты не прошли' }
& $TaskPython scripts/make_icons.py
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'build\pyinstaller-cache'
$TaskVersion = & $TaskPython -c "from funtime_finance import __version__; print(__version__)"
$TaskDist = Join-Path 'dist' $TaskVersion
$TaskBundle = Join-Path $TaskDist 'FunTimeFinance'
& $TaskPython -m PyInstaller --clean --noconfirm --distpath $TaskDist FunTimeFinance.spec
if ($LASTEXITCODE -ne 0) { throw 'Сборка не удалась' }
& $TaskPython scripts/check_bundle.py
if ($LASTEXITCODE -ne 0) { throw 'Код сборки не совпадает с исходниками' }
& $TaskPython scripts/collect_licenses.py $TaskBundle
Copy-Item -LiteralPath 'README.md','THIRD_PARTY_NOTICES.md','VERIFICATION.md','CHANGELOG.md' -Destination $TaskBundle
$TaskAssets = Join-Path $TaskDist 'release-assets'
& $TaskPython scripts/package_release.py --bundle $TaskBundle --output $TaskAssets --platform windows-x64
if ($LASTEXITCODE -ne 0) { throw 'Не удалось подготовить ZIP' }
& $TaskPython scripts/build_installer.py --bundle $TaskBundle --output $TaskAssets
if ($LASTEXITCODE -ne 0) { throw 'Не удалось подготовить установщик. Нужен Inno Setup 6 или ISCC_PATH' }
Write-Host "Готово: установщик и ZIP находятся в $TaskAssets."
