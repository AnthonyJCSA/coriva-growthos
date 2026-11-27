"""V3 functional tests using a real local SQLite database and no external side effects."""
import os, json, hmac, hashlib
os.environ['APP_API_KEY']='TEST_TEST_GROWTHOS_123456789012345'
os.environ['DATABASE_URL']='sqlite:////tmp/coriva_growthos_test_2026_v1.db'
os.environ['AI_PROVIDER']='rules'
os.environ['PUBLIC_FORM_ENABLED']='false'
os.environ['EMAIL_OUTBOUND_ENABLED']='false'
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.v3_models import V3Product,V3Magnet,V3Landing,V3EmailQueue,V3LicenseSale
from app.v3_core import make_matrix,audit_copy,manual_cost,validate_funnel,verify_hmac

KEY={'X-API-Key':os.environ['APP_API_KEY']}
@pytest.fixture(autouse=True)
def reset():
 Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
 s=settings();s.public_form_enabled=False;s.email_outbound_enabled=False;s.video_factory_url='';s.video_factory_api_key='';s.social_event_secret='';yield

def intro(c):
 ws=c.get('/api/v3/workspaces',headers=KEY).json()[0]
 products=c.get('/api/v3/products',headers=KEY).json()
 prod=next(p for p in products if p['name']=='CORIVA TradeOS')
 return ws,prod

def test_auth_and_seed():
 with TestClient(app) as c:
  assert c.get('/api/v3/products').status_code==401
  ws,p=intro(c)
  assert ws['name']=='CORIVA PERÚ S.A.C.'
  assert c.get('/api/health').json()['version']=='3.4.0'
  assert c.get('/api/v3/products/'+p['id']+'/offer',headers=KEY).json()['next_license_price']['price_pen_igv_included']==4547
  assert len(c.get('/api/v3/agents',headers=KEY).json())==17

def test_paid_license_not_founder_and_verified_invoice_required():
 with TestClient(app) as c:
  _,p=intro(c);url='/api/v3/sales'
  assert c.post(url,headers=KEY,json={'product_id':p['id'],'paid':True,'amount_pen':4547}).status_code==422
  c.post(url,headers=KEY,json={'product_id':p['id'],'paid':False,'founder_free':True,'amount_pen':0})
  for n in range(5):
   r=c.post(url,headers=KEY,json={'product_id':p['id'],'paid':True,'amount_pen':4547,'invoice_ref':'PAGO-'+str(n)})
   assert r.status_code==200,r.text
  r=c.get('/api/v3/products/'+p['id']+'/offer',headers=KEY).json()
  assert r['operator_attested_paid_sales']==5 and r['next_license_price']['price_pen_igv_included']==5783

def test_matrix_1000_dedup_and_explanations():
 assert len(make_matrix(limit=1000))==1000
 with TestClient(app) as c:
  w,p=intro(c);payload={'workspace_id':w['id'],'product_id':p['id'],'limit':1000}
  r=c.post('/api/v3/content/matrix',headers=KEY,json=payload)
  assert r.status_code==200,r.text
  j=r.json();assert j['total_potential']==1000 and j['stored_new']==1000
  assert c.post('/api/v3/content/matrix',headers=KEY,json=payload).json()['stored_new']==0
  assert j['ideas'][0]['score']<=100 and j['ideas'][0]['explanation']['heuristic']

def test_audit_checks_fabricated_guarantee_and_rewrite():
 with TestClient(app) as c:
  r=c.post('/api/v3/content/audit',headers=KEY,json={'text':'CORIVA garantiza 100% ventas aseguradas!!!','brand':'CORIVA'})
  assert r.status_code==200
  data=r.json();assert not data['approved'] and data['rubric']['exactitud']<50
  assert 'ELIMINAR' in data['revised']

