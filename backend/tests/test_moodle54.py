"""Isolated SQLite + simulated WhatsApp Bridge; manual Moodle workflow; never run with production database."""
import asyncio,os
from test_agent41_e2e import sandbox, setup, send, KEY, BRIDGE, PHONE
from test_payments41 import image,receipt
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.main import app
from app.db import SessionLocal
from app import moodle54 as m,payments41 as pay,commerce50 as co
from app.microlab_manual import SIGNUP
from app.models import Lead
from app.whatsapp_web_models import WebChat
import pytest

@pytest.fixture
def manual_config(monkeypatch):
    for key,val in {
        'MICROLAB_INTERBANK_ACCOUNT':'000-0000000000',
        'MICROLAB_INTERBANK_CCI':'000-000-000000000000-00',
        'MICROLAB_BANK_BENEFICIARY':'CORIVA QA',
        'MICROLAB_YAPE_PLIN_PHONE':'900000000',
        'MICROLAB_YAPE_PLIN_BENEFICIARY':'QA',
        'MICROLAB_YAPE_PLIN_CONFIRMED':'true',
        'MICROLAB_MODE':'pilot',
        'MICROLAB_PILOT_PHONE':PHONE.split('@')[0],
    }.items():monkeypatch.setenv(key,val)
    monkeypatch.delenv('MICROLAB_MOODLE_TOKEN',raising=False)
    assert not hasattr(m,'remote')

def ready(c):
    trade,micro=setup(c);pid=micro['id'];path='/api/payments41/projects/'+pid
    r=c.put(path+'/config',headers=KEY,json={'enabled':True,'beneficiary':'CORIVA PERU','image_b64':image(),'vision':False,'confirm':True});assert r.status_code==200,r.text
    s=c.get('/api/wa-web/settings',headers=KEY).json();s['auto_reply']=False;assert c.put('/api/wa-web/settings',headers=KEY,json=s).status_code==200
    r=c.put('/api/moodle54/projects/'+pid,headers=KEY,json={'enabled':True,'confirmed':True});assert r.status_code==200,r.text
    s['auto_reply']=True;assert c.put('/api/wa-web/settings',headers=KEY,json=s).status_code==200
    return trade,micro,path

def data(c,n,phone=PHONE):
    a=send(c,n,'DATOS: Ana Maria | Perez Solis | ana@example.test',phone);assert 'ACEPTO' in a['reply'],a
    return send(c,n+1,'ACEPTO',phone)
def rows(c,pid):return c.get('/api/moodle54/projects/'+pid,headers=KEY).json()['rows']
def orders(c,path):return c.get(path+'/orders',headers=KEY).json()
def test_free_no_longer_offered(manual_config):
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id']
        a=send(c,1,'MicroLab Free');assert 'S/42' in a['reply'] and 'DATOS:' not in a['reply']
        send(c,2,'DATOS: Ana Maria | Perez Solis | ana@example.test');send(c,3,'ACEPTO')
        asyncio.run(m.process());assert not rows(c,pid) and not orders(c,path)
        assert 'DATOS' in send(c,4,'ACCESO')['reply']

