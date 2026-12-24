# 一键启动 LabGuard Reserve 前后端本地演示环境（Windows PowerShell）
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "$root\labguard.db")) {
    Write-Output "[1/3] 初始化数据库与演示种子数据..."
    & "$root\.venv\Scripts\alembic.exe" upgrade head
    & "$root\.venv\Scripts\python.exe" "$root\scripts\seed_demo_data.py"
}

Write-Output "[2/3] 启动 FastAPI 后端 (http://127.0.0.1:8000)..."
Start-Process -FilePath "$root\.venv\Scripts\uvicorn.exe" -ArgumentList "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory $root

Write-Output "[3/3] 启动 React + Vite 前端 (http://localhost:5173)..."
Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory "$root\frontend"

Write-Output "启动命令已发送。API 文档：http://127.0.0.1:8000/docs"
