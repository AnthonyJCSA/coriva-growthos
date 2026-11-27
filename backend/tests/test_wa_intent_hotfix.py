"""Regression tests for no-loop, proper message roles, data-safe product information.
Never contacts WhatsApp or Ollama: dependency mocked.
"""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.wa_sales_engine import wants_product_information,strip_role_prefix,review_reply
from app.whatsapp_web_models import WebMessage
from app.wa_sales_models import WaSalesOpportunity, WaSalesMemory
from app.autopilot_models import Knowledge
from app.models import Job
from sqlalchemy import select

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def db_reset():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    s=settings();s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key'];s.ai_provider='rules'
    yield
    s.wa_web_enabled=False;s.wa_web_bridge_secret=''

def input(eid,text):
    return {'event_id':eid,'chat_id':'51999900001@c.us','phone':'51999900001',
            'name':'Cliente QA','body':text,'kind':'text'}

def setup(c, product_id=''):
    data={'auto_reply':True,'model_provider':'ollama','model_name':'qwen2.5:3b',
          'product_id':product_id,'start_hour':0,'end_hour':24,
          'min_reply_seconds':0,'daily_limit':20}
    assert c.put('/api/wa-web/settings',headers=KEY,json=data).status_code==200

def product(c):
    return next(x for x in c.get('/api/v3/products',headers=KEY).json() if x['name']=='CORIVA TradeOS')

def test_spanish_intent_detection_handles_acceptance_and_direct_request():
    assert wants_product_information('Información TradeOS')
    assert wants_product_information('Sí envíame toda la información')
    assert wants_product_information('Si','¿Puedo enviarte información de TradeOS?')
    assert wants_product_information('Claro','Te comparto las funcionalidades y detalles')
    assert not wants_product_information('Buenas tardes')
    assert not wants_product_information('Sí','¿Quieres agendar la reunión?')
    assert strip_role_prefix('CORIVA: Hola, bienvenido')=='Hola, bienvenido'

def test_without_approved_product_docs_creates_followup_not_fake_features(monkeypatch):
    async def never_call(*args,**kwargs):
        raise AssertionError('LLM cannot supply unverified product facts')
    monkeypatch.setattr('app.model_hub.chat',never_call)
    with TestClient(app) as c:
        p=product(c);setup(c,p['id'])
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('info001','Sí, envíame toda la información de TradeOS'))
        assert r.status_code==200,r.text
        data=r.json()
        assert data['send'] is True,data
        assert 'registramos tu consulta' in data['reply'].lower()
        assert 'precios sin confirmar' in data['reply'].lower()
        assert '¿puedo enviarte' not in data['reply'].lower()
        assert 'albaranes' not in data['reply'].lower()
        with SessionLocal() as db:
            assert db.scalar(select(WaSalesOpportunity).where(WaSalesOpportunity.kind=='information')) is not None
            assert db.query(Job).filter(Job.title.like('%información%')).count()==1
            assert db.query(WaSalesMemory).one().facts_json.find('info_requested')>=0
        # Second request: no duplicate task or opportunity.
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('info002','Envíame información sobre TradeOS'))
        assert r.status_code==200
        with SessionLocal() as db:
            assert db.query(WaSalesOpportunity).filter(WaSalesOpportunity.kind=='information').count()==1
            assert db.query(Job).filter(Job.title.like('%información%')).count()==1

def test_approved_info_uses_verified_source_not_unreliable_model(monkeypatch):
    async def never_chat(*args, **kwargs):
        raise AssertionError('An information request must be answered from approved facts, not by LLM improvisation')
    monkeypatch.setattr('app.model_hub.chat',never_chat)
    with TestClient(app) as c:
        p=product(c);setup(c,p['id'])
        with SessionLocal() as db:
            db.add(Knowledge(title='Ficha aprobada CORIVA TradeOS',status='approved',
                             body='CORIVA TradeOS permite preparar cotizaciones logísticas.'))
            db.commit()
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('approved001','Sí, envíame toda la información de TradeOS'))
        assert r.status_code==200,r.text
        d=r.json();assert d['send'] is True,d
        assert 'TradeOS permite preparar cotizaciones logísticas' in d['reply']
        assert '¿Puedo enviarte' not in d['reply']
        assert 'Estoy evaluando' not in d['reply']


def test_looping_permission_is_prevented_by_verified_response(monkeypatch):
    async def bad_chat(*args, **kwargs):
        return '¿Puedo enviarte información sobre TradeOS?'
    monkeypatch.setattr('app.model_hub.chat',bad_chat)
    with TestClient(app) as c:
        p=product(c);setup(c,p['id'])
        with SessionLocal() as db:
            db.add(Knowledge(title='Ficha CORIVA TradeOS',body='TradeOS incluye cotizaciones.',status='approved'))
            db.commit()
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('loop001','Sí, envíame toda la información de TradeOS'))
        assert r.status_code==200
        assert r.json()['send'] is True
        assert 'TradeOS incluye cotizaciones' in r.json()['reply']
        assert '¿Puedo' not in r.json()['reply']

def test_literal_echo_is_not_sent(monkeypatch):
    async def echo(*args,**kwargs):return 'Cliente: Buenas tardes'
    monkeypatch.setattr('app.model_hub.chat',echo)
    with TestClient(app) as c:
        setup(c)
        r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('echo001','Buenas tardes'))
        assert r.json()['reason']=='review_required'
        with SessionLocal() as db:
            msg=db.query(WebMessage).filter(WebMessage.state=='review_required').one()
            assert 'eco_literal_del_cliente' in msg.error

def test_yes_after_offer_moves_forward_without_reasking(monkeypatch):
    async def fake_chat(msgs,provider,model,json_mode=False,timeout=120):
        return '¿Puedo enviarte información de TradeOS?'
    monkeypatch.setattr('app.model_hub.chat',fake_chat)
    with TestClient(app) as c:
        p=product(c);setup(c,p['id'])
        first=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('offered001','Buenas tardes'))
        assert first.json()['send'] is True
        # Simulate bridge delivery event before customer says yes.
        assert c.post('/api/wa-web/delivery',headers=BRIDGE,json={
            'message_id':first.json()['message_id'],'state':'auto_sent','external_id':'offered01'}).status_code==200
        second=c.post('/api/wa-web/inbound',headers=BRIDGE,json=input('accepted001','Sí'))
        assert second.status_code==200
        assert second.json()['send'] is True,second.json()
        assert 'registramos tu consulta' in second.json()['reply'].lower()
        assert '¿puedo' not in second.json()['reply'].lower()


def test_price_allowed_only_if_present_in_approved_document():
    ctx={'current_intent':'product_information','current_customer_text':'¿Cuánto cuesta?',
         'product':'CORIVA TradeOS','prospect':{'email_received':False,'email_conflict':False,
         'company_conflict':False,'demo_requested':False}}
    ctx['approved_excerpts']=[{'excerpt':'Ficha TradeOS: precio vigente aprobado S/ 1547 por licencia.'}]
    assert 'precio_no_validado_en_conversacion' not in review_reply('La licencia cuesta S/ 1547.',ctx)
    assert 'precio_no_validado_en_conversacion' in review_reply('La licencia cuesta S/ 2783.',ctx)
