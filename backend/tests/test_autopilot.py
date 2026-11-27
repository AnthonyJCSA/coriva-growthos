"""End-to-end tests for stages 1-4: real DB/API, mock external providers only."""
import os, io, json, asyncio, hmac, hashlib
from datetime import datetime, timedelta, timezone
os.environ['APP_API_KEY']='TEST_TEST_GROWTHOS_123456789012345'
os.environ['DATABASE_URL']='sqlite:////tmp/coriva_growthos_test_2026_v1.db'
os.environ['AI_PROVIDER']='rules'
os.environ['PUBLIC_FORM_ENABLED']='false'
os.environ['MEDIA_DIR']='/tmp/coriva_growthos_test_media'
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.db import Base, engine,SessionLocal
from app.main import app
from app.config import settings
from app.autopilot_models import AgentRun,AgentStep,Approval,Knowledge,LandingDraft,SocialPost,Conversion,MetaBundle
from app.autopilot_engine import execute_run,validate_public_url,scheduled_tick,process_social
from app.models import Business,Lead,Campaign,Creative
KEY={'X-API-Key':os.environ['APP_API_KEY']}

@pytest.fixture(autouse=True)
def reset():
 Base.metadata.drop_all(bind=engine)
 Base.metadata.create_all(bind=engine)
 yield

def create_run(c,objective='Prepara una campaña B2B para CORIVA TradeOS y desarrolla las cuatro fases'):
 r=c.post('/api/copilot/runs',headers=KEY,json={'objective':objective})
 assert r.status_code==200, r.text
 return r.json()['id']

def process(c,rid):
 r=c.post('/api/copilot/runs/'+rid+'/process',headers=KEY)
 assert r.status_code==200,r.text
 return r.json()

def test_4_stage_pipeline_builds_assets_and_approvals_without_spending():
 with TestClient(app) as c:
  rid=create_run(c)
  state=process(c,rid)
  assert state['run']['status']=='awaiting_review',state
  assert len(state['steps'])==10
  assert {x['phase'] for x in state['steps']}=={1,2,3,4}
  assert all(x['status'] in {'completed','not_configured'} for x in state['steps'])
  assert state['steps'][1]['status']=='not_configured'
  assert state['steps'][4]['result']['count']==3
  assert state['steps'][7]['result']['performance']['crm_leads']==0
  assert len(state['approvals'])==5
  assert not state['sources']
  assert len(c.get('/api/creatives',headers=KEY).json())==3
  assert len(c.get('/api/campaigns',headers=KEY).json())==1
  assert c.get('/api/copilot/landings',headers=KEY).json()[0]['status']=='draft'
  assert c.get('/api/copilot/public/landing/coriva-'+rid[:12]).status_code==404


