"""MicroLab enrollment. Single paid offer, no generative financial or identity decisions."""
from __future__ import annotations
import os, re, hashlib, base64, unicodedata, json
from datetime import timedelta
from decimal import Decimal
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
from . import microlab_manual as manual
from . import microlab_agent57 as policy
VERSION='5.7.0-rc1-conversations'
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
    return manual.config_digest(os.environ)
def enabled(db,p):
    cfg=db.get(CampusConfig,p.id) if p else None
    if not cfg or not cfg.enabled or p.status!='active':return False
    try:configured=json.loads(p.settings_json or '{}').get('microlab_manual_binding','')
    except (ValueError,TypeError,AttributeError):return False
    current=binding(pay.config_for(db,p))
    return bool(configured and current and configured==current)
def active(db,p,c):
    if not p or not c.lead_id:return None
    return db.scalar(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.chat_id==c.chat_id).order_by(Enrollment.updated_at.desc(),Enrollment.id.desc()).limit(1))
def binding(cfg):
    private=credential_binding()
    return hashlib.sha256(cfg.qr+cfg.beneficiary.encode()+PRICE.encode()+private.encode()).hexdigest() if private and cfg and cfg.enabled and cfg.qr and cfg.beneficiary and not cfg.vision else ''
def pilot_allowed(db,c):
    from .agent41 import physical_id
    return contract.chat_allowed(physical_id(db,c.chat_id),os.environ)
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)).strip()
MENU='MicroLab: acceso completo a la comunidad y todos los materiales y recursos publicados por un único pago de S/42, sin mensualidades. Escribe ACCESO para comprar. Tras verificar el pago, te guiaremos para crear tu cuenta Moodle y un operador realizará tu matrícula. Si pagas desde otro país, consulta con un asesor el equivalente en dólares y el medio autorizado.'
DATA='Para matricularte, envía DATOS: nombres | apellidos | correo electrónico. Usaremos estos datos para gestionar tu pedido y verificar tu futura cuenta del campus; tú crearás la cuenta en Moodle. No envíes contraseñas ni DNI. Política: '+PRIVACY
CONSENT='Lee nuestra política de privacidad: '+PRIVACY+' . Si autorizas usar tus datos para gestionar tu matrícula, responde ACEPTO. Si no, responde CANCELAR.'
def quote(e,cfg):
    e.status='quoted';e.quote_at=utcnow();e.quote_hash=binding(cfg);e.quote_message_id=''
    return {'text':'MicroLab: acceso completo por un único pago de S/42. Incluye comunidad y recursos publicados. Para recibir el QR y los datos de transferencia, Yape o Plin responde CONFIRMO ACCESO 42. La cotización vence en diez minutos.','quote':e}
def paid_enrollment(db,e):
    if not e or e.plan!='pro' or not e.consent_at or not e.email or not e.first or not e.last:return False
    p=db.get(GrowthProject,e.project_id)
    o=db.get(pay.PaymentOrder,e.order_id) if e.order_id else None
    d=db.get(co.OrderDecision,o.id) if o else None
    return bool(p and is_project(db,p) and o and o.project_id==p.id and o.product_id==p.product_id and o.lead_id==e.lead_id and o.chat_id==e.chat_id and contract.bank_verified(o,d))

def status_text(e,db):
    if not e:return MENU
    if e.status=='enrolled':
        if e.course_id!=str(contract.COURSE_ID) or (e.plan=='pro' and not paid_enrollment(db,e)):
            return 'El registro de acceso anterior requiere revisión por el equipo. No realices un nuevo pago.'
        return manual.enrolled_text()
    if e.status in ('queued','running','failed'):
        return 'Tu solicitud requiere revisión del equipo. Aún no se ha confirmado el acceso. No realices otro pago.'
    if e.order_id:
        o=db.get(pay.PaymentOrder,e.order_id)
        if paid_enrollment(db,e):
            if e.status=='registration_reported':return 'Recibimos tu aviso de registro. Un operador verificará tu cuenta, primer ingreso y matrícula en el curso. Todavía no tienes acceso confirmado. No realices otro pago.'
            return manual.signup_text()
        if o and o.status=='approved':return 'Tu pedido requiere revisión de la aprobación bancaria. No realices otro pago.'
        if o and o.status=='pending_verification':return 'Recibimos tu reporte o comprobante. El pago sigue pendiente de verificación bancaria.'
        if o and o.status=='rejected':return 'El pago no fue aprobado. Un asesor debe revisar tu caso.'
        if o and o.status=='awaiting_payment':return 'El pedido sigue pendiente de pago. Escribe REENVIAR QR para recibir los medios de pago autorizados. Si ya pagaste, envía el comprobante o escribe OPERACIÓN: seguida de la referencia.'
    if e.status=='consent':return CONSENT
    if e.status=='collecting':return DATA
    return MENU

