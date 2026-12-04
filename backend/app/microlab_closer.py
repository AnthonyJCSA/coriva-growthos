"""MicroLab Pro buyer assistant: explicit intent, manual payment verification, no bank disclosure outside purchase.
This module never directly charges, sends money, or grants access.
"""
from __future__ import annotations
import re, unicodedata
from datetime import datetime
from .models import Lead, Audit, Job
from .wa_sales_models import WaSalesMemory, WaSalesOpportunity
from sqlalchemy import select
from .wa_sales_engine import jload, extract_facts

VERSION = '3.5.0-microlab-preview'
PRICE_PEN = 214

def norm(text: str) -> str:
    t=unicodedata.normalize('NFKD',str(text or '')).casefold()
    return ''.join(c for c in t if not unicodedata.combining(c))

def is_microlab(product) -> bool:
    return bool(product and ('microlab' in norm(product.name)))

def intent(text:str,previous:str='',previous_stage:str='') -> str:
    t=norm(text).strip()
    if re.search(r'\b(?:devolucion|reembolso|reclamo|no tengo acceso|no me llego|soporte|ayuda con mi compra)\b',t):return 'support'
    if re.search(r'\b(?:estafa|fraude|no reconozco el pago|pago duplicado)\b',t):return 'dispute'
    if not re.search(r'\b(?:no|nunca|todavia no|aun no)\s+(?:he |ya )?(?:pague|pagado|realice|hice|transferi|envi[eoa])\b',t) and re.search(r'\b(?:ya pague|acabo de pagar|hice el pago|ya realice el pago|realice el pago|envie el comprobante|envio el comprobante|adjunto comprobante|envio voucher|envie voucher|envie el voucher|hice la transferencia|transferi|adjunto voucher)\b',t):return 'payment_reported'
    if re.search(r'\b(?:empresa necesita implementacion|implementacion empresarial|proyecto corporativo|solucion para mi empresa|quiero un desarrollo a medida|servicio b2b)\b',t):return 'b2b'
    if re.search(r'\b(?:plin|qr|bbva|otra cuenta|alternativa de pago)\b',t):return 'payment_alternative'
    if re.search(r'\b(?:cci|interbank|cuenta para pagar|numero de cuenta|numero de cci|datos para pagar|como pago|donde pago|quiero pagar|hacer el deposito|como transfiero|hacer la transferencia)\b',t):return 'payment_details'
    if re.search(r'\b(?:gratis|gratuito|free|30 activos|recurso gratis|recursos gratuitos)\b',t):
        if re.search(r'\b(?:growthos|tradeos|video factory|licita.ia|quoteagent|docagent)\b',t):return 'free_asset'
        return 'free'
    if re.search(r'\b(?:growthos|tradeos|video factory|licita.ia|quoteagent|docagent)\b',t) and not re.search(r'\b(?:pro|premium|comprar|adquirir)\b',t):return 'resource'
    if re.search(r'\b(?:activo del live|recurso del live|programa del live)\b',t):return 'live_asset'
    if re.search(r'\b(?:quiero comprar|quiero adquirir|me inscribo|quiero inscribirme|quiero micro.?lab pro|quiero el pro|contratar micro.?lab pro|compro micro.?lab pro|me uno al pro|quiero premium)\b',t):return 'purchase'
    if re.search(r'\b(?:precio|cuanto cuesta|cuanto vale|que incluye|que obtengo|como funciona|informacion del pro|informacion de microlab|microlab pro|experiencia premium|experience premium)\b',t):return 'offer'
    if re.fullmatch(r'(?:si|dale|listo|ok|de acuerdo|claro|perfecto)(?:\s+por favor)?[.! ]*',t):
        p=norm(previous)
        if any(w in p for w in ('quieres adquirir','deseas adquirir','iniciar la compra','quieres comprar','conocer como adquirirlo')):return 'purchase'
        if any(w in p for w in ('interbank','transferencia')):return 'payment_details'
    if re.fullmatch(r'(?:gracias|muchas gracias|ok gracias|listo gracias)[.! ]*',t):return 'thanks'
    return 'general'

