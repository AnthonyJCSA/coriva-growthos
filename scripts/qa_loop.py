"""Three regression cycles + syntax/config verification, with machine-readable report."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess, json, sys, importlib.util
root=Path(__file__).resolve().parents[1]
result={'date_utc':datetime.now(timezone.utc).isoformat(),'cycles':[],'checks':[]}
for i in range(3):
 proc=subprocess.run([sys.executable,'-m','pytest','-q','tests'],cwd=root/'backend',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
 result['cycles'].append({'number':i+1,'passed':proc.returncode==0,'log':proc.stdout.strip()[-1200:]})
 print(f'CICLO {i+1}:', 'OK' if proc.returncode==0 else 'ERROR')
 if proc.returncode:break
for file in [root/'frontend/assets/app.js',root/'frontend/assets/copilot.js',root/'frontend/assets/landing-ai.js']:
 try:p=subprocess.run(['node','--check',str(file)],capture_output=True,text=True)
 except FileNotFoundError:p=None
 result['checks'].append({'file':str(file.relative_to(root)),'status':'ok' if p and p.returncode==0 else ('not_run_node_missing' if p is None else 'failed')})
try:
 import yaml
 parsed=yaml.safe_load((root/'docker-compose.yml').read_text())
 result['checks'].append({'file':'docker-compose.yml','status':'ok' if 'worker' in parsed['services'] else 'failed'})
except ImportError:result['checks'].append({'file':'docker-compose.yml','status':'not_run_pyyaml_missing'})
except Exception as e:result['checks'].append({'file':'docker-compose.yml','status':'failed','detail':str(e)})
path=root/'docs/QA_REPORT.json';path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('Reporte:',path)
if not all(x['passed'] for x in result['cycles']) or any(x['status']=='failed' for x in result['checks']):sys.exit(1)