def cancel_unfinished(db,c,p):
    for e in db.scalars(select(Enrollment).where(Enrollment.project_id==p.id,Enrollment.lead_id==c.lead_id,Enrollment.chat_id==c.chat_id)):
        if not e.order_id and e.status in ('collecting','consent','quoted','queued'):
            e.status='cancelled';e.first=e.last=e.email='';e.consent_at=None;e.quote_message_id=''

def legacy_paid(db,c,p):
    return db.scalar(select(pay.PaymentOrder.id).where(pay.PaymentOrder.project_id==p.id,pay.PaymentOrder.lead_id==c.lead_id,pay.PaymentOrder.chat_id==c.chat_id,pay.PaymentOrder.status=='approved',~pay.PaymentOrder.id.in_(select(Enrollment.order_id).where(Enrollment.order_id.is_not(None)))).limit(1))

def transaction_turn(db,c,p,text):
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
        if not binding(cfg):e.status='consent';return say('Los medios de pago no están disponibles. No realices ningún pago; solicita ayuda a un asesor.')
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
    if t in ('reenviar qr','medios de pago','datos de pago','reenviar medios de pago','cuenta interbank','yape','plin','transferencia') or (e and e.order_id and re.search(r'\b(?:yape|plin|transferencia|interbank|deposito|cci|qr)\b', t) and not t.startswith('operacion:') and not re.search(r'\b(?:ya pague|realice el pago|hice el pago|envie el comprobante)\b',t)):
        o=db.get(pay.PaymentOrder,e.order_id) if e and e.order_id else None
        if not o or o.status!='awaiting_payment' or Decimal(o.amount)!=Decimal(PRICE) or not binding(cfg) or e.quote_hash!=binding(cfg):return say(status_text(e,db))
        return qr(o,cfg)
    if (re.search(r'\b(?:ya pague|realice el pago|hice el pago|envie el comprobante)\b',t) or re.fullmatch(r'operacion:\s*[a-z0-9 .-]{4,120}',t)) and e and e.order_id:
        o=db.get(pay.PaymentOrder,e.order_id)
        if o and o.status=='awaiting_payment':o.status='pending_verification';co.event(db,p.id,'payment.reported',o.id)
        return say(status_text(e,db))
    if t in ('cuenta lista','ya me registre','ya cree mi cuenta','ya inicie sesion'):
        if e and paid_enrollment(db,e) and e.status in ('awaiting_payment','awaiting_registration','registration_reported'):
            e.status='registration_reported'
            co.event(db,e.project_id,'moodle.registration_reported',e.id)
            return say(status_text(e,db))
        return say(status_text(e,db))
    if e and (t in ('mi acceso','estado','mi pago') or co.status_question(text)):return say(status_text(e,db))
    if e and e.status in ('collecting','consent'):return say(status_text(e,db))
    if e and e.status in ('awaiting_payment','awaiting_registration','registration_reported','enrolled','queued','running','failed'):return say(status_text(e,db))
    if re.search(r'\b(?:precio|cuanto cuesta|cuanto vale|costo|diferencia|incluye|beneficios)\b',t):return say(MENU)
    if re.search(r'\b(?:asesor|soporte|ayuda)\b',t):return say('Un asesor puede revisar tu consulta. Para matrícula escribe ACCESO; para una matrícula registrada, MI ACCESO.')
    return say(MENU)