def next_stage(stage:str, event:str)->str:
    if stage in {'verified','delivered'}:return stage
    if event=='payment_reported':return 'payment_reported'
    if stage=='payment_reported':return stage
    if event=='payment_details':return 'payment_pending'
    if stage=='payment_pending':return stage
    if event=='purchase':return 'interested'
    return stage or 'discovery'

def reply(event:str,stage:str,first_name:str='',main_account:str='',main_cci:str='',allow_bank_details:bool=False,knowledge_approved:bool=False) -> str:
    if event in {'support','dispute'}:
        return 'Lamento el inconveniente. Voy a dejar tu solicitud para revisión humana por CORIVA. No compartas contraseñas ni datos bancarios sensibles en este chat.'
    if event=='payment_reported':
        return 'Gracias por avisarnos. Tu pago está reportado, pero aún debe verificarse en la cuenta receptora. CORIVA te confirmará por este WhatsApp cuando esté validado; todavía no se ha activado el acceso.'
    if event=='b2b':
        return 'Para una implementación empresarial, nuestro equipo CORIVA revisará el alcance por separado. ¿Qué necesidad concreta tiene tu empresa? MicroLab Pro es una oferta educativa y no una licencia de implementación empresarial.'
    if event=='free_asset':
        return 'Tenemos una edición educativa Free de ese proyecto. Debo confirmar qué archivo o versión está disponible antes de enviarte un enlace específico; registraré la consulta para un asesor. No necesitas comprar Pro para acceder a recursos Free publicados.'
    if event=='live_asset':
        return '¿Qué activo o proyecto viste en el LIVE? Con el nombre podré decirte si es un recurso Free disponible o una versión Pro, sin asumir que debes comprar.'
    if event=='free':
        return 'Puedes empezar gratis con nuestra guía de 30 activos digitales: https://anthonyjclaude.com/recursos/30-activos/ . Si buscas otro recurso específico del LIVE, dime cuál y verificamos su disponibilidad.'
    if event=='resource':
        return 'Tenemos recursos educativos Free de algunos proyectos, pero las ediciones avanzadas dependen del catálogo disponible. ¿Buscas un recurso gratuito para aprender o una versión Pro? Te indicaré solo materiales realmente publicados.'
    if event=='payment_alternative':
        return 'Puedes pagar MicroLab Pro mediante transferencia a Interbank empresarial de CORIVA, o pedir nuestro QR de Interbank Negocios por este WhatsApp. Un asesor enviara la imagen del QR. No usamos cuentas ni Plin personales. El pago se valida manualmente; verifica que el beneficiario sea CORIVA PERÚ S.A.C.'
    if event=='payment_details':
        if not allow_bank_details or not knowledge_approved or not main_cci or not main_account:
            return 'MicroLab Pro cuesta S/214 con IGV incluido. CORIVA revisará la información de transferencia antes de compartirla. Un asesor continuará el proceso por este mismo WhatsApp.'
        return ('MicroLab Pro: S/214 final (IGV incluido), pago único; 90 días de acceso y una sesión grupal mensual. '
                f'Transferencia a Interbank, cuenta corriente soles: {main_account}; CCI: {main_cci}. '
                'Antes de transferir, confirma que el beneficiario mostrado por tu banco sea CORIVA PERÚ S.A.C.; si no coincide, no pagues y avísanos. '
                'Si prefieres el QR de Interbank Negocios, solicitalo por este WhatsApp y un asesor enviara la imagen. '
                'Luego indícanos que realizaste el pago para su verificación humana.')
    if event=='purchase':
        return ('¡Genial! MicroLab Pro cuesta S/214 en un solo pago, IGV incluido. '
                'El acceso a la biblioteca dura 90 días; incluye una sesión grupal mensual (hasta 3 durante la vigencia). '
                'Los archivos descargados pueden seguir utilizándose conforme a su licencia. '
                'El pago y la entrega se verifican manualmente. ¿Deseas recibir los datos de Interbank para comprar?')
    if event=='offer':
        return ('MicroLab Pro es nuestra experiencia práctica Aprende · Crea · Lanza. '
                'Cuesta S/214 (pago único, IGV incluido), con 90 días de acceso, una sesión grupal cada mes y materiales Pro publicados durante tu vigencia. '
                'Los proyectos no terminados no se prometen como entregables disponibles. ¿Quieres conocer cómo adquirirlo?')
    if event=='thanks':return '¡Con gusto! Cuando necesites ayuda con MicroLab, aquí estaremos.'
    if stage in {'payment_reported','payment_pending'}:
        return ('Tu compra sigue pendiente de verificación humana. Si ya pagaste, indícanoslo una sola vez; '
                'CORIVA revisará el ingreso y te confirmará los siguientes pasos por este chat.')
    return '¡Hola! Soy el asistente virtual de Anthony Claude MicroLab. ¿Buscas un recurso gratuito, información sobre MicroLab Pro o ayuda con una compra?'

