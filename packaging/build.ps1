# Builds "Build Finder (Windows 10).rar" in the project root. Needs pyinstaller and WinRAR.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$tmp = Join-Path $env:TEMP "buildfinder-pack"
$rar = Join-Path $root "Build Finder (Windows 10).rar"
python -m PyInstaller --noconfirm --onedir --console --noupx --name BuildFinder `
    --distpath "$tmp\dist" --workpath "$tmp\work" --specpath $tmp `
    --paths $root --paths "$root\tools" `
    --hidden-import autobuild --hidden-import screen --hidden-import scan_caps `
    --add-data "$root\pbopt\data;pbopt\data" --add-data "$root\pbopt\web;pbopt\web" `
    --add-data "$root\reports\Build_Explorer.html;reports" --add-data "$root\tools\glyphs.npz;." `
    --exclude-module tkinter --exclude-module matplotlib --exclude-module pytest --exclude-module pandas `
    --exclude-module torch --exclude-module torchvision --exclude-module onnxruntime --exclude-module lxml `
    --exclude-module yaml --exclude-module yarl --exclude-module tqdm --exclude-module win32com `
    --exclude-module pythonwin --exclude-module sympy --exclude-module cupy --exclude-module jax `
    --exclude-module IPython --exclude-module anthropic `
    "$PSScriptRoot\BuildFinder.py"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
Copy-Item "$PSScriptRoot\README.txt" "$tmp\dist\BuildFinder\README.txt"
if (Test-Path $rar) { Remove-Item $rar }
Push-Location "$tmp\dist"
& "C:\Program Files\WinRAR\Rar.exe" a -r -m5 -idq $rar BuildFinder
$code = $LASTEXITCODE
Pop-Location
if ($code) { throw "Rar failed" }
& "C:\Program Files\WinRAR\Rar.exe" t -idq $rar
if ($LASTEXITCODE) { throw "The .rar failed its integrity test" }
