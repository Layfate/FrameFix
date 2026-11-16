param([string]$Python = '.venv\Scripts\python.exe')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    & $Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $Python -m ruff check src tests scripts
    if ($LASTEXITCODE -ne 0) { throw 'Lint failed.' }
    & $Python -m mypy src/framefix
    if ($LASTEXITCODE -ne 0) { throw 'Type check failed.' }
    & $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name FrameFix `
        --paths src --exclude-module onnx --exclude-module pytest --exclude-module mypy `
        --exclude-module ruff --copy-metadata onnxruntime scripts/framefix_launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    Copy-Item -LiteralPath 'LICENSE','README.md','THIRD_PARTY_NOTICES.md' -Destination 'dist\FrameFix'
    Copy-Item -LiteralPath 'docs' -Destination 'dist\FrameFix\docs' -Recurse -Force
    & $Python scripts/collect_licenses.py 'dist\FrameFix\third_party'
    if ($LASTEXITCODE -ne 0) { throw 'License collection failed.' }
    $smokeProcess = Start-Process -FilePath (Join-Path $projectRoot 'dist\FrameFix\FrameFix.exe') `
        -ArgumentList '--smoke-test' -WindowStyle Hidden -PassThru
    if (-not $smokeProcess.WaitForExit(60000)) {
        Stop-Process -Id $smokeProcess.Id
        throw 'Packaged smoke test timed out.'
    }
    if ($smokeProcess.ExitCode -ne 0) { throw 'Packaged smoke test failed.' }
    Write-Output 'Built and smoke-tested dist\FrameFix\FrameFix.exe'
}
finally { Pop-Location }
