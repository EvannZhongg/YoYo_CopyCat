$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    uv venv --python 3.12
    if ($LASTEXITCODE) { throw 'Could not create .venv' }
    uv pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Could not install dependencies' }
}
if (-not (Test-Path -LiteralPath 'dist/index.html')) {
    npm ci
    if ($LASTEXITCODE) { throw 'Could not install frontend dependencies' }
    npm run build
    if ($LASTEXITCODE) { throw 'Could not build frontend' }
}
& .venv/Scripts/python.exe -c "from motion import weights; print(weights())"
if ($LASTEXITCODE) { throw 'Check models/manifest.json and the RTMW file' }
& .venv/Scripts/python.exe -m uvicorn server:app --host 127.0.0.1 --port 8765
