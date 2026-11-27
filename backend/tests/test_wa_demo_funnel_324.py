"""GrowthOS 3.2.4 - actual conversational sales funnel, not live WhatsApp sends."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.models import Lead,Meeting
from app.wa_sales_models import WaSalesOpportunity
from app.wa_sales_engine import extract_facts,contextual_facts,SALES_FUNNEL_VERSION
from app.autopilot_models import Knowledge

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def sandbox():
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings();s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    yield
    s.wa_web_enabled=False;s.wa_web_bridge_secret=''

def send(c,seq,body,auto=True):
    p={'event_id':f'flow-event-{seq:04}','chat_id':'51999908888@c.us',
       'phone':'51999908888','name':'Perfil de prueba','body':body,'kind':'text'}
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=p)
    assert r.status_code==200,r.text
    d=r.json()
    if d.get('send') and auto:
        rr=c.post('/api/wa-web/delivery',headers=BRIDGE,json={'message_id':d['message_id'],
                   'state':'auto_sent','external_id':f'wa-out-{seq}'})
        assert rr.status_code==200,rr.text
    return d

def setup_bot(c):
    prods=c.get('/api/v3/products',headers=KEY).json()
    pid=next(p['id'] for p in prods if p['name']=='CORIVA TradeOS')
    assert c.put('/api/wa-web/settings',headers=KEY,json={'auto_reply':True,'model_provider':'ollama',
              'product_id':pid,'start_hour':0,'end_hour':24,'min_reply_seconds':0,'daily_limit':50}).status_code==200
    return pid

def test_purchasing_question_offers_demo_not_customer_email():
    with TestClient(app) as c:
        setup_bot(c)
        result=send(c,1,'¿Cómo lo puedo adquirir?')
        assert result['send'] and 'demostración' in result['reply']
        assert 'te gustaría agendar' in result['reply'].lower()
        assert 'escrib' not in result['reply'].lower()
        chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
        sale=c.get(f"/api/wa-web/chats/{chat['id']}/sales",headers=KEY).json()
        assert sale['facts']['purchase_interest'] and not sale['facts'].get('demo_requested')
        assert not sale['opportunities'] or not any(x['kind']=='demo' for x in sale['opportunities'])

def test_yes_after_demo_offer_starts_guided_capture():
    with TestClient(app) as c:
        setup_bot(c)
        send(c,1,'¿Cómo lo puedo adquirir?')
        result=send(c,2,'Sí, por favor')  # see below: phrase should count as affirmation
        assert result['send'] and 'correo' in result['reply'].lower()
        chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
        sale=c.get(f"/api/wa-web/chats/{chat['id']}/sales",headers=KEY).json()
        assert sale['facts']['demo_requested']
        assert len([x for x in sale['opportunities'] if x['kind']=='demo'])==1

def test_step_by_step_to_pending_calendar_no_fake_meeting():
    with TestClient(app) as c:
        setup_bot(c)
        first=send(c,1,'Necesito una demostración')
        assert first['send'] and 'correo' in first['reply'].lower()
        second=send(c,2,'Mi correo es qa@andescargo.pe')
        assert 'empresa' in second['reply'].lower()
        third=send(c,3,'Andes Cargo SAC')
        assert 'llamas' in third['reply'].lower()
        fourth=send(c,4,'Carlos Soto')
        assert 'día' in fourth['reply'].lower()
        fifth=send(c,5,'Prefiero el jueves a las 4 pm')
        assert fifth['send'] and 'pendiente' in fifth['reply'].lower()
        chat=c.get('/api/wa-web/chats',headers=KEY).json()[0]
        sale=c.get(f"/api/wa-web/chats/{chat['id']}/sales",headers=KEY).json()
        assert sale['lead']['company']=='Andes Cargo SAC'
        assert sale['lead']['email']=='qa@andescargo.pe'
        assert sale['facts']['contact_name']=='Carlos Soto'
        assert sale['facts']['availability_preference']
        demo=next(x for x in sale['opportunities'] if x['kind']=='demo')
        assert demo['status']=='pending_confirmation'
        with SessionLocal() as db:assert db.query(Meeting).count()==0

def test_admin_must_confirm_real_calendar_record_and_is_idempotent():
    with TestClient(app) as c:
        setup_bot(c)
        send(c,1,'Necesito una demostración')
        send(c,2,'contacto@andescargo.pe')
        send(c,3,'Andes Cargo SAC')
        send(c,4,'Carlos Soto')
        send(c,5,'Martes a las 10:00 am')
        requests=c.get('/api/wa-web/demo-requests',headers=KEY).json()
        assert len(requests)==1 and requests[0]['ready_to_review']
        opid=requests[0]['opportunity_id']
        assert c.post('/api/wa-web/demo-requests/'+opid+'/confirm',json={}).status_code==401
        at=(datetime.now(ZoneInfo('America/Lima'))+timedelta(days=3)).replace(hour=10,minute=0,second=0,microsecond=0)
        r=c.post('/api/wa-web/demo-requests/'+opid+'/confirm',headers=KEY,json={'start_at':at.isoformat(),'duration_minutes':30,'sync_calendar':False})
        assert r.status_code==200,r.text
        assert r.json()['status']=='scheduled' and r.json()['calendar']=='local'
        again=c.post('/api/wa-web/demo-requests/'+opid+'/confirm',headers=KEY,json={'start_at':at.isoformat()})
        assert again.status_code==200 and again.json()['deduplicated']
        with SessionLocal() as db:
            assert db.query(Meeting).count()==1
            assert db.query(WaSalesOpportunity).filter_by(kind='demo',status='scheduled').count()==1
            assert db.query(Lead).one().status=='reunion'

def test_booking_requires_complete_facts_and_real_future_time():
    with TestClient(app) as c:
        setup_bot(c)
        send(c,1,'Necesito una demostración')
        requests=c.get('/api/wa-web/demo-requests',headers=KEY).json()
        assert not requests[0]['ready_to_review']
        at=(datetime.now(ZoneInfo('America/Lima'))+timedelta(days=1)).isoformat()
        assert c.post('/api/wa-web/demo-requests/'+requests[0]['opportunity_id']+'/confirm',headers=KEY,json={'start_at':at}).status_code==422
        with SessionLocal() as db:assert db.query(Meeting).count()==0

def test_extract_day_not_fake_appointment():
    assert extract_facts('Necesito una demostración')['demo_requested']
    assert contextual_facts('Sí, por favor','¿Te gustaría agendar una demostración?')['demo_requested']
    assert contextual_facts('Carlos Soto','¿Cómo te llamas?')['contact_name']=='Carlos Soto'
    assert contextual_facts('Andes Cargo SAC','¿Cómo se llama tu empresa?')['company']=='Andes Cargo SAC'
    assert SALES_FUNNEL_VERSION=='3.2.4'

def test_product_information_always_offers_demo_with_approved_fact():
    with TestClient(app) as c:
        pid=setup_bot(c)
        with SessionLocal() as db:
            db.add(Knowledge(title='CORIVA TradeOS ficha verificada',
                   body='CORIVA TradeOS permite organizar expedientes logísticos.\nCORIVA TradeOS incluye revisión de documentos asociados.',status='approved'))
            db.commit()
        r=send(c,1,'Información de TradeOS')
        assert r['send']
        assert 'expedientes' in r['reply'].lower()
        assert 'demostración' in r['reply'].lower() and 'agendar' in r['reply'].lower()
        r2=send(c,2,'Sí, por favor')
        assert 'correo' in r2['reply'].lower()


def test_human_confirm_can_send_transactional_whatsapp_once(monkeypatch):
    calls=[]
    async def fake_bridge(method,path,**kwargs):
        calls.append((method,path))
        return {'ok':True,'external_id':'test-confirm-1'}
    monkeypatch.setattr('app.whatsapp_web_api.bridge_request',fake_bridge)
    with TestClient(app) as c:
        setup_bot(c)
        for i,msg in enumerate(['Necesito una demostración','test@carga.pe','Agencia Cargo Sur SAC',
                                'Ana Rojas','Prefiero viernes a las 3 pm'],1):send(c,i,msg)
        op=c.get('/api/wa-web/demo-requests',headers=KEY).json()[0]
        at=(datetime.now(ZoneInfo('America/Lima'))+timedelta(days=3)).replace(hour=15,minute=0,second=0,microsecond=0)
        result=c.post('/api/wa-web/demo-requests/'+op['opportunity_id']+'/confirm',headers=KEY,json={
            'start_at':at.isoformat(),'send_whatsapp_confirmation':True})
        assert result.status_code==200,result.text
        assert result.json()['notification_status']=='sent'
        assert calls==[('POST','/send')]
        duplicate=c.post('/api/wa-web/demo-requests/'+op['opportunity_id']+'/confirm',headers=KEY,json={
            'start_at':at.isoformat(),'send_whatsapp_confirmation':True})
        assert duplicate.json()['deduplicated']
        assert len(calls)==1


def test_review_reply_never_confirms_nonexistent_calendar():
    from app.wa_sales_engine import review_reply
    ctx={'prospect':{'demo_requested':True,'email_received':False,'email_conflict':False,'company_conflict':False},
         'current_customer_text':'Necesito demostración','current_intent':'demo_funnel',
         'product':'CORIVA TradeOS','approved_excerpts':[]}
    assert 'cita_no_confirmada' in review_reply('Tu demostración está agendada para mañana.',ctx)