def test_pro_requires_delivered_quote_and_actual_approval(manual_config,monkeypatch):
    messages=[]
    async def send_bridge(method,path,**kwargs):
        assert method=='POST' and path=='/send'
        messages.append(kwargs['json']['text'])
        return {'external_id':'simulated'}
    monkeypatch.setattr('app.whatsapp_web_api.bridge_request',send_bridge)
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id']
        assert 'DATOS' in send(c,10,'MicroLab Pro')['reply']
        assert not send(c,11,'CONFIRMO PRO 42').get('media');assert not orders(c,path)
        assert 'ACEPTO' in send(c,12,'DATOS: Ana Maria | Perez Solis | ana@example.test')['reply']
        a=send(c,13,'ACEPTO',deliver=False);assert 'S/42' in a['reply']
        assert not send(c,14,'CONFIRMO PRO 42').get('media');assert not orders(c,path)
        assert 'CONFIRMO ACCESO 42' in send(c,15,'PRO')['reply'];a=send(c,16,'CONFIRMO PRO 42');assert 'media' in a,a
        assert all(x in a['reply'] for x in ('Interbank','CCI','Yape o Plin','000-0000000000','900000000'))
        assert SIGNUP not in a['reply']
        assert len(orders(c,path))==1 and orders(c,path)[0]['amount']=='42'
        assert 'media' in send(c,17,'REENVIAR QR');assert len(orders(c,path))==1
        asyncio.run(m.process());asyncio.run(m.notify());assert not messages;assert all(r['status']!='enrolled' for r in rows(c,pid))
        assert receipt(c,31,image('blue'),caption='comprobante de prueba')['send']
        pending=send(c,18,'Todo bien ya lo validaron?')['reply'];assert 'pendiente' in pending.lower() and SIGNUP not in pending;assert all(r['status']!='enrolled' for r in rows(c,pid))
        o=orders(c,path)[0];assert o['status']=='pending_verification'
        assert SIGNUP not in send(c,181,'CUENTA LISTA').get('reply','')
        with SessionLocal() as db:op,token=co.new_operator(db,pid,'QA','supervisor');db.commit()
        auth={**KEY,'X-Operator-Token':token};d=path+'/orders/'+o['id']+'/decision'
        assert c.post(d,headers=auth,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'QA0001'}).status_code==422
        assert c.post(d,headers=auth,json={'decision':'approve','bank_checked':True,'amount':'42','bank_reference':'QA0001'}).status_code==200
        assert SIGNUP in send(c,19,'MI ACCESO')['reply']
        asyncio.run(m.process());asyncio.run(m.process())
        r=rows(c,pid)[0];assert r['status']=='awaiting_registration' and r['signup_notice']=='queued'
        assert orders(c,path)[0]['delivery_status']=='pending'
        asyncio.run(m.notify());asyncio.run(m.notify());assert not messages  # direct response already sent the signup link
        assert 'verificará' in send(c,20,'CUENTA LISTA')['reply']
        assert rows(c,pid)[0]['status']=='registration_reported'
        url='/api/moodle54/projects/'+pid+'/manual/'+r['id']+'/complete'
        completion={'moodle_user_id':'22','email':'ana@example.test','course_id':7,'account_confirmed':True,'first_login_verified':True,'student_enrolled':True}
        assert c.post(url,headers=KEY,json=completion).status_code==403
        assert c.post(url,headers=auth,json={**completion,'course_id':8}).status_code==422
        assert c.post(url,headers=auth,json={**completion,'email':'other@example.test'}).status_code==422
        assert c.post(url,headers=auth,json={**completion,'first_login_verified':False}).status_code==422
        assert c.post(url,headers=auth,json=completion).status_code==200
        assert c.post(url,headers=auth,json=completion).status_code==200
        assert rows(c,pid)[0]['status']=='enrolled';assert orders(c,path)[0]['delivery_status']=='delivered'
        asyncio.run(m.notify());asyncio.run(m.notify());assert len(messages)==1 and '/course/view.php?id=7' in messages[0]
        # The duplicate status reply is suppressed; a specific support question still works.
        assert not send(c,21,'MI ACCESO')['send']
        recovered=send(c,22,'Olvidé mi contraseña');assert '/login/forgot_password.php' in recovered['reply']
        for n,t in enumerate(['Ok','Voy a pedir comida','Ya está durmiendo'],23):assert not send(c,n,t)['send']

def test_cancel_and_receipt_without_order(manual_config):
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id'];send(c,40,'ACCESO');send(c,41,'DATOS: Ana | Perez | ana@example.test');send(c,42,'CANCELAR');send(c,43,'ACEPTO');asyncio.run(m.process())
        assert rows(c,pid)[0]['status']=='cancelled';assert all(r['status']!='enrolled' for r in rows(c,pid))
        assert not receipt(c,41,image('red'),caption='comprobante')['send'];assert not orders(c,path)

def test_wrong_project_not_enabled_and_closed_default(manual_config):
    with TestClient(app) as c:
        trade,micro=setup(c);assert not send(c,50,'MicroLab Pro')['send'];assert c.get('/api/moodle54/projects/'+trade['id'],headers=KEY).status_code==404
        assert c.get('/api/moodle54/projects/'+micro['id']).status_code==401

def test_international_quote_requires_human(manual_config):
    with TestClient(app) as c:
        _,p,path=ready(c)
        a=send(c,60,'¿Cuánto cuesta MicroLab en dólares?');assert 'S/42' in a['reply'] and 'asesor' in a['reply'] and not a.get('media')
        assert not orders(c,path)

def test_configuration_archives_old_policy(manual_config):
    with TestClient(app) as c:
        trade,micro=setup(c);pid=micro['id'];path='/api/payments41/projects/'+pid
        r=c.post(f'/api/projects/{pid}/knowledge',headers=KEY,json={'title':'Tarifa anterior','body':'MicroLab Pro cuesta S/214.'});assert r.status_code==201
        old=r.json()['id'];c.put(f'/api/projects/{pid}/knowledge/{old}/approve',headers=KEY)
        c.put(path+'/config',headers=KEY,json={'enabled':True,'beneficiary':'CORIVA PERU','image_b64':image(),'vision':False,'confirm':True})
        s=c.get('/api/wa-web/settings',headers=KEY).json();s['auto_reply']=False;c.put('/api/wa-web/settings',headers=KEY,json=s)
        r=c.put('/api/moodle54/projects/'+pid,headers=KEY,json={'enabled':True,'confirmed':True});assert r.status_code==200,r.text
        docs=c.get(f'/api/projects/{pid}/knowledge',headers=KEY).json();assert next(x for x in docs if x['id']==old)['status']=='archived';assert any('S/42' in x['body'] and x['status']=='approved' for x in docs)
