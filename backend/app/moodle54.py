"""MicroLab enrollment. Single paid offer, no generative financial or identity decisions."""
from __future__ import annotations
import os, re, hashlib, base64, unicodedata, json
from datetime import timedelta
from decimal import Decimal
import httpx
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from sqlalchemy import String, DateTime, Boolean, ForeignKey, UniqueConstraint, select, update
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, session, SessionLocal
from .models import Lead, Audit, uid, utcnow
from .project_models import GrowthProject
from .v3_models import V3Product
from .v3_api import auth
from . import payments41 as pay, commerce50 as co
from .whatsapp_web_models import WebMessage, WebChat
from . import moodle55_contract as contract
from . import moodle55_diagnostics as diag
VERSION='5.5.0-rc1'
PRICE='42'
CAMPUS='https://corivape.com/educacioncontinua'
PRIVACY='https://anthonyjclaude.com/politica-de-privacidad.html'
class CampusConfig(Base):
    __tablename__='growth_campus54'
    project_id:Mapped[str]=mapped_column(ForeignKey('growth_projects.id'),primary_key=True)
    enabled:Mapped[bool]=mapped_column(Boolean,default=False)
class Enrollment(Base):
    __tablename__='growth_enrollments54'
    __table_args__=(UniqueConstraint('project_id','lead_id','plan',name='uq_campus54_plan'),)
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(ForeignKey('growth_projects.id'),index=True)
    lead_id:Mapped[str]=mapped_column(ForeignKey('leads.id'),index=True)
    chat_id:Mapped[str]=mapped_column(String(160))
    plan:Mapped[str]=mapped_column(String(4))
    status:Mapped[str]=mapped_column(String(32),default='collecting')
    first:Mapped[str]=mapped_column(String(100),default='')
    last:Mapped[str]=mapped_column(String(100),default='')
    email:Mapped[str]=mapped_column(String(240),default='')
    consent_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)
    quote_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)
    quote_hash:Mapped[str]=mapped_column(String(64),default='')
    quote_message_id:Mapped[str]=mapped_column(String(32),default='')
    order_id:Mapped[str|None]=mapped_column(ForeignKey('growth_payment_orders.id'),unique=True,nullable=True)
    moodle_user_id:Mapped[str]=mapped_column(String(30),default='')
    course_id:Mapped[str]=mapped_column(String(30),default='')
    error:Mapped[str]=mapped_column(String(100),default='')
    updated_at:Mapped[object]=mapped_column(DateTime,default=utcnow,onupdate=utcnow)
    lease_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)
    completed_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)

def is_project(db,p):
    v=db.get(V3Product,p.product_id) if p else None
    return bool(v and 'microlab' in v.name.casefold())
def credential_binding():
    token=os.getenv('MICROLAB_MOODLE_TOKEN','').strip()
    mode=os.getenv('MICROLAB_MODE','pilot')
    phone=os.getenv('MICROLAB_PILOT_PHONE','') if mode=='pilot' else ''
    if not token or mode not in ('pilot','live'):return ''
    return hashlib.sha256((token+'|'+mode+'|'+phone+'|'+contract.CONTRACT).encode()).hexdigest()
def enabled(db,p):
    cfg=db.get(CampusConfig,p.id) if p else None
    if not cfg or not cfg.enabled or p.status!='active':return False
    try:configured=json.loads(p.settings_json or '{}').get('microlab55_binding','')
    except (ValueError,TypeError,AttributeError):return False
    return bool(configured and credential_binding() and configured==credential_binding())
def active(db,p,c):
    if not p or not c.lead_id:return None
    return db.scalar(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.chat_id==c.chat_id).order_by(Enrollment.updated_at.desc(),Enrollment.id.desc()).limit(1))
def binding(cfg):
    return hashlib.sha256(cfg.qr+cfg.beneficiary.encode()+PRICE.encode()).hexdigest() if cfg and cfg.enabled and cfg.qr and cfg.beneficiary and not cfg.vision else ''
