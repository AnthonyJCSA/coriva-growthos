$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
Write-Host '=== CORIVA GrowthOS 2.0 · Diagnóstico ===' -ForegroundColor Cyan
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker Desktop no disponible' }
docker compose ps
Write-Host "`nAPI HEALTH:" -ForegroundColor Cyan
try { Invoke-RestMethod 'http://127.0.0.1:8078/api/health' | ConvertTo-Json } catch { Write-Warning "API no responde: $_" }
Write-Host "`nWEB:" -ForegroundColor Cyan
try { (Invoke-WebRequest 'http://127.0.0.1:3078' -UseBasicParsing).StatusCode } catch { Write-Warning "Nginx no responde: $_" }
Write-Host 'Si falla, revisa: docker compose logs --tail 100 api worker web db'
