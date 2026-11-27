param(
 [ValidateSet('rules','ollama','openai')][string]$Provider='ollama',
 [string]$Model='qwen2.5:3b',
 [switch]$Pull
)
$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.env')) { throw 'Ejecuta primero scripts/setup.ps1' }
if ($Provider -eq 'ollama') {
 if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw 'Ollama no instalado en Windows. Instálalo antes de habilitarlo.' }
 if ($Pull) { ollama pull $Model; if ($LASTEXITCODE -ne 0) { throw 'Falló la descarga del modelo.' } }
 $installed=ollama list
 if (($installed | Out-String) -notmatch [regex]::Escape($Model)) { Write-Warning "Modelo $Model no encontrado. Ejecuta: ollama pull $Model" }
}
$envText=[IO.File]::ReadAllText((Join-Path (Get-Location) '.env'))
$envText=[regex]::Replace($envText,'(?m)^AI_PROVIDER=.*$',"AI_PROVIDER=$Provider")
if ($Provider -eq 'ollama') { $envText=[regex]::Replace($envText,'(?m)^OLLAMA_MODEL=.*$',"OLLAMA_MODEL=$Model") }
if ($Provider -eq 'openai') { Write-Warning 'Debes indicar OPENAI_API_KEY en .env y confirmar el modelo y costo antes de usarlo.' }
[IO.File]::WriteAllText((Join-Path (Get-Location) '.env'),$envText,(New-Object System.Text.UTF8Encoding($false)))
Write-Host "Configuración de IA: $Provider" -ForegroundColor Green
Write-Host 'Reinicia servicios: docker compose up -d --build --force-recreate api worker'