def pilot_allowed(db,c):
    from .agent41 import physical_id
    return contract.chat_allowed(physical_id(db,c.chat_id),os.environ)
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)).strip()
MENU='MicroLab: acceso completo a la comunidad y todos los materiales y recursos publicados por un único pago de S/42, sin mensualidades. Escribe ACCESO para matricularte. Si pagas desde otro país, consulta con un asesor el equivalente en dólares y el medio autorizado.'
DATA='Para matricularte, envía DATOS: nombres | apellidos | correo electrónico. Usaremos estos datos para crear tu acceso al campus. No envíes contraseñas ni DNI. Política: '+PRIVACY
CONSENT='Lee nuestra política de privacidad: '+PRIVACY+' . Si autorizas usar tus datos para gestionar tu matrícula, responde ACEPTO. Si no, responde CANCELAR.'
def quote(e,cfg):
    e.status='quoted';e.quote_at=utcnow();e.quote_hash=binding(cfg);e.quote_message_id=''
    return {'text':'MicroLab: acceso completo por un único pago de S/42. Incluye comunidad y recursos publicados. Para solicitar el QR responde CONFIRMO ACCESO 42. La cotización vence en diez minutos.','quote':e}
def status_text(e,db):
    if not e:return MENU
    if e.status=='enrolled' and e.course_id!=str(contract.COURSE_ID):return 'El registro de acceso anterior requiere revisión por el equipo. No realices un nuevo pago.'
    if e.status=='enrolled':return 'Tu matrícula está registrada. Ingresa a '+CAMPUS+'/login/index.php . Para establecer tu contraseña usa ¿Olvidó su contraseña? con tu correo registrado. No compartas contraseñas aquí.'
    if e.status in ('queued','running'):return 'Tu matrícula está en procesamiento. Aún no se ha confirmado el acceso. Escribe MI ACCESO para consultar el estado.'
    if e.status=='failed':return 'La matrícula requiere revisión del equipo. Aún no se ha confirmado el acceso.'
    if e.order_id:
        o=db.get(pay.PaymentOrder,e.order_id)
        if o and o.status=='approved':return 'El pago está aprobado. Tu matrícula aún está pendiente de confirmación.'
        if o and o.status=='pending_verification':return 'Recibimos tu reporte o comprobante. El pago sigue pendiente de verificación bancaria.'
        if o and o.status=='rejected':return 'El pago no fue aprobado. Un asesor debe revisar tu caso.'
        if o and o.status=='awaiting_payment':return 'El pedido sigue pendiente de pago. Escribe REENVIAR QR si necesitas el código autorizado.'
    if e.status=='consent':return CONSENT
    if e.status=='collecting':return DATA
    return MENU

def cancel_unfinished(db,c,p):
    for e in db.scalars(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.chat_id==c.chat_id)):
        if not e.order_id and e.status in ('collecting','consent','quoted','queued'):
            e.status='cancelled';e.first=e.last=e.email='';e.consent_at=None;e.quote_message_id=''

def legacy_paid(db,c,p):
    return db.scalar(select(pay.PaymentOrder.id).where(pay.PaymentOrder.project_id==p.id,pay.PaymentOrder.lead_id==c.lead_id,pay.PaymentOrder.chat_id==c.chat_id,pay.PaymentOrder.status=='approved',~pay.PaymentOrder.id.in_(select(Enrollment.order_id).where(Enrollment.order_id.is_not(None)))).limit(1))

