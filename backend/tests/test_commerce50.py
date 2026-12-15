"""Isolated acceptance: never call a real bank, WhatsApp or paid provider."""
import asyncio,base64,io,json
from datetime import date
from decimal import Decimal
import pytest
from PIL import Image,ImageDraw,ImageFont
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_agent41_e2e import sandbox,setup,send,KEY,PHONE
from test_payments41 import config,receipt,operator_headers
from app.main import app
from app.db import SessionLocal
from app.commerce50 import ReceiptFacts,CommercialEvent,Operator,process_receipts,money,unsafe_claim,local_ocr,parse_ocr,apply_facts
from app.payments41 import PaymentOrder,PaymentReceipt

@pytest.mark.parametrize('message',['Ya se ha validado tu comprobante. Estamos preparando tu acceso.','Tu depósito fue confirmado.','Recibirás un correo con el acceso.','Hemos aprobado tu pago.','El acceso está activado.'])
def test_unsafe_claim(message):assert unsafe_claim(message)

@pytest.mark.parametrize('raw,expected',[('214','214.00'),('S/214,50','214.50'),('1,234.56','1234.56'),('1,234',None),('NaN',None),('214.999',None),('-214',None),('214 soles',None)])
def test_money(raw,expected):assert money(raw)==(Decimal(expected) if expected else None)

@pytest.mark.parametrize('provider',['ollama','openai'])
def test_end_to_end_payment_state_authority(monkeypatch,provider):
    calls=[]
    async def llm(*a,**kw):calls.append(1);return 'Ya se ha validado tu comprobante. Estamos preparando tu acceso a MicroLab Pro.'
    monkeypatch.setattr('app.model_hub.chat',llm)
    monkeypatch.setattr('app.commerce50.local_ocr',lambda _: {'tipo':'comprobante','monto':'214','moneda':'PEN','fecha':date.today().isoformat(),'operacion':'QA12345','beneficiario':'CORIVA PERU SAC'})
    with TestClient(app) as c:
        trade,micro=setup(c,provider);pid=micro['id'];path,_=config(c,pid);headers=operator_headers(pid)
        # A malicious model response cannot claim a financial result even before an order.
        r=send(c,200,'MicroLab Free');assert r['reason']=='review_required' and len(calls)==1
        r=send(c,201,'¿Cuánto cuesta MicroLab Pro?');assert r['send'] and 'S/214' in r['reply']
        r=send(c,202,'Sí quiero comprar');assert r['send'] and r.get('media')
        r=receipt(c,203,base64.b64encode(_blank()).decode(),caption='Comprobante de prueba');assert r['send'] and 'todavía no se confirma' in r['reply']
        order=c.get(path+'/orders',headers=KEY).json()[0];oid=order['id'];assert order['status']=='pending_verification';assert order['receipts'][0]['facts']['status']=='queued'
        for i,t in enumerate(['Todo bien ya lo validaron?','¿Ya está?','¿Cuándo recibiré mi acceso?','ya lo revisaron?'],210):
            r=send(c,i,t);assert r['send'] and 'pendiente de verificación' in r['reply'],r
        assert len(calls)==1
        asyncio.run(process_receipts())
        order=c.get(path+'/orders',headers=KEY).json()[0];f=order['receipts'][0]['facts'];assert f['status']=='consistent' and f['difference']=='0.00' and f['amount_match'] and f['beneficiary_match']
        assert order['status']=='pending_verification'
        leads=c.get(f'/api/projects/{pid}/leads',headers=KEY).json();assert leads[0]['payment_status']=='pending_verification' and leads[0]['paid_total']=='0.00'
        d=f'/api/commerce50/projects/{pid}/director';v=c.get(d,headers=KEY).json();assert v['pending_total']=='214.00' and v['approved_total']=='0.00' and v['actions'][0]['kind']=='finance_review'
        decision=path+'/orders/'+oid+'/decision';payload={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'TEST12345'}
        assert c.post(decision,headers=KEY,json=payload).status_code==403
        assert c.post(decision,headers=operator_headers(trade['id']),json=payload).status_code==403
        assert c.post(decision,headers=operator_headers(pid,'delivery'),json=payload).status_code==403
        assert c.post(f'/api/commerce50/projects/{pid}/orders/{oid}/deliver',headers=headers,json={'evidence':'Prueba de entrega'}).status_code==409
        assert c.post(decision,headers=headers,json=payload).status_code==200
        r=send(c,220,'¿Ya lo validaron?');assert r['send'] and 'aprobado' in r['reply'] and 'entrega todavía está pendiente' in r['reply']
        order=c.get(path+'/orders',headers=KEY).json()[0];assert order['verified_by']=='Operador QA' and order['delivery_status']=='pending'
        assert c.get(f'/api/projects/{pid}/leads',headers=KEY).json()[0]['paid_total']=='214.00'
        assert c.get(d,headers=KEY).json()['approved_total']=='214.00'
        assert c.get(f'/api/commerce50/projects/{trade["id"]}/director',headers=KEY).json()['approved_total']=='0.00'
        url=f'/api/commerce50/projects/{pid}/orders/{oid}/deliver';assert c.post(url,headers=operator_headers(pid,'finance'),json={'evidence':'QA entrega'}).status_code==403
        assert c.post(url,headers=headers,json={'evidence':'Entrega manual QA sin validez real'}).status_code==200
        assert c.post(url,headers=headers,json={'evidence':'No repetir'}).status_code==409
        r=send(c,221,'¿Ya entregaron mi acceso?');assert r['send'] and 'entrega figura como completada' in r['reply']
        assert c.get(d,headers=KEY).json()['delivery_pending']==0
        assert not send(c,222,'Quiero comprar, envíame el QR')['send'] or len(c.get(path+'/orders',headers=KEY).json())==1
        assert len(calls)==1

