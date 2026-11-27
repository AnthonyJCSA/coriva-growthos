$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.venv')) { python -m venv .venv }
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
& $python -m pip install -r backend\requirements.txt -r backend\requirements-test.txt
Push-Location backend
try { & $python ..\scripts\qa_loop.py } finally { Pop-Location }
