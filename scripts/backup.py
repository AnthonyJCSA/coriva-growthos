"""Produce binary PostgreSQL backup without logging secrets or exposing DB port."""
from pathlib import Path
from datetime import datetime
import subprocess,sys
root=Path(__file__).resolve().parents[1]
backup_dir=root/'backups';backup_dir.mkdir(exist_ok=True)
filename=backup_dir/f'growthos_{datetime.now():%Y%m%d_%H%M%S}.dump'
cmd=['docker','compose','exec','-T','db','pg_dump','-U','growthos','-d','growthos','--format=custom']
with filename.open('wb') as out:
 result=subprocess.run(cmd,cwd=root,stdout=out,stderr=subprocess.PIPE)
if result.returncode:
 filename.unlink(missing_ok=True)
 print('No se pudo generar copia de seguridad:',result.stderr.decode(errors='replace')[:300],file=sys.stderr)
 sys.exit(result.returncode)
print('Backup generado:',filename)
print('Mantener el archivo fuera del repositorio; contiene datos de clientes.')