def recent_business(db,c):
    # Exclude current inbound, which is already persisted by inbound_turn.
    rows=list(db.scalars(select(WebMessage).where(WebMessage.chat_id==c.chat_id,WebMessage.direction=='in').order_by(WebMessage.created_at.desc()).limit(2)))
    return bool(len(rows)>1 and utcnow()-rows[1].created_at<=timedelta(minutes=30) and policy.prior_business_message(rows[1].body))

def approved_docs(db,p):
    from .autopilot_models import Knowledge
    from .project_models import GrowthProjectLink
    return list(db.scalars(select(Knowledge).join(GrowthProjectLink,GrowthProjectLink.resource_id==Knowledge.id).where(GrowthProjectLink.project_id==p.id,GrowthProjectLink.resource_type=='knowledge',Knowledge.status=='approved').order_by(Knowledge.created_at.desc()).limit(100)))

def current_promotion(db,p):
    # Lima business dates (UTC-5; Peru does not observe DST).
    today=(utcnow()-timedelta(hours=5)).date()
    return next((v for doc in approved_docs(db,p) if (v:=policy.approved_promotion(doc.body,today))),None)

def FAQ(db,p,text):
    return next((v for doc in approved_docs(db,p) if (v:=policy.approved_faq(doc.body,text))),None)