def test_micromagnet_real_calculation_not_fiction():
 with TestClient(app) as c:
  w,p=intro(c)
  r=c.post('/api/v3/micromagnets',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'title':'Calculadora laboral'});assert r.status_code==200
  mag=r.json();url='/api/v3/public/micromagnets/'+mag['slug']
  assert c.get(url).status_code==404
  s=settings();s.public_form_enabled=True
  assert c.post('/api/v3/micromagnets/'+mag['id']+'/publish',headers=KEY).status_code==200
  assert 'Calculadora laboral' in c.get(url).text
  calc=c.post(url+'/calculate',json={'operations':120,'minutes':12,'hourly_cost_pen':20})
  assert calc.status_code==200 and calc.json()['manual_labor_cost_pen']==480
  assert c.post(url+'/calculate',json={'operations':-1,'minutes':12,'hourly_cost_pen':20}).status_code==422

def test_pilot_bundle_draft_and_no_duplicates_or_mail():
 with TestClient(app) as c:
  r=c.post('/api/v3/pilot/tradeos',headers=KEY)
  assert r.status_code==200,r.text
  data=r.json();assert data['created'] and data['ideas']==30 and data['editorial_days']==30 and data['email_steps']==5 and data['external_actions']==0
  assert not c.post('/api/v3/pilot/tradeos',headers=KEY).json()['created']
  assert len(c.get('/api/v3/editorial',headers=KEY).json())==30
  with SessionLocal() as db:
   assert db.get(V3Landing,data['landing_id']).status=='draft'
   assert db.get(V3Magnet,data['magnet_id']).status=='draft'
   assert db.query(V3EmailQueue).count()==0

def test_public_landing_privacy_lead_real_and_unique():
 with TestClient(app) as c:
  w,p=intro(c)
  r=c.post('/api/v3/landings',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'headline':'Control logístico empresarial','subtitle':'Prueba técnica <script>alert(1)</script>'})
  assert r.status_code==200,r.text
  landing=r.json();path='/api/v3/public/landings/'+landing['slug']
  assert c.get(path).status_code==404
  settings().public_form_enabled=True
  assert c.post('/api/v3/landings/'+landing['id']+'/publish',headers=KEY).status_code==200
  html=c.get(path).text;assert '&lt;script&gt;' in html
  payload={'name':'Ana Proveedor','company':'Operador','email':'ana@ejemplo.pe','need':'Demos para gestionar cargas','privacy_accepted':False}
  assert c.post(path+'/leads',json=payload).status_code==422
  payload['privacy_accepted']=True
  assert c.post(path+'/leads',json=payload).json()['duplicate']==False
  assert c.post(path+'/leads',json=payload).json()['duplicate']==True
  leads=c.get('/api/leads',headers=KEY).json();assert len(leads)==1
  assert not leads[0]['consent_marketing']

def test_email_opt_in_and_suppression_no_auto_send():
 with TestClient(app) as c:
  w,p=intro(c)
  seq=c.post('/api/v3/email/sequences',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'name':'Educación'}).json()
  lid=c.post('/api/leads',headers=KEY,json={'name':'Ana','email':'ana@demo.pe','need':'Logística'}).json()['id']
  assert c.post('/api/v3/email/enroll',headers=KEY,json={'lead_id':lid,'sequence_id':seq['id']}).status_code==409
  c.post('/api/v3/email/sequences/'+seq['id']+'/enable',headers=KEY)
  assert c.post('/api/v3/email/enroll',headers=KEY,json={'lead_id':lid,'sequence_id':seq['id']}).status_code==403
  c.put('/api/leads/'+lid,headers=KEY,json={'consent_marketing':True})
  r=c.post('/api/v3/email/enroll',headers=KEY,json={'lead_id':lid,'sequence_id':seq['id']});assert r.json()['queued']==5
  assert c.post('/api/v3/email/enroll',headers=KEY,json={'lead_id':lid,'sequence_id':seq['id']}).json()['queued']==0
  assert c.post('/api/v3/email/stop/'+lid,headers=KEY).status_code==200
  assert all(x['status']=='suppressed' for x in c.get('/api/v3/email/queue',headers=KEY).json())

