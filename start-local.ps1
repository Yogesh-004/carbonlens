$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
$moduleArgs = @('-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000')
if (Test-Path '.runtime-paths.json') {
    $python = 'C:/Program Files/PostgreSQL/18/pgAdmin 4/python/python.exe'
    $moduleArgs = @('tools/local_runtime.py', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000')
}
if (-not (Test-Path $python)) { throw 'Install Python dependencies using the README first.' }
if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $python -ArgumentList $moduleArgs -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput 'logs/backend.log' -RedirectStandardError 'logs/backend-error.log' | Out-Null
}
if (-not (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath 'node.exe' -ArgumentList @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort') -WorkingDirectory (Join-Path $PSScriptRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput 'logs/frontend.log' -RedirectStandardError 'logs/frontend-error.log' | Out-Null
}
Write-Output 'Frontend: http://127.0.0.1:5173 | Backend: http://127.0.0.1:8000/docs'
