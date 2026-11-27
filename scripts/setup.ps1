# CORIVA GrowthOS 2.0 - idempotent setup, preserves prior credentials
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env'; Write-Host 'Archivo .env creado' -ForegroundColor Cyan }
$envText = [IO.File]::ReadAllText((Join-Path (Get-Location) '.env'))
$template = [IO.File]::ReadAllLines((Join-Path (Get-Location) '.env.example'))
foreach ($line in $template) {
 if ($line -match '^([A-Z][A-Z0-9_]+)=') {
  $name=$Matches[1]
  if ($envText -notmatch "(?m)^$([regex]::Escape($name))=") { $envText += "`n$line" }
 }
}
if ($envText.Contains('CHANGE_ME_GENERATE_WITH_SETUP_SCRIPT')) {
 if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Instala Python 3.11+ para generar contraseñas seguras.' }
 $apiKey = (python -c 'import secrets; print(secrets.token_urlsafe(42))').Trim()
 $dbPass = (python -c 'import secrets; print(secrets.token_urlsafe(32))').Trim()
 $envText = $envText.Replace('APP_API_KEY=CHANGE_ME_GENERATE_WITH_SETUP_SCRIPT', "APP_API_KEY=$apiKey")
 $envText = $envText.Replace('POSTGRES_PASSWORD=CHANGE_ME_GENERATE_WITH_SETUP_SCRIPT', "POSTGRES_PASSWORD=$dbPass")
}
[IO.File]::WriteAllText((Join-Path (Get-Location) '.env'),$envText,(New-Object System.Text.UTF8Encoding($false)))
New-Item -ItemType Directory -Force -Path secrets | Out-Null
Write-Host 'Variables fusionadas; las credenciales existentes se conservaron.' -ForegroundColor Green
Write-Host 'Ejecuta: docker compose up -d --build' -ForegroundColor Cyan
Write-Host 'Web privada: http://localhost:3078'
Write-Host 'API: http://localhost:8078/api/docs'
Write-Host 'Configura AI_PROVIDER=ollama + OLLAMA_URL para activar IA generativa; rules funciona sin credenciales.'
