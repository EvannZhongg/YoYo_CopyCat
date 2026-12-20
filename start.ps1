$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    uv venv --python 3.12
    if ($LASTEXITCODE) { throw 'Could not create .venv' }
    uv pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Could not install dependencies' }
}
$build = Get-Item -LiteralPath 'dist/index.html' -ErrorAction SilentlyContinue
$sources = Get-ChildItem -LiteralPath 'web', 'models/manifest.json', 'package-lock.json' -File -ErrorAction SilentlyContinue
$fromSource = (Test-Path -LiteralPath 'web/index.html') -and (Test-Path -LiteralPath 'package-lock.json')
if (-not $build -or ($fromSource -and ($sources | Where-Object { $_.LastWriteTimeUtc -gt $build.LastWriteTimeUtc }))) {
    if (-not (Test-Path -LiteralPath 'node_modules/.bin/vite.cmd')) {
        npm.cmd ci
        if ($LASTEXITCODE) { throw 'Could not install frontend dependencies' }
    }
    npm.cmd run build
    if ($LASTEXITCODE) { throw 'Could not build frontend' }
}
& .venv/Scripts/python.exe -c "from copycat.motion import weights; print(weights())"
if ($LASTEXITCODE) { throw 'Check models/manifest.json and the RTMW file' }
& .venv/Scripts/python.exe -m uvicorn server:app --host 127.0.0.1 --port 8765
