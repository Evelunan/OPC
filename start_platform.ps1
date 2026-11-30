param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv 未安装或不在 PATH 中' }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm 未安装或不在 PATH 中' }
if (-not (Test-Path (Join-Path $root '.env'))) { throw '请先从 .env.example 创建根目录 .env' }

Write-Host "启动后端: http://127.0.0.1:$BackendPort"
$backendProcess = Start-Process -FilePath 'uv' -ArgumentList @('run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$BackendPort") -WorkingDirectory $backend -WindowStyle Hidden -PassThru
try {
    if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
        Push-Location $frontend
        try { npm install } finally { Pop-Location }
    }
    Write-Host "启动前端: http://127.0.0.1:$FrontendPort"
    $env:VITE_BACKEND_URL = "http://127.0.0.1:$BackendPort"
    Push-Location $frontend
    try { npm run dev -- --port $FrontendPort } finally { Pop-Location }
} finally {
    if (-not $backendProcess.HasExited) {
        taskkill /F /T /PID $backendProcess.Id | Out-Null
    }
}
