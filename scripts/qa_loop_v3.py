"""Repeated QA cycles; never invent statuses. Run from any CWD."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,sys,json,shutil
ROOT=Path(__file__).resolve().parents[1]
RESULT=ROOT/'docs'/'QA_REPORT_V3.json'
report={'checked_at':datetime.now(timezone.utc).isoformat(),'cycles':[],'checks':{},'external_verification':{'docker_compose':'not_run_engine_unavailable','windows_powershell':'not_run_windows_unavailable','video_factory_real':'not_run_repository_missing','meta_google_whatsapp':'not_run_credentials_missing','frontend_browser':'blocked_local_chromium_policy'},'test_environment':'local FastAPI TestClient and SQLite; provider responses mocked'}
for index in range(1,4):
 r=subprocess.run([sys.executable,'-m','pytest','-q'],cwd=ROOT/'backend',capture_output=True,text=True,timeout=180)
 lines=(r.stdout+'\n'+r.stderr).splitlines()
 summary=next((line.strip() for line in lines if ' passed ' in line or ' failed ' in line),'not_reported')
 report['cycles'].append({'cycle':index,'exit_code':r.returncode,'summary':summary,'status':'passed' if r.returncode==0 else 'failed','log_tail':lines[-10:]})
 print('Ciclo',index,summary)
 if r.returncode!=0:break
node=shutil.which('node')
if node:
 for file in ['frontend/assets/app.js','frontend/assets/copilot.js','frontend/assets/v3.js']:
  r=subprocess.run([node,'--check',str(ROOT/file)],capture_output=True,text=True)
  report['checks']['syntax_'+file]={'passed':r.returncode==0,'stderr':r.stderr.strip()[:500]}
else:report['checks']['node_syntax']='not_run_node_unavailable'
r=subprocess.run([sys.executable,'-m','compileall','-q','app'],cwd=ROOT/'backend',capture_output=True,text=True)
report['checks']['python_compile']={'passed':r.returncode==0,'stderr':r.stderr.strip()[:500]}
try:
 import yaml
 with (ROOT/'docker-compose.yml').open(encoding='utf-8') as f:data=yaml.safe_load(f)
 report['checks']['compose_yaml_parse']={'passed':isinstance(data,dict) and 'services' in data}
except Exception as e:report['checks']['compose_yaml_parse']={'passed':False,'detail':type(e).__name__}
report['all_local_checks_passed']=bool(len(report['cycles'])==3 and all(x['status']=='passed' for x in report['cycles']) and all(x.get('passed',False) for x in report['checks'].values()))
RESULT.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
print('Report:',RESULT,'overall:',report['all_local_checks_passed'])
sys.exit(0 if report['all_local_checks_passed'] else 1)