def test_funnel_cycle_rejected_and_safe_execution():
 with TestClient(app) as c:
  w,p=intro(c)
  payload={'workspace_id':w['id'],'name':'Seguro','definition':{'nodes':[{'id':'a','type':'trigger'},{'id':'b','type':'lead_score'},{'id':'c','type':'stop'}],'edges':[{'from':'a','to':'b'},{'from':'b','to':'c'}]}}
  assert c.post('/api/v3/funnels',headers=KEY,json={'**':'nonsense'}).status_code==422
  bad=json.loads(json.dumps(payload));bad['definition']['edges'].append({'from':'c','to':'a'})
  assert c.post('/api/v3/funnels',headers=KEY,json=bad).status_code==422
  funnel=c.post('/api/v3/funnels',headers=KEY,json=payload).json()['funnel'];c.post('/api/v3/funnels/'+funnel['id']+'/enable',headers=KEY)
  lead=c.post('/api/leads',headers=KEY,json={'name':'Vendedor','need':'Pedir prueba'}).json()
  e={'lead_id':lead['id'],'event_type':'lead_created','event_key':'eid-test-funnel-121'}
  assert not c.post('/api/v3/funnels/'+funnel['id']+'/trigger',headers=KEY,json=e).json()['duplicate']
  assert c.post('/api/v3/funnels/'+funnel['id']+'/trigger',headers=KEY,json=e).json()['duplicate']

def test_safety_and_video_bridge_stays_disconnected_without_credentials():
 with TestClient(app) as c:
  _,p=intro(c)
  job=c.post('/api/v3/videos',headers=KEY,json={'product_id':p['id'],'brief':{'title':'Demo real'}}).json()
  assert c.post('/api/v3/videos/'+job['id']+'/submit',headers=KEY).status_code==409
  assert c.get('/api/v3/integrations',headers=KEY).json()['integrations']['video_factory']['verified_live'] is False
  c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':True})
  assert c.post('/api/v3/agents/marketing_director/execute',headers=KEY,json={'product_id':p['id'],'objective':'Plan de lanzamiento para logística'}).status_code==409
  c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':False})
  assert c.post('/api/v3/agents/marketing_director/execute',headers=KEY,json={'product_id':p['id'],'objective':'Plan de lanzamiento para logística'}).status_code==200

def test_signed_event_ingestion_without_sending_messages():
 with TestClient(app) as c:
  settings().social_event_secret='testing-secret-1234'
  event={'platform':'instagram','event_id':'source-eid-12345','kind':'comment','text':'TRADEOS'}
  body=json.dumps(event).encode();header={'X-CORIVA-Signature':'sha256='+hmac.new(b'testing-secret-1234',body,hashlib.sha256).hexdigest(),'Content-Type':'application/json'}
  assert c.post('/api/v3/social/ingest',content=body).status_code==401
  r=c.post('/api/v3/social/ingest',headers=header,content=body)
  assert r.status_code==200,r.text
  assert r.json()['action']=='review_no_automated_dm'
  assert c.post('/api/v3/social/ingest',headers=header,content=body).json()['duplicate']


def test_public_unsubscribe_requires_proof_token():
 from app.v3_api import unsubscribe_token
 with TestClient(app) as c:
  lead=c.post('/api/leads',headers=KEY,json={'name':'Ana','email':'ana@demo.pe','need':'Proceso logístico','consent_marketing':True}).json()
  path='/api/v3/public/email/unsubscribe/'+lead['id']+'/'+unsubscribe_token(lead['id'])
  assert c.post(path+'xxx').status_code==404
  assert c.get(path).status_code==200
  assert c.post(path).json()['unsubscribe']
  updated=c.get('/api/leads',headers=KEY).json()[0]
  assert not updated['consent_marketing']

def test_pilot_after_matrix_is_idempotent():
 with TestClient(app) as c:
  w,p=intro(c)
  assert c.post('/api/v3/content/matrix',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'limit':1000}).status_code==200
  assert c.post('/api/v3/pilot/tradeos',headers=KEY).status_code==200
  assert len(c.get('/api/v3/content/ideas',headers=KEY).json())==1000

