"""End-to-end API/CRM test with simulated external providers and delivery. Never use production DB."""
import os,json
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.models import Audit,Lead,Job
from app.wa_sales_models import WaSalesMemory,WaSalesOpportunity
from app.whatsapp_web_models import WebChat,WebMessage
from app.agent41 import ProjectChatRoute
from app.project_models import GrowthProject
KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'T'*36}
PHONE='51999000111@c.us'

@pytest.fixture(autouse=True)
def sandbox():
    assert engine.url.get_backend_name()=='sqlite', 'Never run tests on production PostgreSQL'
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();old=(s.wa_web_enabled,s.wa_web_bridge_secret,s.openai_api_key,s.ai_provider)
    s.wa_web_enabled=True;s.wa_web_bridge_secret='T'*36;s.openai_api_key='test-key-never-send';s.ai_provider='rules'
    yield
    s.wa_web_enabled,s.wa_web_bridge_secret,s.openai_api_key,s.ai_provider=old

def setup(c,provider='openai'):
    trade=next(p for p in c.get('/api/projects',headers=KEY).json() if 'TradeOS' in p['name'])
    r=c.post('/api/projects',headers=KEY,json={'company_name':'CORIVA','name':'Anthony Claude MicroLab','product_name':'MicroLab Pro','description':'IA aplicada','price_pen':'214','includes_igv':True});assert r.status_code==201,r.text
    micro=r.json();pid=micro['id']
    assert c.put(f'/api/projects/{pid}/status',headers=KEY,json={'status':'active'}).status_code==200
    for title,body in [('Recursos Free','Recursos gratuitos de inteligencia artificial. Guía: https://anthonyjclaude.com/recursos/30-activos/'),('MicroLab Pro','MicroLab Pro: Aprende, Crea y Lanza. El pago es único y debe verificarse manualmente.')]:
        r=c.post(f'/api/projects/{pid}/knowledge',headers=KEY,json={'title':title,'body':body});assert r.status_code==201,r.text
        assert c.put(f'/api/projects/{pid}/knowledge/{r.json()["id"]}/approve',headers=KEY).status_code==200
    r=c.put(f'/api/agent41/projects/{pid}/config',headers=KEY,json={'enabled':True,'provider':provider,'model':'gpt-4.1-mini' if provider=='openai' else 'qwen2.5:3b','instructions':'Atención cálida','aliases':'microlab free'});assert r.status_code==200,r.text
    assert c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','product_id':micro['product_id'],'start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':100}).status_code==200
    return trade,micro

def send(c,n,body,phone=PHONE,deliver=True):
    p={'event_id':f'agent41-{n:04}','chat_id':phone,'phone':phone.split('@')[0],'name':'Cliente QA','body':body,'kind':'text'}
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=p);assert r.status_code==200,r.text
    result=r.json()
    if result.get('send') and deliver:
        r=c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':result['message_id'],'state':'auto_sent','external_id':f'out-agent41-{n:04}'});assert r.status_code==200,r.text
    return result