def turn(db,c,p,text):
    if not pilot_allowed(db,c):return {'text':'Un asesor revisará tu solicitud.'}
    if not enabled(db,p):return {'text':'Estamos configurando MicroLab en el campus de CORIVA. Un asesor puede ayudarte con la matrícula.'}
    if not c.lead_id:return {'text':MENU}
    t=norm(text);e=active(db,p,c);cfg=pay.config_for(db,p)
    def say(s):return {'text':s}
    # Keep legacy Pro commands for old links; no new free enrollments.
    choice='pro' if t in {'acceso','microlab','acceso completo','quiero acceso','quiero acceder','quiero matricularme','quiero inscribirme','pro','microlab pro','quiero pro','quiero microlab pro','quiero comprar','quiero adquirir microlab pro','plan pro','matricularme pro'} else None
    if not choice and re.search(r'\b(?:quiero|deseo|me interesa|quisiera)\b.{0,45}\b(?:matricularme|inscribirme|adquirir|comprar|acceder|entrar)\b',t) and not re.search(r'\b(?:free|gratis|gratuito)\b',t):choice='pro'
    if re.search(r'\b(?:no quiero|no deseo|no acepto|no autorizo|no me interesa|no quisiera)\b',t) or t=='cancelar':
        if e and not e.order_id and e.status in ('collecting','consent','quoted'):e.status='cancelled';e.first=e.last=e.email='';e.consent_at=None;e.quote_message_id=''
        return say('No se iniciará una nueva matrícula ni un pago. Si tienes un pedido existente, solicita revisión a un asesor.')
    if re.search(r'\b(?:free|gratis|gratuito|gratuita)\b',t):
        if e and e.plan=='free' and e.status=='enrolled':return say(status_text(e,db))
        return say(MENU)
    if re.search(r'\b(?:usd|dolar|dolares|internacional|otro pais)\b',t):return say('El precio es S/42 en un único pago. Un asesor debe confirmar el equivalente en dólares y el medio de pago autorizado antes de transferir. No realices un pago aún.')
    if e and e.plan=='free' and e.status!='enrolled' and not choice:return say(MENU)
    if choice:
        if choice=='pro' and legacy_paid(db,c,p):return say('Tienes un pago anterior registrado. Un asesor debe revisar tu derecho de acceso; no realices otro pago.')
        if e and e.order_id and e.plan!=choice and e.status!='enrolled':return say(status_text(e,db))
        target=db.scalar(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.plan==choice))
        if target and target.chat_id!=c.chat_id:return say('Un asesor debe verificar la identidad antes de continuar.')
        if not target:
            target=Enrollment(project_id=p.id,lead_id=c.lead_id,chat_id=c.chat_id,plan=choice,status='collecting');db.add(target);db.flush()
        if target.status=='cancelled':target.status='collecting'
        target.updated_at=utcnow();e=target
        if e.status=='quoted' and not e.order_id:return quote(e,cfg) if binding(cfg) else say('El medio de pago no está disponible; no transfieras todavía.')
        return say(status_text(e,db))
    if t.startswith('datos:'):
        if not e or e.status not in ('collecting','consent'):return say('Escribe ACCESO antes de enviar tus datos.')
        fields=[x.strip() for x in text.split(':',1)[1].split('|')]
        def name_ok(s):return 1<=len(s)<=100 and all(x.isalpha() or x in " -'’" for x in s)
        if len(fields)!=3 or not name_ok(fields[0]) or not name_ok(fields[1]) or len(fields[2])>240 or not re.fullmatch(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',fields[2]):return say('No pude validar el formato. '+DATA)
        other=db.scalar(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.status=='enrolled',Enrollment.plan!=e.plan))
        if other and other.email!=fields[2].lower():return say('Usa el correo de tu cuenta existente. Si necesitas cambiarlo, un asesor debe verificar tu identidad.')
        e.first,e.last,e.email=fields[0],fields[1],fields[2].lower();e.status='consent';return say(CONSENT)
    if t in ('acepto','si acepto','acepto la politica de privacidad'):
        if not e or e.status!='consent' or not e.email:return say(status_text(e,db))
        e.consent_at=utcnow();lead=db.get(Lead,c.lead_id);lead.name=e.first+' '+e.last;lead.email=e.email;lead.privacy_accepted=True
        if e.plan!='pro':return say(MENU)
        if not binding(cfg):e.status='consent';return say('El QR no está disponible. No realices ningún pago; solicita ayuda a un asesor.')
        return quote(e,cfg)
    if t in ('confirmo acceso 42','confirmo pro 42','confirmo acceso s/42'):
        if not e or e.plan!='pro' or not e.consent_at:return say('Escribe ACCESO y completa tus datos antes de solicitar el QR.')
        if e.order_id:return say(status_text(e,db))
        sent=db.get(WebMessage,e.quote_message_id) if e.quote_message_id else None
        if e.status!='quoted' or not e.quote_at or utcnow()-e.quote_at>timedelta(minutes=10) or not sent or sent.state!='auto_sent' or not binding(cfg) or e.quote_hash!=binding(cfg):return say('La cotización no está vigente o no se confirmó su envío. Escribe ACCESO para generar otra.')
        if legacy_paid(db,c,p):return say('Hay un pago anterior aprobado; un asesor debe revisar tu acceso antes de un nuevo cobro.')
        old,_=pay.current_order(db,c,p)
        if old:return say('Existe un pedido anterior sin resolver. Un asesor debe revisarlo antes de solicitar otro pago.')
        o=pay.ensure_order(db,c,p,PRICE);e.order_id=o.id;e.status='awaiting_payment';co.event(db,p.id,'payment.qr_requested',o.id)
        return qr(o,cfg)
    if t=='reenviar qr':
        o=db.get(pay.PaymentOrder,e.order_id) if e and e.order_id else None
        if not o or o.status!='awaiting_payment' or Decimal(o.amount)!=Decimal(PRICE) or not binding(cfg) or e.quote_hash!=binding(cfg):return say(status_text(e,db))
        return qr(o,cfg)
    if re.search(r'\b(?:ya pague|realice el pago|hice el pago|envie el comprobante)\b',t) and e and e.order_id:
        o=db.get(pay.PaymentOrder,e.order_id)
        if o and o.status=='awaiting_payment':o.status='pending_verification';co.event(db,p.id,'payment.reported',o.id)
        return say(status_text(e,db))
    if e and (t in ('mi acceso','estado','mi pago') or co.status_question(text)):return say(status_text(e,db))
    if e and e.status in ('collecting','consent'):return say(status_text(e,db))
    if e and e.status in ('awaiting_payment','queued','running','failed'):return say(status_text(e,db))
    if re.search(r'\b(?:precio|cuanto cuesta|cuanto vale|costo|diferencia|incluye|beneficios)\b',t):return say(MENU)
    if re.search(r'\b(?:asesor|soporte|ayuda)\b',t):return say('Un asesor puede revisar tu consulta. Para matrícula escribe ACCESO; para una matrícula registrada, MI ACCESO.')
    return say(MENU)

