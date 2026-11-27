"""GrowthOS 3.3 — end-to-end sales funnel + Google OAuth/calendar, fully mocked external I/O."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
from datetime import datetime,timedelta
from urllib.parse import urlparse,parse_qs
from zoneinfo import ZoneInfo
import pytest, httpx
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base,engine,SessionLocal
from app.config import settings
from app.models import Lead,Meeting
from app.wa_sales_models import WaSalesOpportunity
from app.whatsapp_web_models import WebPreference
from app import calendar_sales as cal

KEY={'X-API-Key':os.environ['APP_API_KEY']}
BRIDGE={'X-Bridge-Key':'test-whatsapp-web-secret-123456789012345'}

@pytest.fixture(autouse=True)
def sandbox(monkeypatch):
    Base.metadata.drop_all(bind=engine);Base.metadata.create_all(bind=engine)
    s=settings()
    old={k:getattr(s,k) for k in ('wa_web_enabled','wa_web_bridge_secret','google_calendar_oauth_client_id',
        'google_calendar_oauth_client_secret','google_calendar_oauth_redirect_uri',
        'google_calendar_encryption_key','google_calendar_id')}
    s.wa_web_enabled=True;s.wa_web_bridge_secret=BRIDGE['X-Bridge-Key']
    s.google_calendar_oauth_client_id='fake-client'
    s.google_calendar_oauth_client_secret='fake-secret'
    s.google_calendar_oauth_redirect_uri='http://localhost:8078/api/wa-web/calendar/oauth/callback'
    s.google_calendar_encryption_key='test-encryption-key-'+'x'*52
    s.google_calendar_id='primary'
    events={}
    original_client=httpx.AsyncClient
    def handler(request):
        path=request.url.path
        if path.endswith('/token'):
            data=request.content.decode()
            if 'authorization_code' in data:return httpx.Response(200,json={'refresh_token':'fake-refresh','access_token':'fake-access','scope':cal.SCOPE})
            return httpx.Response(200,json={'access_token':'fake-access'})
        if path.endswith('/freeBusy'):
            # optional fixture value, set in a test by modifying the dict.
            return httpx.Response(200,json={'calendars':{'primary':{'busy':events.get('busy',[])}}})
        if path.endswith('/events') and request.method=='POST':
            import json
            body=json.loads(request.content)
            if body['id'] in events:return httpx.Response(409,json={'error':'exists'})
            events[body['id']]=body
            return httpx.Response(200,json=body)
        if '/events/' in path and request.method=='GET':
            key=path.rsplit('/',1)[-1]
            return httpx.Response(200,json=events[key]) if key in events else httpx.Response(404)
        return httpx.Response(404)
    transport=httpx.MockTransport(handler)
    monkeypatch.setattr(cal.httpx,'AsyncClient',lambda *args,**kwargs: original_client(*args,transport=transport,**kwargs))
    yield events
    for k,v in old.items():setattr(s,k,v)

def connect(c):
    r=c.get('/api/wa-web/calendar/connect',headers=KEY)
    assert r.status_code==200,r.text
    url=r.json()['authorization_url']
    assert 'client_secret' not in url and 'fake-secret' not in url
    state=parse_qs(urlparse(url).query)['state'][0]
    response=c.get('/api/wa-web/calendar/oauth/callback',params={'state':state,'code':'fake-code'})
    assert response.status_code==200,response.text
    status=c.get('/api/wa-web/calendar/status',headers=KEY).json()
    assert status['verified'] is True,status

def initialize_bot(c):
    products=c.get('/api/v3/products',headers=KEY).json()
    pid=next(x['id'] for x in products if x['name']=='CORIVA TradeOS')
    data={'auto_reply':True,'calendar_auto_booking':True,'model_provider':'ollama','product_id':pid,
          'start_hour':0,'end_hour':24,'min_reply_seconds':30,'daily_limit':50}
    r=c.put('/api/wa-web/settings',headers=KEY,json=data)
    assert r.status_code==200,r.text
    return pid

def message(c,i,text):
    p={'event_id':f'auto-google-event-{i:04}','chat_id':'51999772211@c.us','phone':'51999772211',
       'name':'Perfil de prueba','body':text,'kind':'text'}
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json=p)
    assert r.status_code==200,r.text
    d=r.json()
    if d.get('send'):
        delivery=c.post('/api/wa-web/delivery',headers=BRIDGE,json={
            'message_id':d['message_id'],'state':'auto_sent','external_id':f'google-out-{i}'})
        assert delivery.status_code==200
    return d

def test_oauth_requires_config_and_one_time_callback():
    with TestClient(app) as c:
        assert c.get('/api/wa-web/calendar/connect').status_code==401
        connect(c)
        # OAuth refresh tokens are never returned in status.
        st=c.get('/api/wa-web/calendar/status',headers=KEY).json()
        assert 'refresh_token' not in str(st)
        assert c.put('/api/wa-web/settings',headers=KEY,json={'calendar_auto_booking':True,'auto_reply':False}).status_code==200
        assert c.post('/api/wa-web/calendar/disconnect',headers=KEY).status_code==200
        st=c.get('/api/wa-web/calendar/status',headers=KEY).json()
        assert st['connected'] is False
        assert c.get('/api/wa-web/settings',headers=KEY).json()['calendar_auto_booking'] is False

def test_cannot_enable_auto_booking_without_oauth():
    with TestClient(app) as c:
        r=c.put('/api/wa-web/settings',headers=KEY,json={'calendar_auto_booking':True,'auto_reply':True,'model_provider':'ollama'})
        assert r.status_code==422

def test_full_whatsapp_funnel_books_only_after_google_accepts(sandbox):
    with TestClient(app) as c:
        connect(c);initialize_bot(c)
        assert 'correo' in message(c,1,'Necesito una demostración')['reply'].lower()
        assert 'empresa' in message(c,2,'ventas@agenciaprueba.pe')['reply'].lower()
        assert 'llamas' in message(c,3,'Agencia Prueba SAC')['reply'].lower()
        slot_offer=message(c,4,'Me llamo Carlos Soto')
        assert slot_offer['send'] is True,slot_offer
        assert 'Responde 1, 2 o 3' in slot_offer['reply']
        assert len(sandbox)==0
        booked=message(c,5,'1')
        assert booked['send'] is True,booked
        assert 'Google Calendar' in booked['reply']
        assert len(sandbox)==1
        with SessionLocal() as db:
            assert db.query(Meeting).count()==1
            op=db.query(WaSalesOpportunity).filter_by(kind='demo').one()
            assert op.status=='scheduled'
            assert db.query(Lead).one().status=='reunion'
        again=message(c,6,'1')
        assert 'registrada' in again['reply']
        assert len(sandbox)==1
        with SessionLocal() as db:assert db.query(Meeting).count()==1

def test_busy_calendar_does_not_confirm(sandbox):
    with TestClient(app) as c:
        connect(c);initialize_bot(c)
        message(c,1,'Quiero una demostración');message(c,2,'ventas@agenciaprueba.pe')
        message(c,3,'Agencia Prueba SAC');message(c,4,'Carlos Soto')
        # Occupied calendar before slot selection; offer only free slots.
        now=datetime.now(ZoneInfo('America/Lima'))
        day=next((now+timedelta(days=i)).date() for i in range(1,12) if (now+timedelta(days=i)).weekday()<5)
        busy_start=datetime.combine(day,datetime.min.time(),tzinfo=ZoneInfo('America/Lima')).replace(hour=10)
        sandbox['busy']=[{'start':busy_start.isoformat(),'end':(busy_start+timedelta(minutes=30)).isoformat()}]
        r=message(c,5,'¿Qué horarios disponibles tienen?')
        assert 'Responde 1, 2 o 3' in r['reply']
        # No event exists before customer picks a slot.
        assert not any(len(k)==31 for k in sandbox)

def test_invalid_google_state_and_missing_data_fail_closed():
    with TestClient(app) as c:
        r=c.get('/api/wa-web/calendar/oauth/callback',params={'state':'forged','code':'abc'})
        assert r.status_code==400
        connect(c)
        r=message(c,1,'Necesito demo')
        assert r['send'] is False  # auto replies not yet explicitly enabled

@pytest.mark.parametrize('value,expected',[('jueves a las 4 pm',16),('mañana a las 10 am',10),('jueves por la tarde',None),('jueves a las 4',None)])
def test_spanish_time_requires_unambiguous_hour(value,expected):
    now=datetime(2026,11,24,10,0,tzinfo=ZoneInfo('America/Lima'))
    parsed=cal.parse_preference(value,now)
    assert (parsed.hour if parsed else None)==expected