def record_inbound(db,chat,text:str,event_id:str,product_id:str='',previous_reply:str=''):
    mem=db.get(WaSalesMemory,chat.chat_id)
    if not mem:
        mem=WaSalesMemory(chat_id=chat.chat_id,lead_id=chat.lead_id or '',product_id=product_id or '')
        db.add(mem)
    old=jload(mem.facts_json)
    if mem.last_event_id==event_id:return old
    stage=old.get('microlab_stage','discovery')
    event=intent(text,previous_reply,stage)
    old['microlab_stage']=next_stage(stage,event)
    old['microlab_last_intent']=event
    personal=extract_facts(text)
    lead_for_contact=db.get(Lead,chat.lead_id) if chat.lead_id else None
    if personal.get('email') and not old.get('email'):
        old['email']=personal['email']
        if lead_for_contact and not lead_for_contact.email:lead_for_contact.email=personal['email']
    if personal.get('contact_name') and not old.get('contact_name'):
        old['contact_name']=personal['contact_name']
        if lead_for_contact:lead_for_contact.name=personal['contact_name']
    old['microlab_pro_price_pen']=PRICE_PEN if event in {'purchase','offer','payment_details','payment_reported'} else old.get('microlab_pro_price_pen')
    if event in {'purchase','payment_details','payment_reported'}:
        old['microlab_pro_interest']=True
        lead=db.get(Lead,chat.lead_id) if chat.lead_id else None
        if lead:
            if 'MicroLab Pro' not in (lead.need or ''):lead.need=((lead.need or '')+'\nInterés: MicroLab Pro.').strip()[:6000]
            if lead.status=='nuevo':lead.status='contactado'
        key=product_id or 'general'
        op=db.scalar(select(WaSalesOpportunity).where(WaSalesOpportunity.chat_id==chat.chat_id,WaSalesOpportunity.product_key==key,WaSalesOpportunity.kind=='microlab_pro'))
        if not op:
            op=WaSalesOpportunity(chat_id=chat.chat_id,lead_id=chat.lead_id or '',product_key=key,kind='microlab_pro',status='requested',notes='Pago único S/214; sin pago ni acceso verificado.')
            db.add(op)
        if stage not in {'payment_reported','verified','delivered'}:
            op.status={'purchase':'requested','payment_details':'payment_pending','payment_reported':'payment_reported'}[event]
        if event=='payment_reported' and stage!='payment_reported':
            db.add(Job(title='Verificar pago MicroLab Pro: prospecto WhatsApp',owner='CORIVA',category='comercial',status='pendiente'))
            db.add(Audit(action='microlab_payment_reported',entity='lead',ref_id=chat.lead_id or chat.id,detail='Pago reportado; pendiente de verificar por operador'))
    elif event in {'support','dispute','payment_alternative'}:
        db.add(Job(title='Atención humana MicroLab Pro: '+event,owner='CORIVA',category='comercial',status='pendiente'))
    mem.facts_json=__import__('json').dumps(old,ensure_ascii=False)
    mem.last_event_id=event_id
    mem.lead_id=chat.lead_id or ''
    if product_id:mem.product_id=product_id
    return old

def safety_review(text:str,ctx:dict)->list[str]:
    issues=[]
    t=norm(text)
    if len(text)>850:issues.append('mensaje_demasiado_largo')
    if any(w in t for w in ('pago verificado','tu pago fue confirmado','pago aprobado','matricula activada','acceso habilitado')):issues.append('confirmacion_sin_verificacion')
    if re.search(r'(?<![a-z0-9/])s/\s*(?!214\b)\d+',t):issues.append('precio_no_aprobado')
    if 'cci:' in t and not ctx.get('payment_details_authorized'):issues.append('cuenta_no_autorizada')
    return issues