def qr(o,cfg):return {'text':'Paga S/42 con el QR autorizado de '+cfg.beneficiary+'. Verifica el beneficiario antes de pagar. Envía el comprobante; CORIVA comprobará el abono antes de matricularte.','media':{'mime':cfg.mime,'data':base64.b64encode(cfg.qr).decode()},'order_id':o.id}
def image_allowed(db,c,p):
    e=active(db,p,c)
    o=db.get(pay.PaymentOrder,e.order_id) if e and e.order_id else None
    return bool(pilot_allowed(db,c) and enabled(db,p) and o and o.status in ('awaiting_payment','pending_verification') and Decimal(o.amount)==Decimal(PRICE) and o.chat_id==c.chat_id)
def username(e):return 'coriva_'+hashlib.sha256((e.project_id+'|'+e.lead_id).encode()).hexdigest()[:40]
async def remote(function,params):
    return await diag.call(CAMPUS,os.getenv('MICROLAB_MOODLE_TOKEN','').strip(),function,params)

async def purchase_ready(text):
    if norm(text) not in ('confirmo acceso 42','confirmo pro 42','confirmo acceso s/42','reenviar qr'):return True
    try:result=await remote('local_microlabbridge_health',{})
    except Exception:return False
    return bool(contract.health_ok(result) and (os.getenv('MICROLAB_MODE','pilot')!='live' or result.get('productionready') is True))

def eligible(db,e):
    p=db.get(GrowthProject,e.project_id)
    if not enabled(db,p) or not e.consent_at or not e.email or not e.first or not e.last:return False
    c=db.scalar(select(WebChat).where(WebChat.chat_id==e.chat_id,WebChat.lead_id==e.lead_id,WebChat.product_id==p.product_id))
    if not c or c.opted_out or not pilot_allowed(db,c):return False
    from .agent41 import globally_opted_out
    if globally_opted_out(db,c.chat_id):return False
    if e.plan!='pro':return False
    o=db.get(pay.PaymentOrder,e.order_id) if e.order_id else None
    d=db.get(co.OrderDecision,o.id) if o else None
    return bool(e.plan=='pro' and o and o.project_id==p.id and o.product_id==p.product_id and o.lead_id==e.lead_id and o.chat_id==e.chat_id and contract.bank_verified(o,d))