def _blank():
    b=io.BytesIO();Image.new('RGB',(64,64),'white').save(b,'PNG');return b.getvalue()

def test_actual_local_ocr_on_synthetic_receipt():
    import shutil
    if not shutil.which('tesseract'):pytest.skip('OCR binary not installed')
    # Purely synthetic; never use a real payment receipt or a real bank reference.
    im=Image.new('RGB',(1100,650),'white');draw=ImageDraw.Draw(im)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',46)
    for i,line in enumerate(['COMPROBANTE DE PRUEBA','Monto: S/ 214.00','Fecha: '+date.today().strftime('%d/%m/%Y'),'Operacion: TEST98765','Beneficiario: CORIVA PERU']):draw.text((40,45+100*i),line,font=font,fill='black')
    b=io.BytesIO();im.save(b,'PNG');result=local_ocr(b.getvalue());assert money(result['monto'])==Decimal('214.00'),result;assert result['moneda']=='PEN' and result['operacion']=='test98765' and result['beneficiario']=='coriva peru',result

def test_inconsistent_and_unknown():
    f=ReceiptFacts(receipt_id='qa',expected_amount=Decimal('214.00'),expected_beneficiary='CORIVA PERU')
    apply_facts(f,{'tipo':'comprobante','monto':'200','moneda':'PEN','fecha':'99/99/2026','operacion':'TEST123','beneficiario':'Otro'},True,'ocr','test')
    assert f.status=='observed' and f.difference==Decimal('-14.00') and f.amount_match is False and f.beneficiary_match is False and f.transaction_date is None and f.duplicate
    apply_facts(f,{'tipo':'no_claro'},False);assert f.extracted_amount is None and f.difference is None and f.amount_match is None


def test_notification_only_after_approval_and_no_duplicate(monkeypatch):
    sent=[]
    async def fake_bridge(method,path,**kw):sent.append(kw['json']);return {'external_id':'qa-notification'}
    monkeypatch.setattr('app.whatsapp_web_api.bridge_request',fake_bridge)
    from app.commerce50 import process_notifications
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];path,_=config(c,pid);headers=operator_headers(pid)
        assert send(c,700,'Quiero comprar MicroLab Pro, QR')['send'];receipt(c,701,base64.b64encode(_blank()).decode(),caption='Comprobante de prueba')
        asyncio.run(process_notifications());assert not sent
        oid=c.get(path+'/orders',headers=KEY).json()[0]['id']
        assert c.post(path+'/orders/'+oid+'/decision',headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'QA7000'}).status_code==200
        asyncio.run(process_notifications());asyncio.run(process_notifications());assert len(sent)==1 and sent[0]['chat_id']==PHONE and 'ha confirmado el pago' in sent[0]['text'] and 'todavía no se ha confirmado el acceso' in sent[0]['text']
        v=c.get(f'/api/commerce50/projects/{pid}/director',headers=KEY).json();assert any(e['kind']=='notification.payment_approved' and e['state']=='done' for e in v['events']);assert any(e['kind']=='payment.qr_sent' for e in v['events'])