def test_funnel_wrong_event_type_does_not_run_nodes():
 with TestClient(app) as c:
  w,p=intro(c)
  data={'workspace_id':w['id'],'name':'Solo registro', 'definition':{'nodes':[{'id':'start','type':'trigger','config':{'event_type':'lead_created'}},{'id':'tag','type':'lead_tag','config':{'tag':'QUALIFIED'}}], 'edges':[{'from':'start','to':'tag'}]}}
  f=c.post('/api/v3/funnels',headers=KEY,json=data).json()['funnel'];c.post('/api/v3/funnels/'+f['id']+'/enable',headers=KEY)
  lead=c.post('/api/leads',headers=KEY,json={'name':'Ana','need':'Necesito automatizar procesos'}).json()
  ev=c.post('/api/v3/funnels/'+f['id']+'/trigger',headers=KEY,json={'lead_id':lead['id'],'event_type':'click','event_key':'event-click-001'}).json()
  assert ev['actions']==[]
  lead2=c.get('/api/leads',headers=KEY).json()[0]
  assert 'QUALIFIED' not in lead2['notes']

def test_additive_migration_preserves_existing_lead():
 from app.migrate_v3 import run
 with TestClient(app) as c:
  lead=c.post('/api/leads',headers=KEY,json={'name':'Persistencia','need':'Necesito mejorar cotizaciones'}).json()
  first=run();second=run()
  assert first['ok'] and second['ok'] and second['added']==[]
  assert c.get('/api/leads',headers=KEY).json()[0]['id']==lead['id']


def test_video_factory_contract_mocked_without_external_call(monkeypatch):
 import httpx
 async def fake_post(self,url,**kw):
  assert kw['headers']['X-Idempotency-Key']
  assert kw['json']['schema_version']=='1.0'
  return httpx.Response(200,json={'job_id':'video-demo-101','status':'queued'},request=httpx.Request('POST',url))
 monkeypatch.setattr(httpx.AsyncClient,'post',fake_post)
 with TestClient(app) as c:
  _,product=intro(c)
  settings().video_factory_url='http://host.docker.internal:8080'
  settings().video_factory_api_key='MOCK_KEY_LOCAL_ONLY'
  v=c.post('/api/v3/videos',headers=KEY,json={'product_id':product['id'],'kind':'reel','brief':{'title':'Guion autorizado'}}).json()
  r=c.post('/api/v3/videos/'+v['id']+'/submit',headers=KEY)
  assert r.status_code==200,r.text
  assert r.json()['status']=='submitted' and r.json()['remote_id']=='video-demo-101'


def test_landing_auto_dispatches_only_enabled_funnel_without_email_consent():
 with TestClient(app) as c:
  w,p=intro(c)
  f=c.post('/api/v3/funnels',headers=KEY,json={'workspace_id':w['id'],'name':'Captación consentida','definition':{'nodes':[{'id':'start','type':'trigger','config':{'event_type':'lead_created'}},{'id':'score','type':'lead_score'},{'id':'notify','type':'notify_operator'}],'edges':[{'from':'start','to':'score'},{'from':'score','to':'notify'}]}}).json()['funnel']
  c.post('/api/v3/funnels/'+f['id']+'/enable',headers=KEY)
  l=c.post('/api/v3/landings',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'headline':'Demo real para operadores logísticos'}).json()
  settings().public_form_enabled=True
  c.post('/api/v3/landings/'+l['id']+'/publish',headers=KEY)
  r=c.post('/api/v3/public/landings/'+l['slug']+'/leads',json={'name':'Cliente','email':'cliente@coriva.test','need':'Necesito automatizar cotizaciones','privacy_accepted':True,'consent_marketing':False})
  assert r.status_code==200,r.text
  from app.v3_models import V3FunnelEvent
  with SessionLocal() as db:
   events=db.query(V3FunnelEvent).all()
   assert len(events)==1 and events[0].status=='completed'
   assert db.query(V3EmailQueue).count()==0

def test_micromagnet_pdf_export_is_real_pdf():
 with TestClient(app) as c:
  w,p=intro(c)
  mag=c.post('/api/v3/micromagnets',headers=KEY,json={'workspace_id':w['id'],'product_id':p['id'],'title':'Checklist revisión logística','kind':'checklist','config':{'items':['Validar facturación','Conciliar documentos']}}).json()
  r=c.get('/api/v3/micromagnets/'+mag['id']+'/export.pdf',headers=KEY)
  assert r.status_code==200 and r.content.startswith(b'%PDF-') and len(r.content)>700