async def process(limit=4):
    with SessionLocal() as db:
        db.execute(update(Enrollment).where(Enrollment.status=='running',Enrollment.lease_at<utcnow()-timedelta(minutes=5)).values(status='failed',error='worker_interrupted'));db.commit()
        ids=list(db.scalars(select(Enrollment.id).where(Enrollment.plan=='pro', (Enrollment.status=='queued') | ((Enrollment.status=='awaiting_payment') & Enrollment.order_id.in_(select(pay.PaymentOrder.id).where(pay.PaymentOrder.status=='approved')))).order_by(Enrollment.updated_at).limit(200)))
    count=0
    for eid in ids:
        if count>=limit:return
        with SessionLocal() as db:
            e=db.get(Enrollment,eid)
            if not eligible(db,e):continue
            status=e.status
            if db.execute(update(Enrollment).where(Enrollment.id==eid,Enrollment.status==status).values(status='running',lease_at=utcnow(),error='')).rowcount!=1:db.rollback();continue
            params={'externalid':username(e),'firstname':e.first,'lastname':e.last,'email':e.email,'plan':e.plan,'mode':os.getenv('MICROLAB_MODE','pilot')};db.commit();count+=1
        try:
            result=await remote('local_microlabbridge_enrol',params)
            if not contract.enrollment_ok(result):raise RuntimeError('enrollment_not_verified')
        except Exception as err:
            with SessionLocal() as db:
                e=db.get(Enrollment,eid);e.status='failed';e.error=err.code if isinstance(err,diag.CampusRemoteError) else str(err) if isinstance(err,RuntimeError) and str(err) in ('token_missing','moodle_rejected','enrollment_not_verified','identity_review','course_not_ready') else type(err).__name__;db.commit()
            continue
        with SessionLocal() as db:
            e=db.get(Enrollment,eid);e.status='enrolled';e.moodle_user_id=str(result['userid']);e.course_id=str(result['courseid']);e.completed_at=utcnow();e.error=''
            if e.order_id:
                f=db.get(co.Fulfillment,e.order_id)
                if f and f.status=='pending':f.status='delivered';f.completed_at=utcnow();f.evidence='Moodle matrícula verificada; usuario '+e.moodle_user_id+' curso '+e.course_id;co.event(db,e.project_id,'delivery.completed',e.order_id)
            co.event(db,e.project_id,'moodle.enrolled',e.id);co.event(db,e.project_id,'notification.moodle_enrolled',e.id,queued=True);db.commit()

async def notify(limit=4):
    from .whatsapp_web_api import conf,permitted,bridge_request
    from .agent41 import physical_id,contact_lock,routes
    with SessionLocal() as db:
        db.execute(update(co.CommercialEvent).where(co.CommercialEvent.kind=='notification.moodle_enrolled',co.CommercialEvent.state=='running',co.CommercialEvent.lease_at<utcnow()-timedelta(minutes=5)).values(state='uncertain',error='worker_interrupted'));db.commit()
    for _ in range(limit):
        with SessionLocal() as db:
            ev=db.scalar(select(co.CommercialEvent).where(co.CommercialEvent.kind=='notification.moodle_enrolled',co.CommercialEvent.state=='queued').order_by(co.CommercialEvent.created_at).limit(1))
            if not ev:return
            e=db.get(Enrollment,ev.subject_id);p=db.get(GrowthProject,e.project_id) if e else None
            c=db.scalar(select(WebChat).where(WebChat.chat_id==e.chat_id,WebChat.lead_id==e.lead_id,WebChat.product_id==p.product_id)) if e and p else None
            if not e or not c or e.project_id!=ev.project_id or e.status!='enrolled' or e.course_id!=str(contract.COURSE_ID) or not enabled(db,p):ev.state='blocked';ev.error='enrollment_or_chat_invalid';db.commit();continue
            eid=ev.id;address=physical_id(db,c.chat_id);cid=c.id
        async with contact_lock(address):
            with SessionLocal() as db:
                ev=db.get(co.CommercialEvent,eid);e=db.get(Enrollment,ev.subject_id);c=db.get(WebChat,cid);p=db.get(GrowthProject,e.project_id)
                if ev.state!='queued':continue
                ok,reason=permitted(c,conf(db),db,utcnow(),transactional=True);rr=routes(db,address)
                if not ok or not enabled(db,p) or e.status!='enrolled' or e.course_id!=str(contract.COURSE_ID) or not pilot_allowed(db,c) or not c.last_inbound_at or utcnow()-c.last_inbound_at>timedelta(hours=24) or (rr and rr[0].logical_id!=c.chat_id):ev.state='blocked';ev.error=reason if not ok else 'window_or_project';db.commit();continue
                if db.execute(update(co.CommercialEvent).where(co.CommercialEvent.id==eid,co.CommercialEvent.state=='queued').values(state='running',attempts=1,lease_at=utcnow())).rowcount!=1:db.rollback();continue
                msg=status_text(e,db);m=WebMessage(chat_id=c.chat_id,direction='out',body=msg,state='auto_pending',related_id='campus-enrolled:'+e.id);db.add(m);db.flush();mid=m.id;c.last_reply_at=utcnow();db.commit()
            try:
                r=await bridge_request('POST','/send',json={'chat_id':address,'text':msg,'message_id':mid})
                with SessionLocal() as db:
                    ev=db.get(co.CommercialEvent,eid);m=db.get(WebMessage,mid);ev.state='done';m.state='auto_sent';m.external_id=r.get('external_id') or None;db.commit()
            except Exception as ex:
                with SessionLocal() as db:
                    ev=db.get(co.CommercialEvent,eid);m=db.get(WebMessage,mid);ev.state='uncertain';ev.error=type(ex).__name__;m.state='auto_failed';m.error='Consultar estado desde el chat';db.commit()