def test_notification_respects_pause(monkeypatch):
    async def fail(*a,**k):raise AssertionError('no send while paused')
    monkeypatch.setattr('app.whatsapp_web_api.bridge_request',fail)
    from app.commerce50 import process_notifications
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];path,_=config(c,pid);headers=operator_headers(pid)
        send(c,710,'Quiero comprar MicroLab Pro, QR');receipt(c,711,base64.b64encode(_blank()).decode(),caption='Comprobante QA')
        oid=c.get(path+'/orders',headers=KEY).json()[0]['id'];data=c.get('/api/wa-web/settings',headers=KEY).json();data['auto_reply']=False;c.put('/api/wa-web/settings',headers=KEY,json=data)
        assert c.post(path+'/orders/'+oid+'/decision',headers=headers,json={'decision':'approve','bank_checked':True,'amount':'214','bank_reference':'QA7100'}).status_code==200
        asyncio.run(process_notifications());v=c.get(f'/api/commerce50/projects/{pid}/director',headers=KEY).json();assert any(e['kind']=='notification.payment_approved' and e['state']=='blocked' for e in v['events'])

def test_director_scope_and_plan_no_side_effects(monkeypatch):
    async def llm(messages,provider,model,**kw):
        raw=json.dumps(messages);assert 'TRADE_SECRET' not in raw and 'bank_reference' not in raw and 'lead_id' not in raw
        return 'Revisa las tareas pendientes, sin aprobar operaciones.'
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        trade,micro=setup(c,'ollama');pid=micro['id'];path,_=config(c,pid);send(c,720,'Quiero comprar MicroLab Pro, QR')
        r=c.post(f'/api/commerce50/projects/{pid}/director/run',headers=KEY,json={'objective':'Revisar prioridades','use_ai':True});assert r.status_code==200,r.text;assert r.json()['provider']=='ollama' and r.json()['executed_external_actions']==0
        assert len(c.get(f'/api/commerce50/projects/{pid}/director/runs',headers=KEY).json())==1
        assert c.get(f'/api/commerce50/projects/{trade["id"]}/director/runs',headers=KEY).json()==[]
        assert c.get(path+'/orders',headers=KEY).json()[0]['status']=='awaiting_payment'
        lead=c.get(f'/api/projects/{pid}/leads',headers=KEY).json()[0];assert c.get(f'/api/commerce50/projects/{trade["id"]}/leads/{lead["id"]}',headers=KEY).status_code==404

def test_legacy_migration_preserves_record_and_no_external_analysis(monkeypatch):
    from app.migration50 import migrate
    from app.commerce50 import SchemaRelease,ReceiptFacts,CommercialEvent
    async def no_vision(*a,**kw):raise AssertionError('historical receipt must not be sent externally')
    monkeypatch.setattr('app.payments41.analyze',no_vision)
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];path,_=config(c,pid,True);send(c,730,'Quiero comprar MicroLab Pro, QR');receipt(c,731,base64.b64encode(_blank()).decode(),caption='Comprobante QA')
        with SessionLocal() as db:
            r=db.scalar(select(PaymentReceipt));rid=r.id;r.analysis='LEGACY_DATA';db.delete(db.get(ReceiptFacts,rid));db.delete(db.scalar(select(CommercialEvent).where(CommercialEvent.kind=='receipt.received')));db.delete(db.get(SchemaRelease,'005_commerce50'));db.commit();migrate(db);migrate(db);f=db.get(ReceiptFacts,rid);assert f.legacy_analysis=='LEGACY_DATA' and f.external_allowed is False;assert db.get(PaymentReceipt,rid).image==_blank()
        asyncio.run(process_receipts());assert c.get(path+'/orders',headers=KEY).json()[0]['status']=='pending_verification'