def turn(db,c,p,text):
    if not pilot_allowed(db,c):return {'silent':True,'reason':'pilot_contact_only'}
    e=active(db,p,c); recent=recent_business(db,c)
    related=bool(e or legacy_paid(db,c,p))
    kind=policy.intent(text,known=related,recent=recent,business_line=os.getenv('MICROLAB_BUSINESS_LINE','false')=='true')
    def say(t,**extra):return {'text':t,'intent':kind,**extra}
    def human(reason,answer='Entiendo. Tu consulta requiere revisión de un asesor de CORIVA. No compartas contraseñas ni hagas otro pago.'):
        return say(answer,handover=reason)
    if kind=='silent':return {'silent':True,'reason':'noncommercial_or_ack'}
    if kind in ('marketing_yes','marketing_no'):
        lead=db.get(Lead,c.lead_id) if c.lead_id else None
        if not lead:return {'silent':True,'reason':'no_lead'}
        lead.consent_marketing=kind=='marketing_yes'
        db.add(Audit(action='microlab_marketing_consent',entity='whatsapp_web',ref_id=c.id,detail=p.id+(':'+ 'granted' if lead.consent_marketing else ':revoked')))
        return say('Registramos tu autorización para recibir novedades de MicroLab. Puedes retirarla escribiendo NO QUIERO NOVEDADES MICROLAB.' if lead.consent_marketing else 'Registramos tu solicitud: no recibirás seguimientos promocionales de MicroLab.')
    if not enabled(db,p):return say('MicroLab está temporalmente en revisión. Un asesor puede ayudarte.',handover='campus_paused') if related or kind in ('human','support') else {'silent':True,'reason':'campus_paused'}
    paid=paid_enrollment(db,e)
    enrolled=bool(e and e.status=='enrolled' and e.course_id==str(contract.COURSE_ID) and (paid or e.plan=='free'))
    legacy=legacy_paid(db,c,p)
    if kind=='password':
        return say('Puedes restablecer tu contraseña directamente en Moodle: '+policy.RESET+' . Usa el correo de tu cuenta y revisa spam. Luego inicia sesión en '+manual.LOGIN+'. Si no recibes el correo, escribe HABLAR CON ASESOR. No envíes tu contraseña.')
    if kind=='human':return human('customer_requested')
    if legacy and not e and kind in ('login','status','transaction','reported','registration','support'):
        return human('legacy_payment','Tenemos un pago anterior asociado a esta conversación. Un asesor revisará tu acceso y matrícula; no realices otro pago.')
    if kind=='login':
        if enrolled:return say('Tu matrícula figura confirmada. Ingresa con tus propias credenciales a '+manual.LOGIN+' y abre '+policy.COURSE+'. Si olvidaste la contraseña: '+policy.RESET)
        if paid:return say(status_text(e,db))
        return say('Puedes iniciar sesión con una cuenta existente en '+manual.LOGIN+'. El acceso al curso solo se confirma tras verificar el pago y la matrícula.')
    if kind=='support':
        t=norm(text)
        if 'correo' in t and paid and e.status in ('awaiting_payment','awaiting_registration') and not enrolled:
            return say('Revisa spam y verifica que usaste el mismo correo de tu pedido. Si el correo de confirmación sigue sin llegar, nuestro equipo debe revisar tu cuenta.',handover='confirmation_email')
        if enrolled:return human('student_support','Tu matrícula figura confirmada. Comprueba que entras con la cuenta registrada en '+manual.LOGIN+'. Si el curso o material no aparece, un asesor revisará tu caso.')
        return human('support')
    if kind=='promotion':
        if paid or enrolled:return say('Tu acceso ya registra un pago. No necesitas comprar otra vez. Si quieres conocer novedades del programa, escribe ACEPTO NOVEDADES MICROLAB.')
        offer=current_promotion(db,p)
        return say((offer or 'El acceso completo cuesta S/42, pago único. No tenemos una promoción vigente verificada en el catálogo.')+' Si deseas comprar, escribe ACCESO. Para recibir novedades opcionales, escribe ACEPTO NOVEDADES MICROLAB.')
    if kind=='greeting':return say('Hola, ¿en qué podemos ayudarte con MicroLab?')
    if kind in ('information','knowledge'):
        answer=FAQ(db,p,text)
        if answer:return say(answer)
        if kind=='information':
            if re.search(r'\b(?:certificado|certificacion|sesiones|live|horario|temario|modulos)\b',norm(text)):return human('knowledge_missing','Quiero darte información exacta sobre MicroLab. Un asesor verificará ese detalle del programa.')
            if enrolled:return say('Ya tienes la matrícula confirmada. El programa incluye los materiales y recursos publicados en el campus: '+policy.COURSE+'. ¿Qué recurso específico necesitas?')
            if paid:return say('Tu pedido ya tiene el pago verificado. No necesitas volver a comprar. '+status_text(e,db))
            return say(MENU)
        return human('knowledge_missing','Un asesor de MicroLab revisará tu consulta para darte información exacta.')
    if kind in ('reported','registration','status') and not e:
        return human('order_not_found','No encuentro una solicitud de matrícula asociada a esta conversación. Un asesor revisará tu caso; no realices otro pago.')
    if e and e.status in ('failed','queued','running') and kind in ('reported','registration','status','transaction'):
        return human('enrollment_review')
    if kind=='status':return say(status_text(e,db))
    if enrolled and kind in ('reported','registration','transaction'):return say('Tu matrícula ya figura confirmada. No necesitas otro pago. Ingresa a '+policy.COURSE+' con tus credenciales. Si tienes un problema, escribe HABLAR CON ASESOR.')
    if paid and kind=='transaction':return say(status_text(e,db))
    result=transaction_turn(db,c,p,text)
    result['intent']=kind
    return result

def qr(o,cfg):
    return {'text':manual.payment_text(os.environ,cfg.beneficiary),'media':{'mime':cfg.mime,'data':base64.b64encode(cfg.qr).decode()},'order_id':o.id}
def image_allowed(db,c,p,caption=""):
    e=active(db,p,c)
    o=db.get(pay.PaymentOrder,e.order_id) if e and e.order_id else None
    return bool((recent_business(db,c) or re.search(r'\b(?:comprobante|voucher|abono|pago microlab)\b',norm(caption))) and pilot_allowed(db,c) and enabled(db,p) and o and o.status in ('awaiting_payment','pending_verification') and Decimal(o.amount)==Decimal(PRICE) and o.chat_id==c.chat_id)
async def purchase_ready(text):
    # The authorized configuration and quote are validated again inside turn().
    return True

def eligible(db,e):
    if not paid_enrollment(db,e):return False
    p=db.get(GrowthProject,e.project_id)
    if not enabled(db,p):return False
    c=db.scalar(select(WebChat).where(WebChat.chat_id==e.chat_id,WebChat.lead_id==e.lead_id,WebChat.product_id==p.product_id))
    if not c or c.opted_out or not pilot_allowed(db,c):return False
    from .agent41 import globally_opted_out
    return not globally_opted_out(db,c.chat_id)