router=APIRouter(prefix='/api/moodle54',dependencies=[Depends(auth)])
def dep():yield from session()
def project(db,pid):
    p=db.get(GrowthProject,pid)
    if not is_project(db,p):raise HTTPException(404,'Selecciona MicroLab')
    return p
@router.get('/version')
def version():return {'version':VERSION,'plans':['pro'],'price_pen':42,'course_id':contract.COURSE_ID,'contract':contract.CONTRACT}
def row_view(db,e):
    lead=db.get(Lead,e.lead_id);o=db.get(pay.PaymentOrder,e.order_id) if e.order_id else None
    return {'id':e.id,'lead_id':e.lead_id,'customer':lead.name if lead else '', 'plan':e.plan,'external_member_key':username(e) if e.status=='failed' and e.error=='identity_review' else '', 'status':e.status,'payment_status':o.status if o else ('not_required' if e.plan=='free' else 'no_order'),'order_id':e.order_id,'error':e.error,'moodle_user_id':e.moodle_user_id,'course_id':e.course_id}

@router.get('/projects/{pid}')
def dashboard(pid:str,db=Depends(dep)):
    p=project(db,pid);return {'enabled':enabled(db,p),'token_configured':bool(os.getenv('MICROLAB_MOODLE_TOKEN')),'campus':CAMPUS,'course_id':contract.COURSE_ID,'mode':os.getenv('MICROLAB_MODE','pilot'),'pilot_configured':bool(re.fullmatch(r'[1-9][0-9]{7,14}',os.getenv('MICROLAB_PILOT_PHONE',''))),'qr_ready':bool(binding(pay.config_for(db,p))),'rows':[row_view(db,e) for e in db.scalars(select(Enrollment).where(Enrollment.project_id==pid).order_by(Enrollment.updated_at.desc()).limit(500))]}
class Enable(BaseModel):
    enabled:bool=False
    confirmed:bool=False
@router.get('/projects/{pid}/health')
async def health_check(pid:str,db=Depends(dep)):
    project(db,pid)
    try: result=await remote('local_microlabbridge_health',{})
    except Exception as err: raise HTTPException(502,diag.describe_error(err)) from None
    return {'ready':contract.health_ok(result),'production_ready':contract.health_ok(result) and result.get('productionready') is True,'course_id':contract.COURSE_ID,'branch':result.get('branch',''),'mode':os.getenv('MICROLAB_MODE','pilot')}
