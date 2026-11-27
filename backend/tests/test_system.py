"""End-to-end local API tests: not a test of external providers or Docker image."""
import os, importlib
os.environ['APP_API_KEY']='TEST_TEST_GROWTHOS_123456789012345'
os.environ['DATABASE_URL']='sqlite:////tmp/coriva_growthos_test_2026_v1.db'
os.environ['MEDIA_DIR']='/tmp/coriva_growthos_test_media'
os.environ['AI_PROVIDER']='rules'
os.environ['PUBLIC_FORM_ENABLED']='false'
from fastapi.testclient import TestClient
from sqlalchemy import delete
from app.db import engine,Base,SessionLocal
from app.models import Business, Lead, Audit, Campaign,Creative,Touch,Meeting,Metric,Asset,Job
from app.main import app

KEY={'X-API-Key':os.environ['APP_API_KEY']}

def reset():
 Base.metadata.drop_all(bind=engine)
 Base.metadata.create_all(bind=engine)
 with SessionLocal() as db:
  for model in (Audit,Touch,Meeting,Metric,Campaign,Creative,Asset,Job,Lead,Business):db.execute(delete(model))
  db.commit()

def test_auth_required():
 reset()
 with TestClient(app) as client:
  assert client.get('/api/health').status_code==200
  assert client.get('/api/dashboard').status_code==401
  assert client.get('/api/dashboard',headers=KEY).status_code==200

def test_all_agents_and_profile_without_invented_metrics():
 reset()
 with TestClient(app) as c:
  assert len(c.get('/api/agents',headers=KEY).json())==7
  p=c.put('/api/profile',headers=KEY,json={'name':'CORIVA PERÚ S.A.C.','offer':'Automatización de procesos empresariales','audience':'Gerentes de operaciones','proof':'','positioning':'Trabajo medible','website':'https://example.com','contact_whatsapp':'','offer_price':7000,'target_margin':45})
  assert p.status_code==200
  r=c.post('/api/agents/research/run',headers=KEY,json={'instruction':'Investigar demanda'}).json()
  assert r['unverified'] is True and r['provider']=='rules'
  assert 'hipótesis' in r['summary'].lower() or 'no se ha realizado' in r['summary'].lower()
  assert c.get('/api/dashboard',headers=KEY).json()['lead_count']==0

def test_lead_to_meeting_to_won():
 reset()
 with TestClient(app) as c:
  lead=c.post('/api/leads',headers=KEY,json={'name':'Usuario Real','company':'Empresa S.A.C.','need':'Automatizar procesos de despacho','budget':12000,'source':'manual'}).json()
  assert lead['score']>=60
  assert c.get('/api/dashboard',headers=KEY).json()['lead_count']==1
  res=c.post('/api/meetings',headers=KEY,json={'lead_id':lead['id'],'start_at':'2027-01-14T10:00:00-05:00','duration_minutes':30,'sync_calendar':False})
  assert res.status_code==200 and res.json()['status']=='local'
  win=c.put('/api/leads/'+lead['id'],headers=KEY,json={'status':'ganado','deal_value':12000})
  assert win.status_code==200
  d=c.get('/api/dashboard',headers=KEY).json()
  assert d['customers']==1 and d['won_revenue_soles']==12000 and d['meetings']==1

def test_campaign_review_and_no_external_mutation_without_token():
 reset()
 with TestClient(app) as c:
  p=c.put('/api/profile',headers=KEY,json={'name':'CORIVA','offer':'IA en logística','audience':'Responsables de logística'})
  assert p.status_code==200
  draft=c.post('/api/campaigns/generate',headers=KEY).json()
  assert draft['status']=='borrador'
  assert c.post('/api/campaigns/'+draft['id']+'/meta-paused',headers=KEY).status_code==409
  assert c.post('/api/campaigns/'+draft['id']+'/approve',headers=KEY).json()['status']=='aprobada'
  assert c.post('/api/campaigns/'+draft['id']+'/meta-paused',headers=KEY).status_code==502
  assert c.get('/api/campaigns',headers=KEY).json()[0]['status']=='aprobada'

