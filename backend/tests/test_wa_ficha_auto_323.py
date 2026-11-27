"""WhatsApp sales card auto-fill, without real model or outgoing messages."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.db import Base,engine,SessionLocal
from app.wa_sales_engine import extract_facts,AUTO_CRM_VERSION

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def setup():
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    yield
    s.wa_web_enabled=False;s.wa_web_bridge_secret=''

def incoming(event,text):
    return {'event_id':event,'chat_id':'51999900003@c.us','phone':'51999900003','name':'Ivanna','body':text,'kind':'text'}

def test_extracts_explicit_name_company_email_excel():
    f=extract_facts('Me llamo Carlos Soto, mi agencia se llama Andes Cargo SAC; usamos Excel y necesito una demostración. Mi correo es carlos@andescargo.pe')
    assert f['contact_name']=='Carlos Soto'
    assert f['company']=='Andes Cargo SAC'
    assert f['email']=='carlos@andescargo.pe'
    assert f['uses_excel'] and f['demo_requested']

def test_question_does_not_invent_email_or_schedule():
    f=extract_facts('OK, para cuándo y qué necesita de mi correo, número o qué hace falta para la demostración')
    assert f['schedule_question']
    assert not f['email'] and not f['contact_name'] and not f['company']
    assert not f['availability_preference']

def test_excel_unknown_distinct_from_negative():
    f=extract_facts('Quiero una demostración. Mi empresa es Carga Sur SAC')
    assert not f['uses_excel'] and not f['does_not_use_excel']
    assert f['company']=='Carga Sur SAC'
    f=extract_facts('No usamos Excel, todo está en un sistema interno')
    assert f['does_not_use_excel'] and not f['uses_excel']

def test_inbound_autofills_and_does_not_book():
    from app.models import Meeting
    with TestClient(app) as c:
        c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':False,'model_provider':'ollama','start_hour':0,'end_hour':24})
        assert c.post('/api/wa-web/inbound',headers=BRIDGE,json=incoming('autocrm001','Necesito una demostración de TradeOS')).status_code==200
        id=c.get('/api/wa-web/chats',headers=KEY).json()[0]['id']
        sale=c.get('/api/wa-web/chats/'+id+'/sales',headers=KEY).json()
        assert sale['facts']['demo_requested']
        assert sale['next_action'].startswith('Solicitar correo')
        assert not sale['lead']['email']
        assert not sale['facts'].get('uses_excel')
        c.post('/api/wa-web/inbound',headers=BRIDGE,json=incoming('autocrm002','Me llamo Carlos Soto, mi empresa se llama Andes Cargo SAC; usamos Excel. Mi correo es carlos@andes.pe'))
        sale=c.get('/api/wa-web/chats/'+id+'/sales',headers=KEY).json()
        assert sale['lead']['name']=='Carlos Soto'
        assert sale['lead']['company']=='Andes Cargo SAC'
        assert sale['lead']['email']=='carlos@andes.pe'
        assert sale['facts']['uses_excel']
        assert sale['next_action'].startswith('Consultar día')
        with SessionLocal() as db:assert db.query(Meeting).count()==0

def test_direct_schedule_followup_no_model_or_fake_booking(monkeypatch):
    async def fail(*args,**kwargs):raise AssertionError('No LLM necessary for scheduling question')
    monkeypatch.setattr('app.model_hub.chat',fail)
    with TestClient(app) as c:
        c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','start_hour':0,'end_hour':24,'min_reply_seconds':0})
        c.post('/api/wa-web/inbound',headers=BRIDGE,json=incoming('autocrm010','Necesito una demostración'))
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=incoming('autocrm011','OK, para cuándo y qué necesito darte, correo o número?'))
        assert r.status_code==200 and r.json()['send'] is True,r.text
        assert 'correo' in r.json()['reply'].lower()
        assert 'fecha asignada' in r.json()['reply'].lower()

def test_version():assert AUTO_CRM_VERSION=='3.2.3'