@router.put('/projects/{pid}')
async def configure(pid:str,v:Enable,db=Depends(dep)):
    p=project(db,pid)
    if v.enabled:
        from .whatsapp_web_api import conf
        if conf(db)['auto_reply']:raise HTTPException(409,'Pausa respuestas automáticas antes de configurar')
        if os.getenv('MICROLAB_MODE','pilot') not in ('pilot','live') or (os.getenv('MICROLAB_MODE','pilot')=='pilot' and not re.fullmatch(r'[1-9][0-9]{7,14}',os.getenv('MICROLAB_PILOT_PHONE',''))):
            raise HTTPException(422,'Configura número de ensayo MICROLAB_PILOT_PHONE')
        if db.scalar(select(Enrollment.id).where(Enrollment.project_id==pid,Enrollment.status=='enrolled',Enrollment.course_id!=str(contract.COURSE_ID)).limit(1)):
            raise HTTPException(409,'Hay matrículas de otro curso. Reconcílialas antes de habilitar.')
        if not v.confirmed:raise HTTPException(422,'Confirma las condiciones del acceso unico')
        payment=pay.config_for(db,p)
        issues=[]
        if p.status!='active':issues.append('Proyecto inactivo')
        if not payment or not payment.qr:issues.append('QR no cargado')
        if not payment or not payment.enabled:issues.append('Envio de QR desactivado')
        if not payment or not payment.beneficiary:issues.append('Beneficiario no configurado')
        if payment and payment.vision:issues.append('Vision externa activada: desactivala en Configurar QR')
        if issues or not binding(payment):raise HTTPException(422,'; '.join(issues) or 'Configuracion de QR incompleta')
        # Existing unresolved legacy orders must be reviewed before switching policy.
        if db.scalar(select(pay.PaymentOrder.id).where(pay.PaymentOrder.project_id==pid,pay.PaymentOrder.status.in_(['awaiting_payment','pending_verification']),~pay.PaymentOrder.id.in_(select(Enrollment.order_id).where(Enrollment.order_id.is_not(None)))).limit(1)):raise HTTPException(409,'Resuelve pedidos históricos pendientes antes de activar')
        try:health=await remote('local_microlabbridge_health',{})
        except Exception as err:raise HTTPException(502,diag.describe_error(err)) from None
        if not contract.health_ok(health):raise HTTPException(409,'Curso 7, versión del conector, visibilidad o matrícula manual no preparados')
        if os.getenv('MICROLAB_MODE','pilot')=='live' and health.get('productionready') is not True:raise HTTPException(409,'Moodle sin soporte: actualiza a una rama mantenida antes de vender')
        product=db.get(V3Product,p.product_id)
        import json
        product.tiers_json=json.dumps([{'name':'MicroLab · Acceso completo','price_pen_igv_included':42}]);p.description='MicroLab: acceso completo S/42, pago único. Matrícula en campus.';product.description=p.description
        from .autopilot_models import Knowledge
        from .project_models import GrowthProjectLink
        from .agent41 import read_config
        p.knowledge_mode='scoped'
        docs=list(db.scalars(select(Knowledge).join(GrowthProjectLink,GrowthProjectLink.resource_id==Knowledge.id).where(GrowthProjectLink.project_id==pid,GrowthProjectLink.resource_type=='knowledge')))
        source='campus54:'+pid
        for doc in docs:
            if doc.source!=source and doc.status=='approved' and re.search(r'(?i)\b(?:214|46|live|assets|free|gratis|gratuito|90 d[ií]as)\b',doc.title+' '+doc.body):doc.status='archived'
        for doc in docs:
            if doc.source==source:
                doc.body=MENU+' Matrícula con nombres, apellidos, correo y consentimiento. El pago se verifica en banco; el acceso solo se confirma con Moodle. No anunciar períodos ni recursos no publicados.';doc.status='approved'
        if not any(doc.source==source for doc in docs):
            doc=Knowledge(title='Política comercial y matrícula MicroLab',body=MENU+' Matrícula con nombres, apellidos, correo y consentimiento. El pago se verifica en banco antes de matricular; el acceso solo se confirma con Moodle. No anunciar períodos ni recursos no publicados.',source=source,status='approved');db.add(doc);db.flush();db.add(GrowthProjectLink(project_id=pid,resource_type='knowledge',resource_id=doc.id))
        agent=read_config(p);agent.enabled=True;agent.instructions='Atención comercial MicroLab, acceso completo S/42 pago único; usa la política de matrícula y estados reales.';agent.aliases='MicroLab, MicroLab Pro, Anthony Claude MicroLab';agent.approved_terms='';settings=json.loads(p.settings_json or '{}');settings['agent41']=agent.model_dump();settings['microlab55_binding']=credential_binding();p.settings_json=json.dumps(settings)
    cfg=db.get(CampusConfig,pid)
    if not cfg:cfg=CampusConfig(project_id=pid);db.add(cfg)
    cfg.enabled=v.enabled;db.commit();return dashboard(pid,db)
@router.post('/projects/{pid}/retry/{eid}')
def retry(pid:str,eid:str,x_operator_token:str|None=Header(None),db=Depends(dep)):
    project(db,pid);co.operator_for(db,pid,x_operator_token,{'delivery','supervisor'});e=db.get(Enrollment,eid)
    if not e or e.project_id!=pid or e.status!='failed' or not eligible(db,e):raise HTTPException(409,'Matrícula no reintentable')
    e.status='queued';e.error='';db.commit();return {'status':'queued'}
