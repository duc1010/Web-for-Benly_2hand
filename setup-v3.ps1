$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Install Docker Desktop for Windows first.'
}
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop and wait until its engine is running.' }
if (-not (Test-Path .env)) {
    $db = [Guid]::NewGuid().ToString('N')
    $admin = [Guid]::NewGuid().ToString('N')
    @("POSTGRES_PASSWORD=$db","ADMIN_PASSWORD=$admin","OLLAMA_MODEL=qwen3:4b") | Set-Content -Encoding ascii .env
}
New-Item -ItemType Directory -Path imports -Force | Out-Null
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose startup failed.' }
Write-Host 'Website: http://localhost:8001'
Write-Host 'Admin: http://localhost:8001/admin (password in .env)'
Write-Host 'Health: http://localhost:8001/api/health'
