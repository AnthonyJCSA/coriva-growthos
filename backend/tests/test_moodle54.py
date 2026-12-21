"""Isolated SQLite + simulated Moodle/Bridge; never run with production database."""
import asyncio,os
from test_agent41_e2e import sandbox, setup, send, KEY, BRIDGE, PHONE
from test_payments41 import image,receipt
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.main import app
from app.db import SessionLocal
from app import moodle54 as m,payments41 as pay,commerce50 as co
from app.models import Lead
from app.whatsapp_web_models import WebChat
import pytest

@pytest.fixture
def fake_moodle(monkeypatch):
    calls=[]
    async def remote(fn,params):
        calls.append((fn,params))
        if fn.endswith('health'):return {'ready':True,'productionready':True,'branch':'405','courseid':7,'shortname':'ACL-MICROLAB-PRO','contract':'microlab-course7-v1'}
        return {'enrolled':True,'userid':22,'courseid':7,'contract':'microlab-course7-v1'}
    monkeypatch.setattr(m,'remote',remote)
    monkeypatch.setenv('MICROLAB_MOODLE_TOKEN','fake-token')
    monkeypatch.setenv('MICROLAB_MODE','pilot')
    monkeypatch.setenv('MICROLAB_PILOT_PHONE',PHONE.split('@')[0])
    return calls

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
def test_free_no_longer_offered(fake_moodle):
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id']
        a=send(c,1,'MicroLab Free');assert 'S/42' in a['reply'] and 'DATOS:' not in a['reply']
        send(c,2,'DATOS: Ana Maria | Perez Solis | ana@example.test');send(c,3,'ACEPTO')
        asyncio.run(m.process());assert len([x for x in fake_moodle if x[0].endswith('enrol')])==0 and not rows(c,pid) and not orders(c,path)
        assert 'DATOS' in send(c,4,'ACCESO')['reply']

def test_pro_requires_delivered_quote_and_actual_approval(fake_moodle):
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id']
        assert 'DATOS' in send(c,10,'MicroLab Pro')['reply']
        assert not send(c,11,'CONFIRMO PRO 42').get('media');assert not orders(c,path)
        assert 'ACEPTO' in send(c,12,'DATOS: Ana Maria | Perez Solis | ana@example.test')['reply']
        a=send(c,13,'ACEPTO',deliver=False);assert 'S/42' in a['reply']
        assert not send(c,14,'CONFIRMO PRO 42').get('media');assert not orders(c,path)
        assert 'CONFIRMO ACCESO 42' in send(c,15,'PRO')['reply'];a=send(c,16,'CONFIRMO PRO 42');assert 'media' in a,a
        assert len(orders(c,path))==1 and orders(c,path)[0]['amount']=='42'
        assert 'media' in send(c,17,'REENVIAR QR');assert len(orders(c,path))==1
        asyncio.run(m.process());assert len([x for x in fake_moodle if x[0].endswith('enrol')])==0
        assert receipt(c,31,image('blue'),caption='comprobante de prueba')['send']
        assert 'pendiente' in send(c,18,'Todo bien ya lo validaron?')['reply'].lower();assert len([x for x in fake_moodle if x[0].endswith('enrol')])==0
        o=orders(c,path)[0];assert o['status']=='pending_verification'
        with SessionLocal() as db:op,token=co.new_operator(db,pid,'QA','supervisor');db.commit()
        auth={**KEY,'X-Operator-Token':token};d=path+'/orders/'+o['id']+'/decision'
        assert c.post(d,headers=auth,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'QA0001'}).status_code==422
        assert c.post(d,headers=auth,json={'decision':'approve','bank_checked':True,'amount':'42','bank_reference':'QA0001'}).status_code==200
        assert 'pendiente' in send(c,19,'MI ACCESO')['reply'].lower()
        asyncio.run(m.process());asyncio.run(m.process());assert len([x for x in fake_moodle if x[0].endswith('enrol')])==1
        assert rows(c,pid)[0]['status']=='enrolled';assert orders(c,path)[0]['delivery_status']=='delivered'
        assert 'corivape.com/educacioncontinua' in send(c,20,'MI ACCESO')['reply']

def test_cancel_and_receipt_without_order(fake_moodle):
    with TestClient(app) as c:
        _,p,path=ready(c);pid=p['id'];send(c,40,'ACCESO');send(c,41,'DATOS: Ana | Perez | ana@example.test');send(c,42,'CANCELAR');send(c,43,'ACEPTO');asyncio.run(m.process())
        assert rows(c,pid)[0]['status']=='cancelled';assert len([x for x in fake_moodle if x[0].endswith('enrol')])==0
        assert not receipt(c,41,image('red'),caption='comprobante')['send'];assert not orders(c,path)

def test_wrong_project_not_enabled_and_closed_default(fake_moodle):
    with TestClient(app) as c:
        trade,micro=setup(c);assert 'configurando' in send(c,50,'MicroLab Pro')['reply'];assert c.get('/api/moodle54/projects/'+trade['id'],headers=KEY).status_code==404
        assert c.get('/api/moodle54/projects/'+micro['id']).status_code==401

def test_international_quote_requires_human(fake_moodle):
    with TestClient(app) as c:
        _,p,path=ready(c)
        a=send(c,60,'¿Cuánto cuesta en dólares?');assert 'S/42' in a['reply'] and 'asesor' in a['reply'] and not a.get('media')
        assert not orders(c,path)

def test_configuration_archives_old_policy(fake_moodle):
    with TestClient(app) as c:
        trade,micro=setup(c);pid=micro['id'];path='/api/payments41/projects/'+pid
        r=c.post(f'/api/projects/{pid}/knowledge',headers=KEY,json={'title':'Tarifa anterior','body':'MicroLab Pro cuesta S/214.'});assert r.status_code==201
        old=r.json()['id'];c.put(f'/api/projects/{pid}/knowledge/{old}/approve',headers=KEY)
        c.put(path+'/config',headers=KEY,json={'enabled':True,'beneficiary':'CORIVA PERU','image_b64':image(),'vision':False,'confirm':True})
        s=c.get('/api/wa-web/settings',headers=KEY).json();s['auto_reply']=False;c.put('/api/wa-web/settings',headers=KEY,json=s)
        r=c.put('/api/moodle54/projects/'+pid,headers=KEY,json={'enabled':True,'confirmed':True});assert r.status_code==200,r.text
        docs=c.get(f'/api/projects/{pid}/knowledge',headers=KEY).json();assert next(x for x in docs if x['id']==old)['status']=='archived';assert any('S/42' in x['body'] and x['status']=='approved' for x in docs)
