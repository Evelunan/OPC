param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

$uvPath = (Get-Command uv.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Path
if (-not $uvPath) {
    $installedUv = Join-Path $env:LOCALAPPDATA 'Programs\uv\bin\uv.exe'
    if (Test-Path -LiteralPath $installedUv -PathType Leaf) { $uvPath = $installedUv }
}
if (-not $uvPath) { throw 'uv 未安装或不在 PATH 中' }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm 未安装或不在 PATH 中' }
if (-not (Test-Path (Join-Path $root '.env'))) { throw '请先从 .env.example 创建根目录 .env' }

Write-Host "启动后端: http://127.0.0.1:$BackendPort"
$backendProcess = Start-Process -FilePath $uvPath -ArgumentList @('run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$BackendPort") -WorkingDirectory $backend -WindowStyle Hidden -PassThru
try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ($backendProcess.HasExited) { throw '后端进程已退出，请在 backend/ 下运行 uv run uvicorn app.main:app 查看错误' }
        try {
            $response = Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/api/health" -TimeoutSec 2 -UseBasicParsing
            if ($response.StatusCode -eq 200) { $ready = $true; break }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ready) { throw '后端健康检查超时' }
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