async def process(limit=4):
    # Only local state transitions; never call a Moodle API.
    with SessionLocal() as db:
        db.execute(update(Enrollment).where(Enrollment.status.in_(['running','queued'])).values(status='failed',error='legacy_manual_review'))
        db.commit()
        ids=list(db.scalars(select(Enrollment.id).where(Enrollment.plan=='pro',Enrollment.status=='awaiting_payment',Enrollment.order_id.in_(select(pay.PaymentOrder.id).where(pay.PaymentOrder.status=='approved'))).order_by(Enrollment.updated_at).limit(200)))
    count=0
    for eid in ids:
        if count>=limit:return
        with SessionLocal() as db:
            e=db.get(Enrollment,eid)
            if not eligible(db,e):continue
            if db.execute(update(Enrollment).where(Enrollment.id==eid,Enrollment.status=='awaiting_payment').values(status='awaiting_registration',error='')).rowcount!=1:db.rollback();continue
            co.event(db,e.project_id,'moodle.registration_pending',e.id)
            co.event(db,e.project_id,'notification.moodle_registration',e.id,queued=True)
            db.commit();count+=1

NOTIFICATION_KINDS=('notification.moodle_registration','notification.moodle_enrolled')
def notification_valid(db,e,ev):
    if not e or e.project_id!=ev.project_id or not paid_enrollment(db,e):return False
    if ev.kind=='notification.moodle_registration':return e.status=='awaiting_registration'
    return e.status=='enrolled' and e.course_id==str(contract.COURSE_ID)

async def notify(limit=4):
    from .whatsapp_web_api import conf,permitted,bridge_request
    from .agent41 import physical_id,contact_lock,routes
    with SessionLocal() as db:
        db.execute(update(co.CommercialEvent).where(co.CommercialEvent.kind.in_(NOTIFICATION_KINDS),co.CommercialEvent.state=='running',co.CommercialEvent.lease_at<utcnow()-timedelta(minutes=5)).values(state='uncertain',error='worker_interrupted'));db.commit()
    for _ in range(limit):
        with SessionLocal() as db:
            ev=db.scalar(select(co.CommercialEvent).where(co.CommercialEvent.kind.in_(NOTIFICATION_KINDS),co.CommercialEvent.state=='queued').order_by(co.CommercialEvent.created_at).limit(1))
            if not ev:return
            e=db.get(Enrollment,ev.subject_id);p=db.get(GrowthProject,e.project_id) if e else None
            c=db.scalar(select(WebChat).where(WebChat.chat_id==e.chat_id,WebChat.lead_id==e.lead_id,WebChat.product_id==p.product_id)) if e and p else None
            if not c or not notification_valid(db,e,ev) or not enabled(db,p):ev.state='blocked';ev.error='enrollment_or_chat_invalid';db.commit();continue
            eid=ev.id;address=physical_id(db,c.chat_id);cid=c.id
        async with contact_lock(address):
            with SessionLocal() as db:
                ev=db.get(co.CommercialEvent,eid);e=db.get(Enrollment,ev.subject_id);c=db.get(WebChat,cid);p=db.get(GrowthProject,e.project_id)
                if ev.state!='queued':continue
                ok,reason=permitted(c,conf(db),db,utcnow(),transactional=True);rr=routes(db,address)
                if not ok or not enabled(db,p) or not notification_valid(db,e,ev) or not pilot_allowed(db,c) or not c.last_inbound_at or utcnow()-c.last_inbound_at>timedelta(hours=24) or (rr and rr[0].logical_id!=c.chat_id):ev.state='blocked';ev.error=reason if not ok else 'window_or_project';db.commit();continue
                msg=status_text(e,db)
                previous=db.scalar(select(WebMessage).where(WebMessage.chat_id==c.chat_id,WebMessage.direction=='out',WebMessage.body==msg,WebMessage.state.in_(['auto_sent','auto_pending'])).order_by(WebMessage.created_at.desc()).limit(1))
                if previous and utcnow()-previous.created_at<timedelta(minutes=15):
                    ev.state='done' if previous.state=='auto_sent' else 'blocked';ev.error='already_answered_in_chat';db.commit();continue
                if db.execute(update(co.CommercialEvent).where(co.CommercialEvent.id==eid,co.CommercialEvent.state=='queued').values(state='running',attempts=1,lease_at=utcnow())).rowcount!=1:db.rollback();continue
                m=WebMessage(chat_id=c.chat_id,direction='out',body=msg,state='auto_pending',related_id=('campus-registration:' if ev.kind=='notification.moodle_registration' else 'campus-enrolled:')+e.id);db.add(m);db.flush();mid=m.id;c.last_reply_at=utcnow();db.commit()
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
def version():return {'version':VERSION,'plans':['pro'],'price_pen':42,'course_id':contract.COURSE_ID,'delivery_mode':'manual'}