def test_approvals_are_one_time_and_reviewed_not_published():
 with TestClient(app) as c:
  rid=create_run(c);state=process(c,rid)
  ap=next(x for x in state['approvals'] if x['kind']=='campaign_draft')
  assert c.post('/api/copilot/approvals/'+ap['id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
  assert c.post('/api/copilot/approvals/'+ap['id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==409
  campaign=c.get('/api/campaigns',headers=KEY).json()[0]
  assert campaign['status']=='aprobada' and not campaign['external_id']
  landing=next(x for x in state['approvals'] if x['kind']=='landing')
  assert c.post('/api/copilot/approvals/'+landing['id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==422
  s=settings();old=s.public_form_enabled;s.public_form_enabled=True
  try:assert c.post('/api/copilot/approvals/'+landing['id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
  finally:s.public_form_enabled=old


def test_onboarding_document_and_explicit_memory_approval():
 with TestClient(app) as c:
  upload=c.post('/api/copilot/onboard/file',headers=KEY,files={'file':('tradeos.txt',b'CORIVA TradeOS es una herramienta para agencias logisticas. ' * 4,'text/plain')})
  assert upload.status_code==200,upload.text
  kid=upload.json()['knowledge_id']
  k=c.get('/api/copilot/knowledge',headers=KEY).json()[0]
  assert k['status']=='provisional'
  ap=upload.json()['approval_id']
  assert c.post('/api/copilot/approvals/'+ap+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
  assert c.get('/api/copilot/knowledge',headers=KEY).json()[0]['status']=='approved'
  assert c.post('/api/copilot/onboard/file',headers=KEY,files={'file':('bad.exe',b'X','application/octet-stream')}).status_code==415
  assert c.post('/api/copilot/onboard/file',headers=KEY,files={'file':('empty.txt',b'hi','text/plain')}).status_code==422


def test_site_blocks_local_hosts_and_bad_ports():
 for url in ['http://example.com','https://127.0.0.1','https://localhost','https://10.2.3.4','https://example.com:8080']:
  with pytest.raises(Exception):validate_public_url(url)
 with TestClient(app) as c:
  assert c.post('/api/copilot/onboard/site',headers=KEY,json={'url':'https://127.0.0.1'}).status_code==422


def test_landing_public_leads_privacy_idempotency_and_attribution():
 with TestClient(app) as c:
  rid=create_run(c);state=process(c,rid)
  a=next(x for x in state['approvals'] if x['kind']=='landing')
  s=settings();old=s.public_form_enabled;s.public_form_enabled=True
  try:
   assert c.post('/api/copilot/approvals/'+a['id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
   slug='coriva-'+rid[:12]
   assert c.get('/api/copilot/public/landing/'+slug).status_code==200
   payload={'name':'Prospecto Real','company':'Empresa Real','need':'Necesito automatizar mis procesos comerciales','phone':'51999777666','privacy_accepted':False,'campaign':'ad_prospect_1'}
   assert c.post('/api/copilot/public/landing/'+slug+'/leads',json=payload).status_code==422
   payload['privacy_accepted']=True
   response=c.post('/api/copilot/public/landing/'+slug+'/leads',json=payload)
   assert response.status_code==200,response.text
   response2=c.post('/api/copilot/public/landing/'+slug+'/leads',json=payload)
   assert response2.status_code==200 and response2.json()['duplicate']
   assert len(c.get('/api/leads',headers=KEY).json())==1
   conv=c.get('/api/copilot/conversions',headers=KEY).json()
   assert len(conv)==1 and conv[0]['campaign_id']=='ad_prospect_1'
  finally:s.public_form_enabled=old


def test_revenue_attribution_is_not_fabricated_and_currencies_separated():
 with TestClient(app) as c:
  lead=c.post('/api/leads',headers=KEY,json={'name':'Comprador','company':'Empresa Real','need':'Integraciones ERP'}).json()
  r=c.post('/api/copilot/conversions',headers=KEY,json={'lead_id':lead['id'],'event_type':'won','value':2500,'currency':'PEN','campaign_id':'meta_123'})
  assert r.status_code==200,r.text
  c.post('/api/metrics',headers=KEY,json={'platform':'meta','currency':'PEN','external_campaign':'one','day':'2026-11-20','spend':40,'clicks':21,'leads':2})
  c.post('/api/metrics',headers=KEY,json={'platform':'google','currency':'USD','external_campaign':'two','day':'2026-11-20','spend':10,'clicks':6,'leads':1})
  perf=c.get('/api/copilot/performance',headers=KEY).json()
  assert perf['media_spend_by_currency']=={'PEN':40,'USD':10}
  assert perf['won_value_pen']==2500
  assert 'no se atribuyen' in perf['note']
  rid=create_run(c);state=process(c,rid)
  assert state['steps'][8]['result']['no_automatic_budget_increase']


def test_scheduling_approval_and_export_are_real_but_not_fake_publication():
 with TestClient(app) as c:
  cr=c.post('/api/creatives',headers=KEY,json={'title':'Post TradeOS','headline':'CORIVA','body':'Nuestra tecnología','cta':'Conversemos'}).json()
  time_value=(datetime.now(timezone.utc)+timedelta(minutes=3)).isoformat()
  assert c.post('/api/copilot/social',headers=KEY,json={'creative_id':cr['id'],'scheduled_at':time_value}).status_code==409
  c.post('/api/creatives/'+cr['id']+'/approve',headers=KEY)
  result=c.post('/api/copilot/social',headers=KEY,json={'creative_id':cr['id'],'scheduled_at':time_value})
  assert result.status_code==200,result.text
  pid=result.json()['post']['id'];approval=result.json()['approval_id']
  assert c.post('/api/copilot/approvals/'+approval+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
  with SessionLocal() as db:
   sp=db.get(SocialPost,pid);sp.scheduled_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(minutes=1);db.commit()
  assert asyncio.run(process_social())==1
  assert c.get('/api/copilot/social',headers=KEY).json()[0]['status']=='ready_for_manual_publication'
  assert asyncio.run(process_social())==0


def test_rules_create_one_run_per_period_not_notifications_without_optin():
 with TestClient(app) as c:
  rr=c.get('/api/copilot/rules',headers=KEY).json()
  assert len(rr)==3 and all(not x['enabled'] for x in rr)
  assert c.post('/api/copilot/tick',headers=KEY).json()['runs_queued']==[]
  assert c.put('/api/copilot/rules/revisar_marketing',headers=KEY,json={'enabled':True}).status_code==200
  assert len(c.post('/api/copilot/tick',headers=KEY).json()['runs_queued'])==1
  assert c.post('/api/copilot/tick',headers=KEY).json()['runs_queued']==[]


def test_meta_bundle_rejects_missing_approval_and_high_budget():
 with TestClient(app) as c:
  campaign=c.post('/api/campaigns',headers=KEY,json={'name':'Campaña Tech','platform':'meta'}).json()
  creative=c.post('/api/creatives',headers=KEY,json={'title':'Creative CORIVA','headline':'CORIVA','body':'Demo real'}).json()
  data={'campaign_id':campaign['id'],'creative_id':creative['id'],'landing_url':'https://coriva.pe/demo','daily_budget':15}
  assert c.post('/api/copilot/meta-bundles',headers=KEY,json=data).status_code==409
  c.post('/api/campaigns/'+campaign['id']+'/approve',headers=KEY)
  c.post('/api/creatives/'+creative['id']+'/approve',headers=KEY)
  data['daily_budget']=50000
  assert c.post('/api/copilot/meta-bundles',headers=KEY,json=data).status_code==422
  data['daily_budget']=15
  r=c.post('/api/copilot/meta-bundles',headers=KEY,json=data)
  assert r.status_code==200,r.text
  bid=r.json()['bundle']['id']
  assert c.post('/api/copilot/meta-bundles/'+bid+'/execute',headers=KEY).status_code==409
  assert c.post('/api/copilot/approvals/'+r.json()['approval_id']+'/decide',headers=KEY,json={'decision':'approve'}).status_code==200
  assert c.post('/api/copilot/meta-bundles/'+bid+'/execute',headers=KEY).status_code==502
  assert c.get('/api/copilot/meta-bundles',headers=KEY).json()[0]['status']=='approved' # no credentials: no external call


def test_insight_feedback_forms_memory_and_crm_cycle():
 with TestClient(app) as c:
  rid=create_run(c);state=process(c,rid)
  ins=c.get('/api/copilot/insights',headers=KEY).json()
  assert ins and ins[0]['title']=='Sin métricas publicitarias'
  r=c.post('/api/copilot/insights/'+ins[0]['id']+'/feedback',headers=KEY,json={'status':'accepted','note':'Primero conectar la cuenta de Meta y revisar el costo real por reunión.'})
  assert r.status_code==200
  ks=c.get('/api/copilot/knowledge',headers=KEY).json()
  assert any(x['status']=='approved' and x['source'].startswith('feedback:') for x in ks)
  assert c.post('/api/copilot/insights/'+ins[0]['id']+'/feedback',headers=KEY,json={'status':'other'}).status_code==422


def test_run_recovery_does_not_duplicate_assets():
 with TestClient(app) as c:
  rid=create_run(c);state=process(c,rid)
  assert len(c.get('/api/creatives',headers=KEY).json())==3
  second=process(c,rid)
  assert len(c.get('/api/creatives',headers=KEY).json())==3
  assert second['run']['attempts']==1

def test_real_web_search_adapter_mock_records_sources(monkeypatch):
 import app.autopilot_engine as engine_mod
 async def mock_search(query,count=5):return [{'title':'Catálogo público','url':'https://proveedor.example/software','excerpt':'Solución de software para negocios'}]
 monkeypatch.setattr(engine_mod,'brave_search',mock_search)
 s=settings();old=s.brave_search_api_key;s.brave_search_api_key='TEST_SEARCH'
 try:
  with TestClient(app) as c:
   rid=create_run(c);r=process(c,rid)
   assert r['steps'][1]['result']['status']=='searched'
   assert len(r['sources'])==1 and r['sources'][0]['origin']=='brave_search'
   assert r['steps'][2]['result']['source_count']==1
 finally:s.brave_search_api_key=old


def test_meta_paused_full_bundle_mock_confirmed_without_enable(monkeypatch,tmp_path):
 import app.meta_bundle as mb
 class Response:
  status_code=200;text=''
  def __init__(self,data):self.data=data
  def json(self):return self.data
 class FakeClient:
  requests=[]
  def __init__(self,*args,**kwargs):pass
  async def __aenter__(self):return self
  async def __aexit__(self,*args):pass
  async def get(self,url,**kwargs):return Response({'currency':'PEN'})
  async def post(self,url,data=None,files=None):
   self.requests.append((url,data,files is not None))
   if url.endswith('/campaigns'):return Response({'id':'META_CAMPAIGN_001'})
   if url.endswith('/adsets'):return Response({'id':'META_ADSET_001'})
   if url.endswith('/adimages'):return Response({'images':{'fake.png':{'hash':'IMAGE_HASH_001'}}})
   if url.endswith('/adcreatives'):return Response({'id':'META_CREATIVE_001'})
   if url.endswith('/ads'):return Response({'id':'META_AD_001'})
   raise AssertionError('Unexpected endpoint '+url)
 def fake_post(*args,**kwargs):
  (tmp_path/'fake.png').write_bytes(b'\x89PNG\r\n\x1a\n')
  return 'fake.png'
 monkeypatch.setattr(mb.httpx,'AsyncClient',FakeClient)
 monkeypatch.setattr(mb,'render_post',fake_post)
 s=settings()
 old={k:getattr(s,k) for k in ['meta_token','meta_ad_account_id','meta_page_id','media_dir']}
 s.meta_token='MOCK_TOKEN';s.meta_ad_account_id='123456';s.meta_page_id='PAGE_001';s.media_dir=str(tmp_path)
 try:
  with TestClient(app) as c:
   campaign=c.post('/api/campaigns',headers=KEY,json={'name':'Ads TradeOS','platform':'meta'}).json()
   creative=c.post('/api/creatives',headers=KEY,json={'headline':'Software para empresas','body':'Solicita información verificada','title':'Copy A'}).json()
   c.post('/api/campaigns/'+campaign['id']+'/approve',headers=KEY)
   c.post('/api/creatives/'+creative['id']+'/approve',headers=KEY)
   rr=c.post('/api/copilot/meta-bundles',headers=KEY,json={'campaign_id':campaign['id'],'creative_id':creative['id'],'landing_url':'https://example.org/demo','daily_budget':15}).json()
   bid=rr['bundle']['id']
   c.post('/api/copilot/approvals/'+rr['approval_id']+'/decide',headers=KEY,json={'decision':'approve'})
   r=c.post('/api/copilot/meta-bundles/'+bid+'/execute',headers=KEY)
   assert r.status_code==200,r.text
   assert r.json()['ad_id']=='META_AD_001' and not r.json()['spend_enabled']
   assert c.get('/api/copilot/meta-bundles',headers=KEY).json()[0]['status']=='created_paused'
   assert c.post('/api/copilot/meta-bundles/'+bid+'/execute',headers=KEY).status_code==409
   posts=[(url,data) for url,data,_ in FakeClient.requests]
   assert len(posts)==5
   assert all(data.get('status')=='PAUSED' for url,data in posts if url.endswith(('/campaigns','/adsets','/ads')))
   assert not any(data.get('status')=='ACTIVE' for _,data in posts)
 finally:
  for k,v in old.items():setattr(s,k,v)


def test_facebook_page_scheduled_post_only_after_approval(monkeypatch):
 import app.autopilot_engine as engine_mod
 calls=[]
 async def fake_publish(message):calls.append(message);return 'META_PAGE_POST_ID'
 monkeypatch.setattr(engine_mod,'publish_meta_page',fake_publish)
 s=settings();old=(s.meta_page_id,s.meta_page_access_token)
 s.meta_page_id='MOCK_PAGE';s.meta_page_access_token='MOCK_TOKEN'
 try:
  with TestClient(app) as c:
   cr=c.post('/api/creatives',headers=KEY,json={'title':'Post','headline':'Propuesta verificada','body':'Mensaje aprobado'}).json()
   c.post('/api/creatives/'+cr['id']+'/approve',headers=KEY)
   at=(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat()
   post=c.post('/api/copilot/social',headers=KEY,json={'creative_id':cr['id'],'channel':'facebook_page','scheduled_at':at}).json()
   pid=post['post']['id']
   with SessionLocal() as db:
    obj=db.get(SocialPost,pid);obj.scheduled_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(seconds=5);db.commit()
   assert asyncio.run(process_social())==0 and not calls
   c.post('/api/copilot/approvals/'+post['approval_id']+'/decide',headers=KEY,json={'decision':'approve'})
   assert asyncio.run(process_social())==1 and len(calls)==1
   assert c.get('/api/copilot/social',headers=KEY).json()[0]['provider_id']=='META_PAGE_POST_ID'
   assert asyncio.run(process_social())==0 and len(calls)==1
 finally:s.meta_page_id,s.meta_page_access_token=old


def test_batch_creatives_only_and_all_or_nothing():
 with TestClient(app) as c:
  rid=create_run(c);r=process(c,rid)
  ids=[x['id'] for x in r['approvals'] if x['kind']=='creative']
  bad=next(x['id'] for x in r['approvals'] if x['kind']=='landing')
  assert c.post('/api/copilot/approvals/batch-creatives',headers=KEY,json={'ids':ids+[bad]}).status_code==409
  assert c.post('/api/copilot/approvals/batch-creatives',headers=KEY,json={'ids':ids}).json()['approved']==3
  assert all(x['status']=='aprobada' for x in c.get('/api/creatives',headers=KEY).json())
  assert c.post('/api/copilot/approvals/batch-creatives',headers=KEY,json={'ids':ids}).status_code==409

def test_goal_interpreter_chooses_review_monitor_or_launch():
 with TestClient(app) as c:
  r=c.post('/api/copilot/runs',headers=KEY,json={'objective':'Auditar los leads de CORIVA y optimizar el embudo'}).json()
  assert r['mode']=='review'
  state=process(c,r['id'])
  assert len(state['steps'])==4 and state['run']['status']=='completed'
  r=c.post('/api/copilot/runs',headers=KEY,json={'objective':'Monitorear competidores del producto de CORIVA en Perú'}).json()
  assert r['mode']=='monitor'
  state=process(c,r['id'])
  assert len(state['steps'])==5
  r=c.post('/api/copilot/runs',headers=KEY,json={'objective':'Lanzar campaña para una nueva solución B2B'}).json()
  assert r['mode']=='launch'
