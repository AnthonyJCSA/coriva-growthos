"""MicroLab buyer-policy tests. Uses fake SQLite and mock bridge; never sends real WhatsApp or money."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import Base, engine, SessionLocal
from app.config import settings
from app.autopilot_models import Knowledge
from app.v3_models import V3Product
from app.wa_sales_models import WaSalesOpportunity
from app.microlab_closer import intent,reply,is_microlab,VERSION

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def sandbox():
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();old=(s.wa_web_enabled,s.wa_web_bridge_secret,s.microlab_payment_instructions_enabled,s.microlab_interbank_account,s.microlab_interbank_cci)
    s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    s.microlab_payment_instructions_enabled=True
    s.microlab_interbank_account='TEST_ACCOUNT_NOT_REAL';s.microlab_interbank_cci='TEST_CCI_NOT_REAL'
    yield
    s.wa_web_enabled,s.wa_web_bridge_secret,s.microlab_payment_instructions_enabled,s.microlab_interbank_account,s.microlab_interbank_cci=old

def setup(c,with_approved=True):
    with SessionLocal() as db:
        ws=db.execute(__import__('sqlalchemy').text('select id from v3_workspaces limit 1')).first()
        pid='pro-test-001'
        db.add(V3Product(id=pid,workspace_id=ws[0],name='Anthony Claude MicroLab Pro'))
        if with_approved:
            db.add(Knowledge(title='Anthony Claude MicroLab Pro condiciones aprobadas',status='approved',source='operator',body='Anthony Claude MicroLab Pro incluye biblioteca durante 90 días, una sesión grupal mensual y pago único de S/214 con IGV incluido.'))
        db.commit()
    rsp=c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','product_id':pid,'start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':300})
    assert rsp.status_code==200,rsp.text
    return pid

def send(c,seq,body):
    p={'event_id':f'microlab-350-{seq:04}','chat_id':'51999881234@c.us','phone':'51999881234','name':'Cliente de prueba','body':body,'kind':'text'}
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=p)
    assert r.status_code==200,r.text
    d=r.json()
    if d.get('send'):
        c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':d['message_id'],'state':'auto_sent','external_id':f'test-micro-{seq}'})
    return d

def test_purchase_and_info_no_demo():
    with TestClient(app) as c:
        setup(c)
        a=send(c,1,'Hola, ¿cuánto cuesta MicroLab Pro?')
        assert a['send'] and 'S/214' in a['reply']
        b=send(c,2,'Quiero comprar MicroLab Pro')
        assert b['send'] and '90 días' in b['reply'] and 'demostración' not in b['reply']
        d=send(c,3,'Sí')
        assert d['send'] and 'TEST_CCI_NOT_REAL' in d['reply']
        e=send(c,4,'Ya pagué, envié el comprobante')
        assert e['send'] and 'verific' in e['reply'] and 'todavía no se ha activado' in e['reply']
        chats=c.get('/api/wa-web/chats',headers=KEY).json()
        sales=c.get('/api/wa-web/chats/'+chats[0]['id']+'/sales',headers=KEY).json()
        assert sales['facts']['microlab_stage']=='payment_reported'
        assert any(o['kind']=='microlab_pro' and o['status']=='payment_reported' for o in sales['opportunities'])
        assert not any(o['kind']=='demo' for o in sales['opportunities'])

def test_bank_stays_hidden_if_disabled():
    settings().microlab_payment_instructions_enabled=False
    with TestClient(app) as c:
        setup(c)
        a=send(c,1,'Necesito los datos de cuenta para pagar')
        assert a['send'] and 'TEST_CCI_NOT_REAL' not in a['reply']

def test_bank_stays_hidden_without_approved_product_docs():
    with TestClient(app) as c:
        setup(c,with_approved=False)
        a=send(c,1,'¿Cuál es el CCI de Interbank?')
        assert a['send'] and 'TEST_CCI_NOT_REAL' not in a['reply']

def test_plin_never_exposes_personal_account():
    with TestClient(app) as c:
        setup(c)
        a=send(c,1,'No puedo pagar por Interbank, ¿aceptan Plin con QR?')
        assert a['send'] and 'asesor' in a['reply'].lower()
        assert 'TEST_CCI_NOT_REAL' not in a['reply']

def test_free_doesnt_start_payment():
    with TestClient(app) as c:
        setup(c)
        a=send(c,1,'Quiero el recurso gratis')
        assert a['send'] and '30-activos' in a['reply'], a
        chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
        sales=c.get('/api/wa-web/chats/'+chat['id']+'/sales',headers=KEY).json()
        assert not any(o['kind']=='microlab_pro' for o in sales['opportunities'])

def test_non_microlab_keeps_old_routing():
    assert not is_microlab(type('P',(),{'name':'CORIVA TradeOS'})())
    assert intent('Quiero información de MicroLab Pro')=='offer'
    assert intent('Envío voucher')=='payment_reported'
    assert intent('Necesito soporte')=='support'
    assert VERSION.startswith('3.5')

def test_repeated_payment_proof_doesnt_duplicate_review_jobs():
    from app.models import Job
    with TestClient(app) as c:
        setup(c)
        send(c,1,'Ya pagué, envié el voucher')
        send(c,2,'Ya pagué, envié el voucher')
        with SessionLocal() as db:
            jobs=db.query(Job).filter(Job.title.like('%MicroLab Pro%')).all()
            assert len(jobs)==1
            opp=db.query(WaSalesOpportunity).filter_by(kind='microlab_pro').one()
            assert opp.status=='payment_reported'

def test_email_and_name_explicitly_update_crm_without_b2b_demo():
    with TestClient(app) as c:
        setup(c)
        send(c,1,'Quiero comprar MicroLab Pro, me llamo Ana López')
        send(c,2,'Mi correo es ana.test@example.com')
        sales=c.get('/api/wa-web/chats/'+c.get('/api/wa-web/chats',headers=KEY).json()[0]['id']+'/sales',headers=KEY).json()
        assert sales['facts']['contact_name']=='Ana López'
        assert sales['lead']['email']=='ana.test@example.com'
        assert not any(o['kind']=='demo' for o in sales['opportunities'])


def test_specific_free_project_not_replaced_by_generic_guide():
    with TestClient(app) as c:
        setup(c)
        response=send(c,1,'Quiero el GrowthOS gratis de MicroLab Free')
        assert response['send'] and 'edición educativa Free' in response['reply']
        assert '30-activos' not in response['reply']

def test_live_asset_asks_name_not_money():
    with TestClient(app) as c:
        setup(c)
        response=send(c,1,'Quiero el activo del LIVE')
        assert response['send'] and '¿Qué activo' in response['reply']
        assert 'S/214' not in response['reply']