def row_view(db,e):
    lead=db.get(Lead,e.lead_id);o=db.get(pay.PaymentOrder,e.order_id) if e.order_id else None
    ev=db.scalar(select(co.CommercialEvent).where(co.CommercialEvent.event_key=='notification.moodle_registration:'+e.id))
    done=db.scalar(select(co.CommercialEvent).where(co.CommercialEvent.event_key=='notification.moodle_enrolled:'+e.id))
    bank=paid_enrollment(db,e)
    return {'id':e.id,'lead_id':e.lead_id,'customer':lead.name if lead else '', 'email':e.email, 'plan':e.plan,'status':e.status,'payment_status':o.status if o else ('not_required' if e.plan=='free' else 'no_order'),'order_id':e.order_id,'error':e.error,'moodle_user_id':e.moodle_user_id,'course_id':e.course_id,'bank_verified':bank,'manual_complete':bool(bank and e.status in ('awaiting_payment','awaiting_registration','registration_reported','failed')),'signup_notice':ev.state if ev else 'not_queued','completion_notice':done.state if done else 'not_queued'}

def local_health(db,p):
    _,missing=manual.bank_config(os.environ)
    cfg=pay.config_for(db,p)
    return {'ready':bool(p.status=='active' and binding(cfg)),'bank_ready':not missing,'missing_config':missing,'qr_ready':bool(cfg and cfg.qr and cfg.enabled and cfg.beneficiary and not cfg.vision),'course_id':contract.COURSE_ID,'mode':os.getenv('MICROLAB_MODE','pilot'),'delivery_mode':'manual','remote_verified':False}

@router.get('/projects/{pid}')
def dashboard(pid:str,db=Depends(dep)):
    p=project(db,pid)
    return {**local_health(db,p),'enabled':enabled(db,p),'campus':CAMPUS,'signup':manual.SIGNUP,'pilot_configured':bool(re.fullmatch(r'[1-9][0-9]{7,14}',os.getenv('MICROLAB_PILOT_PHONE',''))),'rows':[row_view(db,e) for e in db.scalars(select(Enrollment).where(Enrollment.project_id==pid).order_by(Enrollment.updated_at.desc()).limit(500))]}
class Enable(BaseModel):
    enabled:bool=False
    confirmed:bool=False
