"""E2E simulated payment. No actual WhatsApp delivery or financial transaction."""
import base64, io, asyncio
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_agent41_e2e import sandbox, setup, send, KEY, BRIDGE, PHONE
from app.main import app
from app.db import SessionLocal
from app.payments41 import PaymentOrder, PaymentReceipt
from app.commerce50 import new_operator,process_receipts
from app.whatsapp_web_models import WebChat


def image(color='white'):
    b=io.BytesIO();Image.new('RGB',(64,64),color).save(b,'PNG');return base64.b64encode(b.getvalue()).decode()

def config(c,pid,vision=False):
    path=f'/api/payments41/projects/{pid}'
    payload={'enabled':True,'beneficiary':'CORIVA PERU','image_b64':image(),'vision':vision,'confirm':True}
    assert c.put(path+'/config',headers=KEY,json={**payload,'confirm':False}).status_code==422
    r=c.put(path+'/config',headers=KEY,json=payload);assert r.status_code==200,r.text
    assert c.get(path+'/qr',headers=KEY).content==base64.b64decode(payload['image_b64'])
    return path,payload

def receipt(c,n,encoded,phone=PHONE,caption=''):
    r=c.post('/api/wa-web/inbound',headers=BRIDGE,json={'event_id':f'payment-proof-{n}','chat_id':phone,'phone':phone.split('@')[0],'name':'Cliente QA','body':caption,'kind':'media','media_b64':encoded});assert r.status_code==200,r.text
    return r.json()

def operator_headers(pid,role="supervisor"):
    with SessionLocal() as db:
        o,token=new_operator(db,pid,"Operador QA",role);db.commit()
    return {**KEY,"X-Operator-Token":token}

def test_qr_proof_manual_approval(monkeypatch):
    calls=[]
    async def vision(raw,mime):calls.append(mime);return '{"tipo":"comprobante","monto":"214"}'
    monkeypatch.setattr('app.payments41.analyze',vision)
    with TestClient(app) as c:
        trade,micro=setup(c);pid=micro['id'];path,payload=config(c,pid,True);headers=operator_headers(pid)
        assert c.get(path+'/orders').status_code==401
        a=send(c,101,'Quiero comprar MicroLab Pro, tienen QR?');assert a['send'],a
        assert a['media']['data']==payload['image_b64'] and 'S/214' in a['reply']
        orders=c.get(path+'/orders',headers=KEY).json();assert len(orders)==1 and orders[0]['status']=='awaiting_payment'
        oid=orders[0]['id'];dec=path+'/orders/'+oid+'/decision'
        assert c.post(dec,headers=KEY,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'BANK1234'}).status_code==403
        assert c.post(dec,headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'BANK1234'}).status_code==409
        a=receipt(c,1,image('blue'));assert a['send'],a
        assert calls==[];assert 'todavía no se confirma' in a['reply']
        asyncio.run(process_receipts());assert calls==['image/png']
        assert receipt(c,1,image('blue'))['reason']=='duplicate'
        receipt(c,2,image('blue'));asyncio.run(process_receipts());assert len(calls)==1
        order=c.get(path+'/orders',headers=KEY).json()[0];assert order['status']=='pending_verification' and len(order['receipts'])==1
        rid=order['receipts'][0]['id'];assert c.get(path+'/receipts/'+rid,headers=KEY).content==base64.b64decode(image('blue'))
        assert c.get(f'/api/payments41/projects/{trade["id"]}/receipts/{rid}',headers=KEY).status_code==404
        assert c.post(dec,headers=headers,json={'decision':'approve','amount':'214','bank_reference':'BANK1234'}).status_code==422
        assert c.post(dec,headers=headers,json={'decision':'approve','bank_checked':True,'amount':'200','bank_reference':'BANK1234'}).status_code==422
        ok=c.post(dec,headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'BANK1234'});assert ok.status_code==200,ok.text
        assert ok.json()=={'status':'approved','delivery_automatic':False}
        assert c.post(dec,headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'BANK1234'}).status_code==409
        assert c.get(path+'/orders',headers=KEY).json()[0]['status']=='approved'
        # Same bank operation cannot be approved for another order.
        other='51999000112@c.us';send(c,102,'Quiero comprar MicroLab Pro',other);receipt(c,3,image('red'),other)
        other_order=next(o for o in c.get(path+'/orders',headers=KEY).json() if o['id']!=oid)
        assert c.post(path+'/orders/'+other_order['id']+'/decision',headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'BANK-1234'}).status_code==409

def test_pause_invalid_image_and_text_report(monkeypatch):
    async def fail(*args):raise AssertionError('Vision must be disabled')
    monkeypatch.setattr('app.payments41.analyze',fail)
    with TestClient(app) as c:
        _,micro=setup(c);path,_=config(c,micro['id']);headers=operator_headers(micro['id'])
        assert not receipt(c,10,image())['send'];assert not c.get(path+'/orders',headers=KEY).json()
        send(c,111,'Quiero comprar MicroLab Pro, envíame QR')
        assert not receipt(c,11,'not-an-image')['send']
        assert c.get(path+'/orders',headers=KEY).json()[0]['status']=='awaiting_payment'
        cfg=c.get('/api/wa-web/settings',headers=KEY).json();cfg['auto_reply']=False
        assert c.put('/api/wa-web/settings',headers=KEY,json=cfg).status_code==200
        assert not receipt(c,12,image('black'))['send']
        order=c.get(path+'/orders',headers=KEY).json()[0];assert order['status']=='pending_verification' and len(order['receipts'])==1
        assert c.post(path+'/orders/'+order['id']+'/decision',headers=headers,json={'decision':'reject','note':'Sin abono en banco'}).status_code==200
        # Report by text goes to the queue without any automated confirmation.
        send(c,112,'Ya realice el pago')
        assert any(o['status']=='pending_verification' for o in c.get(path+'/orders',headers=KEY).json())
