"""Regression for real WhatsApp bug (November 24, 2026).
No message is sent to WhatsApp; bridge and model calls are simulated.
"""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.whatsapp_web_models import WebMessage
from app.wa_sales_engine import review_reply,verified_product_response,customer_voice_errors,HOTFIX_VERSION
from app.autopilot_models import Knowledge

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def reset():
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    yield
    s.wa_web_enabled=False;s.wa_web_bridge_secret=''

def setup(c):
    p=next(x for x in c.get('/api/v3/products',headers=KEY).json() if x['name']=='CORIVA TradeOS')
    r=c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama','model_name':'qwen2.5:3b',
              'product_id':p['id'],'start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':20})
    assert r.status_code==200,r.text
    return p

def inbound(c,event,txt):
    return c.post('/api/wa-web/inbound',headers=BRIDGE,json={'event_id':event,'chat_id':'51999900002@c.us',
            'phone':'51999900002','name':'QA','body':txt,'kind':'text'})

def test_reproduced_wrong_reply_is_rejected_even_though_paraphrased():
    context={'current_intent':'product_information',
             'current_customer_text':'Hola, quiero toda la información disponible sobre Kiba trade que hace funcionalidades y precios estoy evaluando para mi agencia de carga',
             'product':'CORIVA TradeOS','approved_excerpts':[],
             'prospect':{'email_received':False,'email_conflict':False,'company_conflict':False,'demo_requested':False}}
    wrong='Hola, necesito información detallada sobre el CORIVA TradeOS, sus funcionalidades y precios. Estoy bien si me envías todo eso para evaluarlo para mi agencia de carga.'
    reasons=review_reply(wrong,context)
    assert 'perspectiva_del_cliente' in reasons
    assert 'solicitud_del_cliente_reescrita' in reasons


def test_real_prompt_never_calls_llm_for_product_info(monkeypatch):
    async def bad_model(*args,**kwargs):
        return 'Hola, necesito información detallada sobre el CORIVA TradeOS, sus funcionalidades y precios.'
    monkeypatch.setattr('app.model_hub.chat',bad_model)
    with TestClient(app) as c:
        setup(c)
        with SessionLocal() as db:
            db.add(Knowledge(title='Ficha comercial aprobada CORIVA TradeOS',status='approved',
                 body='CORIVA TradeOS permite preparar cotizaciones logísticas.\nTradeOS incluye registro de propuestas.'))
            db.commit()
        r=inbound(c,'actual002','Hola, quiero toda la información disponible sobre Kiba trade que hace funcionalidades y precios estoy evaluando para mi agencia de carga')
        assert r.status_code==200
        result=r.json();assert result['send'] is True,result
        assert 'cotizaciones logísticas' in result['reply']
        assert 'necesito información detallada' not in result['reply']
        assert 'para mi agencia de carga' not in result['reply']
        assert 'precios vigentes deben confirmarse' in result['reply']
        assert c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':result['message_id'],'state':'auto_sent'}).status_code==200
        with SessionLocal() as db:
            assert db.scalar(select(WebMessage).where(WebMessage.state=='auto_sent'))
        # Duplicate webhook MUST NOT send another reply.
        assert inbound(c,'actual002','Hola, quiero toda la información disponible sobre Kiba trade que hace funcionalidades y precios estoy evaluando para mi agencia de carga').json()['send'] is False


def test_no_ficha_means_real_followup_not_a_fake_datasheet(monkeypatch):
    async def never(*args,**kwargs):raise AssertionError('Must not invoke LLM here')
    monkeypatch.setattr('app.model_hub.chat',never)
    with TestClient(app) as c:
        setup(c)
        r=inbound(c,'missing01','Envíame toda la información y precios de TradeOS')
        assert r.json()['send'] is True
        assert 'un asesor' in r.json()['reply']
        assert 'precios sin confirmar' in r.json()['reply']


def test_unapproved_docs_cannot_be_used_to_state_features():
    with TestClient(app) as c:
        setup(c)
        with SessionLocal() as db:
            db.add(Knowledge(title='TradeOS prueba',status='provisional',body='TradeOS ofrece inventarios y envíos garantizados.'))
            db.commit()
        r=inbound(c,'unapproved01','Quiero toda la información de TradeOS')
        assert r.json()['send'] is True
        assert 'inventarios' not in r.json()['reply']


def test_conflicting_approved_prices_not_invented():
    ctx={'product':'CORIVA TradeOS','current_customer_text':'¿Cuánto cuesta?','prospect':{'email_received':False,'company_received':False},
         'approved_excerpts':[{'excerpt':'TradeOS permite preparar cotizaciones. Precio S/ 1547.'},
                              {'excerpt':'TradeOS incluye gestión comercial. Precio S/ 4547.'}]}
    reply=verified_product_response(ctx)
    assert '1547' not in reply and '4547' not in reply
    assert 'confirmarse' in reply


def test_version_and_guard():
    assert HOTFIX_VERSION=='3.2.2'
    assert 'perspectiva_del_cliente' in customer_voice_errors('Necesito saber los precios para mi agencia.')
