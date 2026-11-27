"""Live database / mocked provider tests. Never contact WhatsApp or send real messages."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.whatsapp_web_models import WebChat, WebMessage
from app.models import Lead,Touch
from app.v3_models import V3Product
from app.model_hub import runtime_model

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def sandbox(monkeypatch):
 Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
 s=settings();s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key'];s.ai_provider='rules'
 yield
 s.wa_web_enabled=False;s.wa_web_bridge_secret=''

def inbound_payload(eid='incoming-0001',body='Hola quiero saber sobre TradeOS'):
 return {'event_id':eid,'chat_id':'51999900001@c.us','phone':'51999900001','name':'Cliente Prueba','body':body,'kind':'text'}

def test_inbound_creates_crm_and_deduplicates_without_autosend():
 with TestClient(app) as c:
  assert c.get('/api/wa-web/chats').status_code==401
  assert c.post('/api/wa-web/inbound',json=inbound_payload()).status_code==401
  r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload());assert r.status_code==200 and not r.json()['send']
  assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload()).json()['reason']=='duplicate'
  with SessionLocal() as db:
   assert db.query(WebChat).count()==1
   assert db.query(Lead).count()==1
   assert db.query(Touch).count()==1
   assert db.query(WebMessage).count()==1

def test_opt_out_and_group_rejection():
 with TestClient(app) as c:
  bad=inbound_payload('group-01');bad['is_group']=True
  assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=bad).json()['reason']=='not_private_inbound'
  assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('stop-01','BAJA')).json()['reason']=='opted_out'
  chats=c.get('/api/wa-web/chats',headers=KEY).json()
  assert chats[0]['opted_out'] is True
  cfg=c.get('/api/wa-web/settings',headers=KEY).json();cfg['auto_reply']=True;cfg['model_provider']='ollama'
  assert c.put('/api/wa-web/settings',headers=KEY,json={k:v for k,v in cfg.items() if k not in ('bridge_enabled','risk')}).status_code==200
  r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('after-stop-01','Tengo una consulta')).json();assert not r['send']

def test_auto_reply_with_real_flow_and_mocked_llm(monkeypatch):
 async def fake_llm(msgs,provider,model,json_mode=False,timeout=120):
  assert 'CORIVA TradeOS' in msgs[0]['content']
  assert 'no inventes' in msgs[0]['content'].lower()
  return 'Soy el asistente virtual de CORIVA. ¿Qué proceso logístico deseas mejorar?'
 monkeypatch.setattr('app.model_hub.chat',fake_llm)
 with TestClient(app) as c:
  prod=next(p for p in c.get('/api/v3/products',headers=KEY).json() if p['name']=='CORIVA TradeOS')
  payload={'auto_reply':True,'model_provider':'ollama','model_name':'qwen2.5:3b','product_id':prod['id'],'start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':3}
  assert c.put('/api/wa-web/settings',headers=KEY,json=payload).status_code==200
  result=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload()).json()
  assert result['send'] is True and result['message_id']
  assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload()).json()['reason']=='duplicate'
  assert c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':result['message_id'],'state':'auto_sent','external_id':'bridge-out-01'}).status_code==200
  with SessionLocal() as db:
   assert db.query(WebMessage).filter(WebMessage.state=='auto_sent').count()==1
   assert db.query(Lead).count()==1

def test_manual_outbound_requires_prior_inbound_and_bridge(monkeypatch):
 with TestClient(app) as c:
  c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload())
  chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
  async def fail_send(*a,**kw):return {'ok':True,'external_id':'manual123'}
  monkeypatch.setattr('app.whatsapp_web_api.bridge_request',fail_send)
  r=c.post('/api/wa-web/chats/'+chat['id']+'/reply',headers=KEY,json={'body':'Hola, ¿en qué podemos ayudarte?'});assert r.status_code==200,r.text
  assert r.json()['state']=='manual_sent'
  assert c.put('/api/wa-web/chats/'+chat['id'],headers=KEY,json={'mode':'human'}).status_code==200

def test_model_selection_requires_credentials():
 with TestClient(app) as c:
  assert c.get('/api/models/providers').status_code==401
  r=c.get('/api/models/providers',headers=KEY);assert r.status_code==200
  assert c.put('/api/models/selection',headers=KEY,json={'provider':'openai','model':'gpt-4.1-mini'}).status_code in (200,422)
  assert c.put('/api/models/selection',headers=KEY,json={'provider':'rules','model':'local'}).status_code==200
  assert runtime_model()==('rules','local')


def test_emergency_stop_blocks_auto(monkeypatch):
 async def fake_llm(*args,**kwargs): return 'Asistente virtual de CORIVA: ¿en qué te ayudo?'
 monkeypatch.setattr('app.model_hub.chat',fake_llm)
 with TestClient(app) as c:
  c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
  c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':True})
  assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload()).json()['reason']=='pausa_global'
  c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':False})
  r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('second-01')).json()
  assert r['send'] is True

def test_rules_cannot_be_used_for_auto_reply():
 with TestClient(app) as c:
  r=c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'inherited','start_hour':9,'end_hour':19})
  assert r.status_code==422


def test_independent_products_campaign_does_not_touch_tradeos():
 with TestClient(app) as c:
  ws=c.post('/api/v3/workspaces',headers=KEY,json={'name':'Marca QA','brand':'QA Proyectos'}).json()
  prod=c.post('/api/v3/products',headers=KEY,json={'workspace_id':ws['id'],'name':'Software inventario QA','description':'Software piloto de QA','audience':'Comercios con inventario'}).json()
  first=c.post('/api/v3/pilot/product/'+prod['id'],headers=KEY)
  assert first.status_code==200,first.text
  info=first.json();assert info['created'] and info['product_id']==prod['id'] and info['ideas']==30
  assert not c.post('/api/v3/pilot/product/'+prod['id'],headers=KEY).json()['created']
  assert c.get('/api/v3/pilot/tradeos',headers=KEY).status_code==405
  ideas=c.get('/api/v3/content/ideas?product_id='+prod['id'],headers=KEY).json();assert len(ideas)==30
  with SessionLocal() as db:
   from app.v3_models import V3Landing
   assert db.get(V3Landing,info['landing_id']).product_id==prod['id']

# GrowthOS 3.2 sales agent: factual memory and auditable actions.
def test_sales_agent_extracts_email_and_demo_without_inventing_booking():
 from app.wa_sales_models import WaSalesMemory,WaSalesOpportunity
 from app.models import Meeting,Job
 with TestClient(app) as c:
  settings_body={'auto_reply':False,'model_provider':'ollama','product_id':'','start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':4}
  c.put('/api/wa-web/settings',headers=KEY,json=settings_body)
  a=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('sale001','Tengo una agencia de carga, usamos Excel y quiero agendar una demostración de TradeOS.'))
  assert a.status_code==200 and a.json()['send'] is False
  b=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('sale002','Mi correo es Compras.Test+1@Example.COM'))
  assert b.status_code==200 and not b.json()['send']
  with SessionLocal() as db:
   lead=db.query(Lead).one()
   assert lead.email=='compras.test+1@example.com'
   assert lead.status=='calificado' and 'Excel' in lead.need
   assert lead.privacy_accepted is False and lead.consent_marketing is False
   assert db.query(WaSalesOpportunity).count()==1
   assert db.query(Job).count()==1
   assert db.query(Meeting).count()==0
   mem=db.query(WaSalesMemory).one()
   assert 'compras.test+1@example.com' in mem.facts_json
  chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
  sales=c.get(f"/api/wa-web/chats/{chat['id']}/sales",headers=KEY).json()
  assert sales['facts']['demo_requested'] and sales['facts']['uses_excel']
  assert sales['opportunities'][0]['status']=='requested'
  # A duplicate event must not create another opportunity or task.
  c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('sale002','Mi correo es Compras.Test+1@Example.COM'))
  with SessionLocal() as db:
   assert db.query(WaSalesOpportunity).count()==1 and db.query(Job).count()==1


def test_sales_guard_prevents_confusing_customer_email_with_company_email(monkeypatch):
    # Since 3.2.4 demo capture is deterministic: an unsafe LLM candidate is
    # never called, so the right assertion is that it cannot reach the client.
    async def wrong_answer(*args,**kwargs):
        raise AssertionError('No se debe llamar al LLM durante la captura guiada')
    monkeypatch.setattr('app.model_hub.chat',wrong_answer)
    with TestClient(app) as c:
        c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('mailwrong1','Quiero una demostración, mi correo es compras.test@example.com'))
        assert r.status_code==200 and r.json()['send'] is True
        assert 'compras.test@example.com' not in r.json()['reply']
        assert 'empresa' in r.json()['reply'].lower()
        with SessionLocal() as db:
            assert db.query(Lead).one().email=='compras.test@example.com'


def test_sales_guard_does_not_promise_unverified_features(monkeypatch):
    from app.wa_sales_engine import review_reply
    async def unverified(*args,**kwargs):
        raise AssertionError('Durante el embudo no se debe llamar al LLM')
    monkeypatch.setattr('app.model_hub.chat',unverified)
    with TestClient(app) as c:
        products=c.get('/api/v3/products',headers=KEY).json()
        prod=next(p for p in products if p['name']=='CORIVA TradeOS')
        c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','product_id':prod['id'],'start_hour':0,'end_hour':24,'min_reply_seconds':0})
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('featurebad1','¿Podemos tener una demostración de TradeOS?'))
        assert r.json()['send'] is True
        assert 'albaranes' not in r.json()['reply']
        assert 'confirmada' not in r.json()['reply'].lower()
        ctx={'prospect':{'demo_requested':True,'email_received':False,'email_conflict':False,'company_conflict':False},
             'approved_excerpts':[],'product':'CORIVA TradeOS'}
        warnings=review_reply('TradeOS automatiza albaranes e inventarios y tendrás la cita confirmada.',ctx)
        assert any('funcionalidad_no_acreditada' in x for x in warnings)
        assert 'cita_no_confirmada' in warnings


def test_review_requires_manual_revision_then_sends_once(monkeypatch):
 async def wrong_answer(*args,**kwargs):return 'Envía un correo a cliente@example.com para la demo.'
 async def fake_bridge(method,path,**kwargs):return {'ok':True,'external_id':'test-manual-032'}
 monkeypatch.setattr('app.model_hub.chat',wrong_answer)
 monkeypatch.setattr('app.whatsapp_web_api.bridge_request',fake_bridge)
 with TestClient(app) as c:
  c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
  c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('reviewcase01','Mi correo es cliente@example.com'))
  c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('reviewcase02','Corrige mi correo a otro@example.com'))
  chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
  sale=c.get(f"/api/wa-web/chats/{chat['id']}/sales",headers=KEY).json()
  rid=sale['reviews'][0]['id']
  assert c.post('/api/wa-web/reviews/'+rid+'/decide',headers=KEY,json={'action':'send','revised_text':''}).status_code==422
  approved=c.post('/api/wa-web/reviews/'+rid+'/decide',headers=KEY,json={'action':'send','revised_text':'Gracias, registramos tus datos. ¿Cuál es el nombre de tu empresa?'})
  assert approved.status_code==200 and approved.json()['status']=='sent'
  assert c.post('/api/wa-web/reviews/'+rid+'/decide',headers=KEY,json={'action':'send','revised_text':'Hola'}).status_code==409
  with SessionLocal() as db:
   assert db.query(WebMessage).filter(WebMessage.state=='manual_sent').count()==1


def test_sales_conflicting_email_requires_human_review(monkeypatch):
 async def normal_answer(*args,**kwargs):return 'Gracias, registramos tu correo. ¿Cómo se llama tu empresa?'
 monkeypatch.setattr('app.model_hub.chat',normal_answer)
 with TestClient(app) as c:
  c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
  c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('email001','Mi correo es cliente@example.com'))
  r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('email002','Corrige a otro@example.com'))
  assert r.json()['reason']=='review_required'
  with SessionLocal() as db:
   assert db.query(Lead).one().email=='cliente@example.com'
   assert db.query(WebMessage).filter(WebMessage.state=='review_required').count()==1


def test_llm_receives_crm_outcomes_not_raw_email(monkeypatch):
 recorded=[]
 async def fake_llm(msgs,provider,model,json_mode=False,timeout=120):
  recorded.append(msgs)
  return 'Gracias, registramos tu correo para coordinar una demostración. ¿Cuál es el nombre de tu empresa?'
 monkeypatch.setattr('app.model_hub.chat',fake_llm)
 with TestClient(app) as c:
  c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
  r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=inbound_payload('sensitive01','Mi email es cliente@ejemplo.com. ¿Atienden también los sábados?'))
  assert r.json()['send'] is True, r.json()
  assert len(recorded)==1,recorded
  assert 'cliente@ejemplo.com' not in str(recorded)
  assert 'email_received' in recorded[0][0]['content']
  assert 'meeting_confirmed' in recorded[0][0]['content']
  with SessionLocal() as db:
   assert db.query(Lead).one().email=='cliente@ejemplo.com'


def test_approved_retrieval_isolated_per_product_and_sources(monkeypatch):
 from app.autopilot_models import Knowledge
 from app.wa_sales_engine import safe_context
 with TestClient(app) as c:
  prod=next(p for p in c.get('/api/v3/products',headers=KEY).json() if p['name']=='CORIVA TradeOS')
  with SessionLocal() as db:
   from app.v3_models import V3Product
   actual=db.get(V3Product,prod['id'])
   db.add(Knowledge(title='CORIVA TradeOS manual',body='CORIVA TradeOS: albaranes disponibles y aprobados.',status='approved'))
   db.add(Knowledge(title='CORIVA TradeOS borrador',body='CORIVA TradeOS: facturación automática universal.',status='provisional'))
   db.add(Knowledge(title='Otra solución',body='FARMAZI: caja registradora y descuentos.',status='approved'))
   db.commit()
   passages=safe_context(db,None,actual,'¿Qué hace TradeOS con albaranes?')
   assert len(passages)==1
   assert 'albaranes' in passages[0]['excerpt']
   assert 'facturación automática' not in str(passages)
   assert 'FARMAZI' not in str(passages)