@router.get('/projects/{pid}/followups')
def followups(pid:str,db=Depends(dep)):
    """Read-only operator worklist. No recipients, messages or drafts are dispatched."""
    p=project(db,pid)
    from .agent41 import globally_opted_out,physical_id,routes
    rows=[];offer=current_promotion(db,p)
    for c in db.scalars(select(WebChat).where(WebChat.product_id==p.product_id,WebChat.last_inbound_at.is_not(None)).order_by(WebChat.last_inbound_at.desc()).limit(300)):
        if not c.lead_id or c.opted_out or globally_opted_out(db,c.chat_id) or not pilot_allowed(db,c):continue
        lead=db.get(Lead,c.lead_id)
        if not lead:continue
        rr=routes(db,physical_id(db,c.chat_id))
        if rr and rr[0].logical_id!=c.chat_id:continue
        if c.mode=='human':
            audit=db.scalar(select(Audit).where(Audit.ref_id==c.id,Audit.action=='wa_handover').order_by(Audit.at.desc()).limit(1))
            if audit and audit.detail.startswith('microlab:'):rows.append({'customer':lead.name,'chat_id':c.id,'kind':'operator','stage':'human','text':'Revisar conversación en Comunicaciones. '+audit.detail.split(':',1)[1]})
            continue
        if not enabled(db,p):continue
        e=active(db,p,c)
        o=db.get(pay.PaymentOrder,e.order_id) if e and e.order_id else None
        if legacy_paid(db,c,p):stage='legacy_paid'
        elif e and e.status=='enrolled':stage='enrolled'
        elif e and e.status in ('queued','running','failed'):stage='failed'
        elif e and paid_enrollment(db,e):stage='registration_reported' if e.status=='registration_reported' else 'awaiting_registration'
        elif o and o.status=='approved':stage='failed'
        elif o:stage=o.status
        elif e:stage=e.status
        else:stage='interested'
        last_consent=db.scalar(select(Audit).where(Audit.ref_id==c.id,Audit.action=='microlab_marketing_consent').order_by(Audit.at.desc()).limit(1))
        marketing=bool(lead.consent_marketing and last_consent and last_consent.detail==pid+':granted')
        latest=db.scalar(select(WebMessage).where(WebMessage.chat_id==c.chat_id,WebMessage.direction=='out',WebMessage.state.in_(['auto_sent','manual_sent','auto_pending'])).order_by(WebMessage.created_at.desc()).limit(1))
        age=utcnow()-max(c.last_inbound_at,latest.created_at if latest else c.last_inbound_at)
        suggestion=policy.followup(stage,age,marketing,promo=offer)
        if suggestion:
            rows.append({'customer':lead.name,'chat_id':c.id,'stage':stage,**suggestion,
                         'outside_24h':utcnow()-c.last_inbound_at>=timedelta(hours=24)})
        if len(rows)>=100:break
    return {'rows':rows,'draft_only':True}

@router.get('/projects/{pid}/health')
def health_check(pid:str,db=Depends(dep)):
    return local_health(db,project(db,pid))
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
        if not v.confirmed:raise HTTPException(422,'Confirma registro por correo, primer ingreso, matrícula manual y medios de pago')
        payment=pay.config_for(db,p)
        issues=[]
        if p.status!='active':issues.append('Proyecto inactivo')
        if not payment or not payment.qr:issues.append('QR no cargado')
        if not payment or not payment.enabled:issues.append('Envio de QR desactivado')
        if not payment or not payment.beneficiary:issues.append('Beneficiario no configurado')
        if payment and payment.vision:issues.append('Vision externa activada: desactivala en Configurar QR')
        _,missing=manual.bank_config(os.environ)
        if missing:issues.append('Configura: '+', '.join(missing))
        if issues or not binding(payment):raise HTTPException(422,'; '.join(issues) or 'Configuracion incompleta')
        # Existing unresolved legacy orders must be reviewed before switching policy.
        if db.scalar(select(pay.PaymentOrder.id).where(pay.PaymentOrder.project_id==pid,pay.PaymentOrder.status.in_(['awaiting_payment','pending_verification']),~pay.PaymentOrder.id.in_(select(Enrollment.order_id).where(Enrollment.order_id.is_not(None)))).limit(1)):raise HTTPException(409,'Resuelve pedidos históricos pendientes antes de activar')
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
                doc.body=MENU+' Matrícula con nombres, apellidos, correo y consentimiento. El pago se verifica por un operador en el banco; después el cliente crea y confirma su cuenta y un operador matricula manualmente en el curso 7. No anunciar períodos ni recursos no publicados.';doc.status='approved'
        if not any(doc.source==source for doc in docs):
            doc=Knowledge(title='Política comercial y matrícula MicroLab',body=MENU+' Matrícula con nombres, apellidos, correo y consentimiento. El pago se verifica por un operador en el banco; después el cliente crea y confirma su cuenta y un operador matricula manualmente en el curso 7. No anunciar períodos ni recursos no publicados.',source=source,status='approved');db.add(doc);db.flush();db.add(GrowthProjectLink(project_id=pid,resource_type='knowledge',resource_id=doc.id))
        agent=read_config(p);agent.enabled=True;agent.instructions='Atención comercial MicroLab, acceso completo S/42 pago único; usa la política de matrícula y estados reales.';agent.aliases='MicroLab, MicroLab Pro, Anthony Claude MicroLab';agent.approved_terms='';settings=json.loads(p.settings_json or '{}');settings['agent41']=agent.model_dump();settings.pop('microlab55_binding',None);settings['microlab_manual_binding']=binding(payment);p.settings_json=json.dumps(settings)
    cfg=db.get(CampusConfig,pid)
    if not cfg:cfg=CampusConfig(project_id=pid);db.add(cfg)
    cfg.enabled=v.enabled;db.commit();return dashboard(pid,db)