def test_whatsapp_security_manual_reply_and_window():
 reset()
 with TestClient(app) as c:
  assert c.get('/api/webhooks/whatsapp').status_code==403
  assert c.post('/api/webhooks/whatsapp',content=b'{}',headers={'X-Hub-Signature-256':'sha256=abc'}).status_code==403
  lead=c.post('/api/leads',headers=KEY,json={'name':'Prueba','phone':'51999123456'}).json()
  pending=c.post('/api/leads/'+lead['id']+'/reply-draft',headers=KEY).json()
  assert pending['status']=='pendiente_aprobacion'
  assert c.post('/api/messages/'+pending['id']+'/send',headers=KEY).status_code==409

def test_metrics_upsert_prevents_duplicate_spend():
 reset()
 with TestClient(app) as c:
  p={'platform':'meta','currency':'PEN','external_campaign':'one','campaign_name':'E1','day':'2026-11-19','spend':40,'impressions':1100,'clicks':30,'leads':2}
  assert c.post('/api/metrics',headers=KEY,json=p).status_code==200
  assert c.post('/api/metrics',headers=KEY,json=p).status_code==200
  assert c.get('/api/dashboard',headers=KEY).json()['spend_by_currency']['PEN']==40
  assert len(c.get('/api/metrics',headers=KEY).json())==1

def test_automation_is_idempotent():
 reset()
 with TestClient(app) as c:
  first=c.post('/api/automation/daily-review',headers=KEY).json()
  second=c.post('/api/automation/daily-review',headers=KEY).json()
  assert len(first['created'])>=2 and len(second['created'])==0

def test_public_form_is_closed_by_default():
 reset()
 with TestClient(app) as c:
  r=c.post('/api/public/leads',json={'name':'Nombre','need':'Quiero automatizar mis procesos'})
  assert r.status_code==404

def test_upload_rejects_unsupported_format():
 reset()
 with TestClient(app) as c:
  r=c.post('/api/assets/upload',headers=KEY,files={'file':('payload.exe',b'malware','application/octet-stream')})
  assert r.status_code==415

def test_public_form_needs_privacy_acceptance():
 from app.config import settings
 reset();s=settings();original=s.public_form_enabled;s.public_form_enabled=True
 try:
  with TestClient(app) as c:
   data={'name':'María López','need':'Deseo mejorar los procesos de una empresa','privacy_accepted':False}
   assert c.post('/api/public/leads',json=data).status_code==422
   data['privacy_accepted']=True
   ok=c.post('/api/public/leads',json=data)
   assert ok.status_code==200 and ok.json()['received'] is True
   assert c.get('/api/leads',headers=KEY).json()[0]['privacy_accepted'] is True
 finally:s.public_form_enabled=original

def test_whatsapp_valid_signature_creates_inbound_and_pending_draft():
 import hmac,hashlib,json
 from app.config import settings
 reset();s=settings();old=s.whatsapp_app_secret;s.whatsapp_app_secret='TEST_WEBHOOK_SECRET'
 payload={'entry':[{'changes':[{'value':{'contacts':[{'profile':{'name':'Prospecto Real'}}],'messages':[{'id':'wamid.TEST_UNIQUE_123','from':'51932123456','type':'text','text':{'body':'Necesito mejorar mi CRM'}}]}}]}]}
 data=json.dumps(payload).encode();signature='sha256='+hmac.new(s.whatsapp_app_secret.encode(),data,hashlib.sha256).hexdigest()
 try:
  with TestClient(app) as c:
   res=c.post('/api/webhooks/whatsapp',content=data,headers={'X-Hub-Signature-256':signature})
   assert res.status_code==200 and res.json()['messages_processed']==1
   res2=c.post('/api/webhooks/whatsapp',content=data,headers={'X-Hub-Signature-256':signature})
   assert res2.json()['messages_processed']==0
   msgs=c.get('/api/messages',headers=KEY).json()
   assert len(msgs)==2 and any(x['status']=='pendiente_aprobacion' for x in msgs)
 finally:s.whatsapp_app_secret=old
