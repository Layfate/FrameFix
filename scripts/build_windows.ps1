param(
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$DistPath = 'dist'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    $outputDirectory = Join-Path $DistPath 'FrameFix'
    & $Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $Python -m ruff check src tests scripts
    if ($LASTEXITCODE -ne 0) { throw 'Lint failed.' }
    & $Python -m mypy src/framefix
    if ($LASTEXITCODE -ne 0) { throw 'Type check failed.' }
    & $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name FrameFix `
        --distpath $DistPath --icon 'src\framefix\assets\framefix-logo.ico' --collect-data framefix `
        --paths src --exclude-module onnx --exclude-module pytest --exclude-module mypy `
        --exclude-module ruff --copy-metadata onnxruntime scripts/framefix_launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    Copy-Item -LiteralPath 'LICENSE','README.md','THIRD_PARTY_NOTICES.md' -Destination $outputDirectory
    Copy-Item -LiteralPath 'docs' -Destination (Join-Path $outputDirectory 'docs') -Recurse -Force
    & $Python scripts/collect_licenses.py (Join-Path $outputDirectory 'third_party')
    if ($LASTEXITCODE -ne 0) { throw 'License collection failed.' }
    $smokeProcess = Start-Process -FilePath (Join-Path (Resolve-Path -LiteralPath $outputDirectory) 'FrameFix.exe') `
        -ArgumentList '--smoke-test' -WindowStyle Hidden -PassThru
    if (-not $smokeProcess.WaitForExit(60000)) {
        Stop-Process -Id $smokeProcess.Id
        throw 'Packaged smoke test timed out.'
    }
    if ($smokeProcess.ExitCode -ne 0) { throw 'Packaged smoke test failed.' }
    Write-Output "Built and smoke-tested $outputDirectory\FrameFix.exe"
}
finally { Pop-Location }