class ManualCompletion(BaseModel):
    moodle_user_id:str
    email:str
    course_id:int
    account_confirmed:bool=False
    first_login_verified:bool=False
    student_enrolled:bool=False

@router.post('/projects/{pid}/manual/{eid}/complete')
def complete_manual(pid:str,eid:str,v:ManualCompletion,x_operator_token:str|None=Header(None),db=Depends(dep)):
    project(db,pid)
    op=co.operator_for(db,pid,x_operator_token,{'delivery','supervisor'})
    # Serialize completion for this project to prevent assigning one account to multiple orders.
    db.scalar(select(GrowthProject).where(GrowthProject.id==pid).with_for_update())
    e=db.scalar(select(Enrollment).where(Enrollment.id==eid,Enrollment.project_id==pid).with_for_update())
    if not paid_enrollment(db,e):raise HTTPException(409,'Se requiere un pedido de S/42 con aprobación bancaria válida')
    if not manual.completion_valid(v.moodle_user_id,v.email,e.email,v.course_id,v.account_confirmed,v.first_login_verified,v.student_enrolled):
        raise HTTPException(422,'Verifica correo del pedido, ID de usuario, primer ingreso y rol Estudiante en curso 7')
    if e.status=='enrolled':
        if e.moodle_user_id==v.moodle_user_id and e.course_id==str(contract.COURSE_ID):return row_view(db,e)
        raise HTTPException(409,'La matrícula ya fue confirmada con otra identidad')
    if e.status not in ('awaiting_payment','awaiting_registration','registration_reported','failed'):raise HTTPException(409,'Solicitud no disponible para confirmación manual')
    if db.scalar(select(Enrollment.id).where(Enrollment.project_id==pid,Enrollment.id!=eid,Enrollment.status=='enrolled',Enrollment.moodle_user_id==v.moodle_user_id).limit(1)):
        raise HTTPException(409,'La cuenta ya está vinculada a otra matrícula; revisa la identidad')
    f=db.get(co.Fulfillment,e.order_id)
    if not f or f.status!='pending':raise HTTPException(409,'La entrega anterior requiere revisión')
    now=utcnow()
    e.status='enrolled';e.moodle_user_id=v.moodle_user_id;e.course_id=str(contract.COURSE_ID);e.completed_at=now;e.error=''
    f.status='delivered';f.operator_id=op.id;f.completed_at=now;f.evidence='Matrícula manual verificada por operador: cuenta confirmada, primer acceso, rol estudiante y curso 7. Usuario Moodle '+v.moodle_user_id
    db.add(Audit(action="moodle_human_enrolled",entity="growth_enrollments54",ref_id=e.id,detail="operator="+op.id+"; course=7"))
    co.event(db,pid,'delivery.completed',e.order_id)
    co.event(db,pid,'moodle.enrolled',e.id)
    co.event(db,pid,'notification.moodle_enrolled',e.id,queued=True)
    db.commit()
    return row_view(db,e)

@router.post('/projects/{pid}/retry/{eid}')
def retry(pid:str,eid:str,x_operator_token:str|None=Header(None),db=Depends(dep)):
    raise HTTPException(410,'La matrícula automática fue retirada. Usa la revisión y confirmación manual.')