def test_full_existing_tradeos_contact_microlab_openai_then_tradeos(monkeypatch):
    calls=[]
    async def fake(msgs,provider,model,**kw):
        calls.append((msgs,provider,model));assert provider=='openai';assert model=='gpt-4.1-mini'
        assert 'MicroLab Pro' in msgs[0]['content'];assert 'TRADE_SECRET_CONTEXT' not in json.dumps(msgs);assert 'private@example.test' not in json.dumps(msgs)
        return 'Puedes explorar recursos gratuitos de IA aplicada. ¿Qué recurso te interesa?'
    monkeypatch.setattr('app.model_hub.chat',fake)
    with TestClient(app) as c:
        trade,micro=setup(c)
        with SessionLocal() as db:
            lead=Lead(name='Trade QA',email='private@example.test',phone=PHONE.split('@')[0],need='TRADE_SECRET_CONTEXT');db.add(lead);db.flush()
            old=WebChat(chat_id=PHONE,lead_id=lead.id,product_id=trade['product_id'],mode='human',phone=lead.phone);db.add(old);db.flush()
            db.add(WaSalesMemory(chat_id=PHONE,lead_id=lead.id,product_id=trade['product_id'],facts_json='{"demo_requested":true}'))
            db.add(WebMessage(chat_id=PHONE,direction='in',body='TRADE_SECRET_CONTEXT',state='received'))
            db.add(Audit(action='wa_auto_suppressed',entity='whatsapp_web',ref_id=old.id,detail='project_conflict'));db.commit();old_id=old.id;old_lead=lead.id
        a=send(c,1,'Hola, quiero informacion de MicroLab Free');assert a['send'],a
        assert len(calls)==1
        assert send(c,1,'Hola, quiero informacion de MicroLab Free')['reason']=='duplicate'
        b=send(c,2,'¿Cuánto cuesta MicroLab Pro?');assert b['send'] and 'S/214' in b['reply'] and '90 días' not in b['reply']
        d=send(c,3,'Ya realice el pago');assert d['send'] and 'verific' in d['reply'];assert len(calls)==1
        with SessionLocal() as db:
            mchat=db.scalar(select(WebChat).where(WebChat.product_id==micro['product_id']));assert mchat.chat_id!=PHONE and mchat.lead_id!=old_lead and mchat.mode=='bot'
            assert db.get(WebChat,old_id).product_id==trade['product_id'];assert db.get(WebChat,old_id).mode=='human'
            assert json.loads(db.get(WaSalesMemory,PHONE).facts_json)=={'demo_requested':True}
            assert json.loads(db.get(WaSalesMemory,mchat.chat_id).facts_json)['microlab_stage']=='payment_reported'
            op=db.scalar(select(WaSalesOpportunity).where(WaSalesOpportunity.chat_id==mchat.chat_id));assert op.status=='payment_reported'
            assert db.query(ProjectChatRoute).count()==2
            assert db.query(WebMessage).filter(WebMessage.chat_id==mchat.chat_id,WebMessage.state=='auto_sent').count()==3
            assert db.query(Job).filter(Job.title.like('Verificar pago MicroLab%')).count()==1
            mchatid=mchat.id
        assert c.put('/api/wa-web/chats/'+old_id,headers=KEY,json={'mode':'bot'}).status_code==200
        back=send(c,4,'Quiero información de TradeOS');assert back['send'],back
        # Generic follow-up is routed to last selected project; TradeOS remains its own session.
        assert send(c,5,'MicroLab Free')['send'];assert len(calls)==2
        actual=[]
        async def bridge(method,path,**kw):actual.append(kw['json']['chat_id']);return {'external_id':'manual-test41'}
        monkeypatch.setattr('app.whatsapp_web_api.bridge_request',bridge)
        assert c.post('/api/wa-web/chats/'+mchatid+'/reply',headers=KEY,json={'body':'Respuesta manual QA'}).status_code==200
        assert actual==[PHONE]
        assert send(c,6,'BAJA')['reason']=='opted_out'
        assert not send(c,7,'TradeOS')['send'];assert not send(c,8,'MicroLab Free')['send']
        assert c.post('/api/wa-web/chats/'+mchatid+'/reply',headers=KEY,json={'body':'No permitido'}).status_code==409

def test_playground_isolated_both_models_and_review(monkeypatch):
    calls=[]
    async def fake(msgs,provider,model,**kw):
        calls.append((provider,model,msgs));return 'Puedes explorar recursos gratuitos de IA aplicada.'
    monkeypatch.setattr('app.model_hub.chat',fake)
    with TestClient(app) as c:
        _,micro=setup(c);url=f'/api/agent41/projects/{micro["id"]}/simulate'
        assert c.post(url,json={'message':'MicroLab Free'}).status_code==401
        for prov,mod in [('openai','gpt-4.1-mini'),('ollama','qwen2.5:3b')]:
            r=c.post(url,headers=KEY,json={'message':'MicroLab Free','provider':prov,'model':mod});assert r.status_code==200,r.text
            v=r.json();assert v['provider']==prov and v['model']==mod and v['sent'] is False and v['sources'] and not v['review_required']
        assert [v[:2] for v in calls]==[('openai','gpt-4.1-mini'),('ollama','qwen2.5:3b')]
        with SessionLocal() as db:assert db.query(WebChat).count()==0 and db.query(WebMessage).count()==0 and db.query(WaSalesOpportunity).count()==0
        async def unsafe(*a,**kw):return 'Tu pago fue confirmado. Acceso por 90 días. https://fake.example/'
        monkeypatch.setattr('app.model_hub.chat',unsafe)
        x=c.post(url,headers=KEY,json={'message':'MicroLab Free','provider':'openai','model':'gpt-4.1-mini'}).json();assert x['review_required'] and not x['answer']
        r=send(c,21,'MicroLab Free');assert r['reason']=='review_required'
        async def failed(*a,**kw):raise TimeoutError('secret-not-printed')
        monkeypatch.setattr('app.model_hub.chat',failed)
        r=c.post(url,headers=KEY,json={'message':'MicroLab Free','provider':'openai'}).json();assert r['provider']=='fallback' and r['provider_error']=='TimeoutError'

def test_manual_hold_paused_and_ambiguity(monkeypatch):
    async def no_llm(*a,**kw):raise AssertionError('unexpected LLM')
    monkeypatch.setattr('app.model_hub.chat',no_llm)
    with TestClient(app) as c:
        trade,micro=setup(c)
        with SessionLocal() as db:
            old=WebChat(chat_id=PHONE,product_id=trade['product_id'],mode='human');db.add(old);db.flush();db.add(Audit(action='wa_handover',entity='whatsapp_web',ref_id=old.id,detail='human'));db.commit()
        assert not send(c,30,'MicroLab Free')['send']
        assert send(c,31,'MicroLab y TradeOS')['reason']=='project_ambiguous'
        assert c.put(f'/api/projects/{micro["id"]}/status',headers=KEY,json={'status':'paused'}).status_code==200
        assert send(c,32,'MicroLab Free')['reason']=='project_not_active'
