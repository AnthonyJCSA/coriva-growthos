"""v3.4 regression from real user's incident and offline agent observability.
No external LLM, calendar or WhatsApp messages are sent.
"""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.db import Base,engine,SessionLocal
from app.main import app
from app.config import settings
from app.models import Lead
from app.sales_agent_policy import intent_for_turn, missing_field
from app.wa_sales_engine import wants_product_information, safe_context
from app.autopilot_models import Knowledge
from app.v3_models import V3Product
from app.whatsapp_web_models import WebMessage
from sqlalchemy import select

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def sandbox():
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();old=(s.wa_web_enabled,s.wa_web_bridge_secret)
    s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    yield
    s.wa_web_enabled,s.wa_web_bridge_secret=old


def setup(c,pause=0):
    prods=c.get('/api/v3/products',headers=KEY).json()
    pid=next(x['id'] for x in prods if x['name']=='CORIVA TradeOS')
    response=c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'calendar_auto_booking':False,
           'model_provider':'ollama','product_id':pid,'start_hour':0,'end_hour':24,
           'min_reply_seconds':pause,'daily_limit':300})
    assert response.status_code==200,response.text
    return pid


def inbound(c,i,body,delivery=True):
    payload={'event_id':f'sales-agent340-{i:03}','chat_id':'51999661000@c.us',
             'phone':'51999661000','name':'Ivanna (perfil no verificado)','body':body,'kind':'text'}
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=payload)
    assert r.status_code==200,r.text
    d=r.json()
    if d.get('send') and delivery:
        response=c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':d['message_id'],
                           'state':'auto_sent','external_id':f'sales-agent-wa-{i}'})
        assert response.status_code==200,response.text
    return d


def sale(c):
    chats=c.get('/api/wa-web/chats',headers=KEY).json()
    assert len(chats)==1
    c_id=chats[0]['id']
    return (c.get('/api/wa-web/chats/'+c_id+'/sales',headers=KEY).json(),
            c.get('/api/wa-web/chats/'+c_id+'/agent-decision',headers=KEY).json())


def test_exact_customer_message_routes_demo_and_requests_email():
    assert not wants_product_information('Sí, quiero continuar con la demostración, qué información necesita de mí')
    assert intent_for_turn('Sí, quiero continuar con la demostración, qué información necesita de mí',
                           {'demo_requested':True})=='demo_funnel'
    with TestClient(app) as c:
        setup(c)
        first=inbound(c,1,'Quiero la demostración')
        assert first['send'] is True and 'correo' in first['reply'].lower()
        second=inbound(c,2,'Sí, quiero continuar con la demostración, qué información necesita de mí')
        assert second['send'] is True,second
        assert 'correo' in second['reply'].lower()
        assert 'permite organizar expedientes' not in second['reply'].lower()
        state,decision=sale(c)
        assert state['facts']['demo_requested'] is True
        assert decision['intent']=='demo_funnel'
        assert decision['next_required_field']=='email'
        assert decision['funnel_stage']=='collecting_email'
        assert decision['calendar_auto_booking'] is False


def test_followup_collects_and_remembers_per_slot():
    with TestClient(app) as c:
        setup(c)
        assert 'correo' in inbound(c,1,'Necesito una demostración')['reply'].lower()
        assert 'empresa' in inbound(c,2,'Mi correo es contacto@cargaejemplo.pe')['reply'].lower()
        assert 'llamas' in inbound(c,3,'Mi empresa se llama Ivanix SAC')['reply'].lower()
        assert 'horario' in inbound(c,4,'Me llamo Ana Soto')['reply'].lower()
        state,decision=sale(c)
        assert state['lead']['email']=='contacto@cargaejemplo.pe'
        assert state['lead']['company']=='Ivanix SAC'
        assert state['facts']['contact_name']=='Ana Soto'
        assert decision['funnel_stage']=='collecting_availability'
        assert state['next_action'].lower().startswith('consultar día')


def test_agent_explains_when_reply_throttled_but_memory_persists():
    with TestClient(app) as c:
        setup(c,pause=300)
        a=inbound(c,1,'Quiero una demostración')
        assert a['send']
        b=inbound(c,2,'¿Qué información necesita de mí?')
        assert b=={'send':False,'reason':'limite_conversacion'}
        state,decision=sale(c)
        assert decision['last_suppression_reason']=='limite_conversacion'
        assert state['facts']['demo_requested'] is True
        r=c.get('/api/wa-web/agent/metrics?days=7',headers=KEY)
        assert r.status_code==200,r.text
        m=r.json()
        assert m['received']==2 and m['auto_sent']==1
        assert m['suppressed_by_reason']['limite_conversacion']==1
        assert m['demo_requests']==1


def test_chunked_approved_retrieval_finds_details_beyond_old_1200_char_limit():
    with TestClient(app) as c:
        pid=setup(c)
        # First paragraph intentionally irrelevant; the answer is near the end.
        long_prefix='CORIVA TradeOS - Introducción general.\n\n'+'Texto inicial sin datos verificables. '*45
        with SessionLocal() as db:
            db.add(Knowledge(title='CORIVA TradeOS ficha comercial',status='approved',
                     body=long_prefix+'\n\nCORIVA TradeOS incluye portal de clientes con expedientes y documentos permitidos.'))
            db.add(Knowledge(title='CORIVA TradeOS borrador',status='draft',
                     body='CORIVA TradeOS garantiza ganancias ilimitadas y cotiza automáticamente aduanas.'))
            db.commit()
            product=db.get(V3Product,pid)
            docs=safe_context(db,None,product,'¿Tiene portal de clientes?')
            assert docs and any('portal de clientes' in d['excerpt'] for d in docs)
            assert all('ganancias ilimitadas' not in d['excerpt'] for d in docs)
            assert all('source_id' in d for d in docs)


def test_private_operational_metrics_endpoint_requires_api_key():
    with TestClient(app) as c:
        assert c.get('/api/wa-web/agent/metrics').status_code==401
        assert c.get('/api/wa-web/agent/metrics?days=0',headers=KEY).status_code==422
        assert c.get('/api/wa-web/agent/metrics?days=7',headers=KEY).status_code==200


def test_golden_policy_cases_are_all_correct():
    from scripts.eval_sales_agent import run
    report=run(Path(__file__).resolve().parents[1]/'evals/golden_dialogues.jsonl')
    assert report['cases']>=40
    assert report['intent_accuracy']==1.0
    assert report['failures']==[]
