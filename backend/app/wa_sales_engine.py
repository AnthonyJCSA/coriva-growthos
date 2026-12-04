"""Deterministic sales extraction & verifiable guardrails (no AI required to persist facts).
Does not infer consent to marketing, schedule meetings, or claim a sale.
"""
from __future__ import annotations
import json,re,unicodedata
from sqlalchemy import select
from .models import Lead, Audit, Job, utcnow
from .agents import score_lead
from .wa_sales_models import WaSalesMemory, WaSalesOpportunity

HOTFIX_VERSION='3.2.2'
from .sales_agent_policy import asks_for_sales_process
AUTO_CRM_VERSION='3.2.3'
SALES_FUNNEL_VERSION='3.2.4'

EMAIL_RE=re.compile(r'(?<![\w.+-])([A-Z0-9][A-Z0-9._%+\-]{0,62}@[A-Z0-9.\-]+\.[A-Z]{2,20})(?![\w\-]|\.[A-Z0-9])',re.I)
DEMO_RE=re.compile(r'\b(demostraci[oó]n|demo\b|agendar\b|agenda\b|presentaci[oó]n del sistema|reuni[oó]n comercial)\b',re.I)
QUOTE_RE=re.compile(r'\b(cotizaci[oó]n|cotizaciones|cotizar|presupuesto)\b',re.I)
EXCEL_RE=re.compile(r'\b(excel|hojas de c[aá]lculo|planillas)\b',re.I)
COMPANY_RE=re.compile(r'\b(?:mi empresa se llama|nuestra empresa se llama|mi agencia se llama|mi empresa es|mi agencia es|empresa\s*:\s*|raz[oó]n social\s*:\s*)([^.,;\n!?]{3,100})',re.I)
SENSITIVE_ID_RE=re.compile(r'\b(?:DNI|clave|contraseña|tarjeta de crédito)\b',re.I)
GENERIC_COMPANY={'una agencia de carga','agencia de carga','coriva','tradeos','una empresa','mi empresa'}
PERSON_NAME_RE=re.compile(r'\b(?:me llamo|mi nombre es|puedes llamarme)\s+([A-ZÁÉÍÓÚÑa-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑa-záéíóúñ]+){0,3})',re.I)
CONTACT_PHONE_RE=re.compile(r'\b(?:mi (?:celular|tel[eé]fono|n[uú]mero)(?: de contacto)? (?:es|:)|puedes llamarme al)\s*(\+?51[\s-]?)?(9\d{8})\b',re.I)
SCHEDULING_QUESTION_RE=re.compile(r'(?:qu[eé] (?:necesitas?|datos?|hace falta)|para cu[aá]ndo|cu[aá]ndo (?:ser[ií]a|podemos)|c[oó]mo (?:agenda(?:mos|r)|coordinamos)|siguiente paso|qu[eé] informaci[oó]n (?:necesitas|requieren))',re.I)
PURCHASE_RE=re.compile(r'\b(?:c[oó]mo\s+(?:lo\s+)?(?:puedo\s+)?(?:adquirir|comprar|contratar)|(?:quiero|quisiera|deseo|necesito)\s+(?:adquirir|comprar|contratar)|d[oó]nde\s+(?:lo\s+)?(?:compro|contrato)|proceso\s+de\s+compra)\b',re.I)
DEMO_OFFER_RE=re.compile(r'(?:te\s+gustar[ií]a|quieres|deseas|podemos|te\s+interesa|agendamos).{0,100}(?:demostraci[oó]n|demo|agendarla)|(?:demostraci[oó]n|demo).{0,100}(?:quieres|deseas|agendar|agendamos|te\s+gustar[ií]a)',re.I)
PLAIN_NAME_QUESTION=re.compile(r'(?:c[oó]mo te llamas|tu nombre|a nombre de qui[eé]n)',re.I)
PLAIN_COMPANY_QUESTION=re.compile(r'(?:c[oó]mo se llama tu empresa|nombre de (?:tu|la) empresa|nombre de tu agencia|qu[eé] empresa representas)',re.I)
TIME_PREFERENCE_RE=re.compile(r'\b(?:hoy|ma[ñn]ana|pasado ma[ñn]ana|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b[^\n]{0,65}\b(?:\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.?\s*m\.?|p\.?\s*m\.?)?|ma[ñn]ana|tarde|noche)\b',re.I)
SLOT_OFFER_RE=re.compile(r'\b(?:puedo|podemos|estoy disponible|me conviene|prefiero)\s+(?:el |este |la |por la )?(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|ma[ñn]ana|tarde|noche|\d{1,2}[/.-]\d{1,2})[^.\n]{0,80}',re.I)


def clean_name(value):
    value=re.sub(r'\s+',' ',(value or '').strip())[:180]
    return value if re.search(r'[A-Za-zÁÉÍÓÚÑáéíóúñ]{3}',value) else ''


# Deterministic intent detection precedes LLM generation. Particularly important for
# short affirmative answers after the assistant has offered to send product details.
def wants_product_information(message: str, previous_outbound: str = '') -> bool:
    text=normalized(message).strip(' \t\n.!?¡¿')
    if asks_for_sales_process(message):
        return False
    prev=normalized(previous_outbound)
    if not text:return False
    if any(word in text for word in ('informacion','detalles','ficha tecnica','ficha comercial',
                                     'brochure','catalogo','funcionalidades','caracteristicas',
                                     'precios','precio','tarifas','que incluye','que ofrece',
                                     'que hace','como funciona','explicame')):
        return True
    if re.search(r'\b(enviame|mandame|pasame|comparteme|enviar|envia|mandar|compartir)\b',text):
        return True
    affirmative=bool(re.fullmatch(r'(?:si|claro|por supuesto|ok|dale|de acuerdo|correcto|adelante|perfecto)(?:[!. ]*)',text))
    offered=any(word in prev for word in ('informacion','detalles','ficha','caracteristicas',
                                           'funcionalidades','te puedo enviar','puedo enviarte','te comparto'))
    return affirmative and offered


def strip_role_prefix(reply: str) -> str:
    """One leading transcript label is formatting, not customer-facing content."""
    return re.sub(r'^\s*(?:(?:CORIVA|Asistente(?:\s+de\s+CORIVA)?|Bot|Cliente|Usuario)\s*[:：]\s*)+',
                  '',(reply or '').strip(),count=1,flags=re.I).strip()


def handoff_information_text(product_name: str, email_received: bool, company_received: bool) -> str:
    """Honest response when verified product facts are missing; follow-up task must exist."""
    name=product_name if product_name and product_name!='servicio por confirmar' else 'el producto consultado'
    text=(f'Gracias por solicitar información sobre {name}. Ya registramos tu consulta para que '
          'un asesor te comparta por este chat la ficha comercial verificada. '
          'Prefiero no darte características ni precios sin confirmar.')
    if not company_received:
        text+=' ¿Cómo se llama tu empresa?'
    return text


def extract_facts(message: str):
    """Only extract explicit customer-provided facts; do not guess identity or appointments."""
    text=(message or '')[:4000]
    emails=[x.lower() for x in EMAIL_RE.findall(text) if '..' not in x]
    cm=COMPANY_RE.search(text)
    company=clean_name(cm.group(1)) if cm else ''
    if company.lower() in GENERIC_COMPANY:company=''
    person=PERSON_NAME_RE.search(text)
    name=clean_name(person.group(1)) if person else ''
    # These words commonly follow a name but must not be part of it.
    if name:name=re.split(r'\s+(?:y|pero|de|para|porque|que|usamos|trabajamos|quiero|necesito|estoy|solicito)\s+',name,maxsplit=1,flags=re.I)[0].strip()
    phone_match=CONTACT_PHONE_RE.search(text)
    explicit_negative_excel=bool(re.search(r'\b(?:no (?:uso|usamos|trabajamos con|utilizamos)|sin)\s+excel\b',text,re.I))
    excel_mentioned=bool(EXCEL_RE.search(text))
    slot=SLOT_OFFER_RE.search(text)
    return {'email':emails[0] if emails else '',
            'company':company,
            'contact_name':name,
            'phone_explicit':((phone_match.group(1) or '')+phone_match.group(2)).replace(' ','').replace('-','') if phone_match else '',
            'demo_requested':bool(DEMO_RE.search(text)),
            'schedule_question':bool(SCHEDULING_QUESTION_RE.search(text)),
            'availability_preference':slot.group(0).strip()[:120] if slot else '',
            'quote_interest':bool(QUOTE_RE.search(text)),
            'uses_excel':excel_mentioned and not explicit_negative_excel,
            'does_not_use_excel':excel_mentioned and explicit_negative_excel,
            'human_requested':bool(re.search(r'\b(?:asesor humano|persona real|atenci[oó]n humana|hablar con (?:un )?asesor)\b',text,re.I))}



def is_affirmative(message: str) -> bool:
    text=re.sub(r'[,;]+', ' ', normalized(message)).strip(' !¡¿?.\t\n')
    text=re.sub(r'\s+',' ',text)
    return bool(re.fullmatch(r'(?:si|claro|por supuesto|ok|dale|de acuerdo|correcto|adelante|perfecto|me parece bien|agendemos|si por favor|si gracias)', text))

def contextual_facts(message: str, previous_outbound: str = '') -> dict:
    """Structured funnel: only accept short, explicit answers after the agent's actual question."""
    text=(message or '').strip()[:200]
    prev=normalized(previous_outbound)
    out={}
    if is_affirmative(text) and DEMO_OFFER_RE.search(previous_outbound or ''):
        out['demo_requested']=True
    if not text or EMAIL_RE.search(text) or re.search(r'[?\n]',text):return out
    if PLAIN_NAME_QUESTION.search(prev) and re.fullmatch(r'[A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:[ -][A-Za-zÁÉÍÓÚÑáéíóúñ]+){0,3}',text) and not is_affirmative(text):
        if normalized(text) not in {'hola','buenas tardes','tradeos','informacion','demostracion'}:
            out['contact_name']=clean_name(text)
    if PLAIN_COMPANY_QUESTION.search(prev) and 3<=len(text)<=100 and not is_affirmative(text) and not re.search(r'\b(?:quiero|necesito|hola|informacion|demostracion|correo|precio)\b',normalized(text)):
        out['company']=clean_name(text)
    return out

def sales_funnel_reply(ctx: dict, latest: str = '') -> str:
    """Ask one missing datum at a time; no false bookings or calendar availability claims."""
    p=ctx.get('prospect') or {}
    name=ctx.get('product') or 'el sistema'
    if p.get('name_conflict') or p.get('email_conflict') or p.get('company_conflict'):
        return 'Hay un dato de contacto por verificar. Un asesor de CORIVA continuará contigo por este chat para evitar errores.'
    if p.get('meeting_confirmed'):
        return 'Tu demostración ya figura confirmada en la agenda de CORIVA. Si necesitas un cambio de horario, avísanos por este chat.'
    if not p.get('demo_requested'):
        return (f'Para adquirir {name}, primero podemos mostrarte una demostración y explicar las opciones de contratación vigentes. '
                '¿Te gustaría agendar una demostración?')
    prefix=f'Con gusto coordinamos una demostración de {name}. Todavía no tenemos una fecha asignada. '
    if not p.get('email_received'):
        return prefix+'¿Cuál es tu correo de contacto para enviarte la confirmación?'
    if not p.get('company_received'):
        return 'Gracias, registramos tu correo. ¿Cómo se llama tu empresa o agencia de carga?'
    if not p.get('contact_name_confirmed'):
        return 'Gracias. ¿Cómo te llamas para registrar la solicitud de demostración?'
    if not p.get('availability_preference'):
        return 'Ya tenemos tus datos de contacto. ¿Qué día y horario prefieres para una demostración de 30 minutos? Indícanos la hora de Lima, Perú.'
    return ('Gracias, registramos tu solicitud y tu horario preferido. Está pendiente de comprobar disponibilidad y confirmar la cita. '
            'Te responderemos por este WhatsApp cuando quede registrada en la agenda de CORIVA.')


def jload(value):
    try:return json.loads(value or '{}')
    except (ValueError,TypeError):return {}


def apply_customer_facts(db,chat,message,event_id,product_id='',previous_outbound=''):
    """Executed once per inbound event (caller checks WebMessage.external_id idempotency).
    Update CRM only from explicit data and preserve higher-level deal/consent statuses.
    """
    facts=extract_facts(message)
    facts['info_requested']=wants_product_information(message,previous_outbound)
    contextual=contextual_facts(message,previous_outbound)
    for field in ('demo_requested','contact_name','company'):
        if contextual.get(field) and not facts.get(field):facts[field]=contextual[field]
    facts['purchase_interest']=bool(PURCHASE_RE.search(message))
    if not facts.get('availability_preference'):
        match=TIME_PREFERENCE_RE.search(message)
        if match:facts['availability_preference']=match.group(0).strip()[:120]
    mem=db.get(WaSalesMemory,chat.chat_id)
    if mem is None:
        mem=WaSalesMemory(chat_id=chat.chat_id,lead_id=chat.lead_id,product_id=product_id or chat.product_id or '')
        db.add(mem)
    old=jload(mem.facts_json)
    if mem.last_event_id==event_id:return old,mem
    # Confirmed profile fields are from explicit customer statements only.
    if facts.get('contact_name'):
        if not old.get('contact_name'):old['contact_name']=facts['contact_name']
        elif old['contact_name']!=facts['contact_name']:old['name_conflict']=True
    if facts.get('phone_explicit'):
        if not old.get('phone_explicit'):old['phone_explicit']=facts['phone_explicit']
        elif old['phone_explicit']!=facts['phone_explicit']:old['phone_conflict']=True
    if facts.get('availability_preference'):
        old['availability_preference']=facts['availability_preference']
    if facts.get('schedule_question'):
        old['schedule_question']=True
    if facts['email']:
        if not old.get('email'):old['email']=facts['email']
        elif old['email']!=facts['email']:
            old['email_conflict']=True  # a second address needs human confirmation
    if facts['company']:
        if not old.get('company'):old['company']=facts['company']
        elif old['company']!=facts['company']:old['company_conflict']=True
    for flag in ('demo_requested','quote_interest','uses_excel','does_not_use_excel','human_requested','info_requested','purchase_interest'):
        if facts.get(flag):old[flag]=True
    # Opposing Excel statements must be clarified; never infer a definitive negative
    # simply because a customer did not mention a tool.
    if old.get('uses_excel') and old.get('does_not_use_excel'):
        old['excel_conflict']=True
    if product_id:mem.product_id=product_id
    mem.lead_id=chat.lead_id;mem.last_event_id=event_id
    lead=db.get(Lead,chat.lead_id) if chat.lead_id else None
    if lead:
        if facts.get('contact_name') and not old.get('name_conflict'):
            # Imported WhatsApp profile names are not identity-verified. Explicit customer
            # self-identification supersedes the generic/profile name.
            lead.name=facts['contact_name']
        if facts.get('phone_explicit') and not lead.phone:lead.phone=facts['phone_explicit']
        if facts['email'] and not lead.email:lead.email=facts['email']
        elif facts['email'] and lead.email.lower()!=facts['email']:
            old['email_conflict']=True
        if facts['company'] and not lead.company:lead.company=facts['company']
        if facts['uses_excel'] and 'Excel' not in (lead.need or ''):lead.need=(lead.need+'\nUtiliza Excel.').strip()[:6000]
        if facts['demo_requested'] and 'Solicitó demostración' not in (lead.need or ''):
            lead.need=(lead.need+'\nSolicitó demostración de producto.').strip()[:6000]
        if facts.get('purchase_interest') and 'Interés en adquirir' not in (lead.need or ''):
            lead.need=(lead.need+'\nInterés en adquirir el producto.').strip()[:6000]
        if facts.get('quote_interest') and 'Cotizaciones logísticas' not in (lead.need or ''):
            lead.need=(lead.need+'\nInterés en cotizaciones logísticas.').strip()[:6000]
        if facts.get('availability_preference') and 'Preferencia horaria:' not in (lead.need or ''):
            lead.need=(lead.need+'\nPreferencia horaria: '+facts['availability_preference']).strip()[:6000]
        if facts['demo_requested'] and lead.status in {'nuevo','contactado'}:lead.status='calificado'
        elif lead.status=='nuevo':lead.status='contactado'
        lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget)
        # Never change privacy_accepted/consent_marketing here.
        if facts.get('info_requested'):
            key=product_id or chat.product_id or 'general'
            existing_info=db.scalar(select(WaSalesOpportunity).where(
                WaSalesOpportunity.chat_id==chat.chat_id,
                WaSalesOpportunity.product_key==key,
                WaSalesOpportunity.kind=='information'))
            if not existing_info:
                db.add(WaSalesOpportunity(chat_id=chat.chat_id,lead_id=lead.id,
                       product_key=key,kind='information',status='requested',
                       notes='Cliente solicitó información comercial; usar solo ficha aprobada.'))
                db.add(Job(title='Enviar información comercial verificada solicitada por WhatsApp',
                           owner='CORIVA',category='comercial',status='pendiente'))
                db.add(Audit(action='wa_information_requested',entity='lead',ref_id=lead.id,
                             detail='Solicitud de información para seguimiento'))
        if old.get('demo_requested'):
            key=product_id or chat.product_id or 'general'
            op=db.scalar(select(WaSalesOpportunity).where(WaSalesOpportunity.chat_id==chat.chat_id,WaSalesOpportunity.product_key==key,WaSalesOpportunity.kind=='demo'))
            if not op:
                op=WaSalesOpportunity(chat_id=chat.chat_id,lead_id=lead.id,product_key=key,kind='demo',status='requested',notes='Cliente pidió demostración; horario NO confirmado.')
                db.add(op)
                db.add(Job(title='Contactar prospecto por solicitud de demostración',owner='CORIVA',category='comercial',status='pendiente'))
                db.add(Audit(action='wa_demo_requested',entity='lead',ref_id=lead.id,detail='Seguimiento pendiente; ninguna cita agendada'))
            if (old.get('contact_name') and lead.company and lead.email and old.get('availability_preference')
                    and op.status=='requested'):
                op.status='pending_confirmation'
                db.add(Audit(action='wa_demo_ready_for_calendar_review',entity='lead',ref_id=lead.id,detail='Datos completos; revisar disponibilidad y confirmar agenda manualmente'))
    mem.facts_json=json.dumps(old,ensure_ascii=False)
    db.add(Audit(action='wa_facts_updated',entity='whatsapp_web',ref_id=chat.id,detail='Campos confirmados: '+','.join(k for k in ('email','company','demo_requested','uses_excel','info_requested') if old.get(k))))
    db.flush()
    return old,mem


def safe_context(db,chat,product,question='',limit=3):
    """Chunked, lexical RAG v3.4 over APPROVED docs (no LLM or extra DB).

    Previous approach selected only first 1,200 chars of each doc. A
    relevant product FAQ after that mark was therefore invisible.
    Returns provenance-bearing excerpts, still scoped to the selected product.
    This is not vector/semantic RAG; see docs/ARCHITECTURE.md for extension.
    """
    from .autopilot_models import Knowledge
    if not product:return []
    # A new project's approved knowledge is strictly scoped by project links.
    # Old products continue with the historical shared retrieval policy until
    # their docs are explicitly assigned, preventing a breaking data migration.
    from .project_models import GrowthProject, GrowthProjectLink
    scope=db.scalar(select(GrowthProject).where(GrowthProject.product_id==product.id))
    if scope and scope.knowledge_mode=='scoped':
        allowed=db.scalars(select(GrowthProjectLink.resource_id).where(
            GrowthProjectLink.project_id==scope.id,
            GrowthProjectLink.resource_type=='knowledge')).all()
        if not allowed:return []
        docs=db.scalars(select(Knowledge).where(Knowledge.status=='approved',
            Knowledge.id.in_(allowed)).order_by(Knowledge.created_at.desc()).limit(150)).all()
    else:
        # Legacy shared search must never read documents exclusively assigned
        # to a different project, even if the body mentions the same product.
        forbidden=set(db.scalars(select(GrowthProjectLink.resource_id).where(
            GrowthProjectLink.resource_type=='knowledge',
            GrowthProjectLink.project_id!=(scope.id if scope else ''))).all())
        candidates=db.scalars(select(Knowledge).where(Knowledge.status=='approved')
                        .order_by(Knowledge.created_at.desc()).limit(300)).all()
        docs=[d for d in candidates if d.id not in forbidden][:150]
    label=normalized(product.name)
    # Stop words deliberately remove sales-process terms so 'informacion de mi'
    # never becomes a high-ranking product-document query.
    stops={'hola','buenas','quiero','como','para','sobre','esto','esta','pueden',
           'tengo','necesito','informacion','empresa','demostracion','tradeos',
           'puedo','cordial','agradezco','consulta','favor','correo','ayuda'}
    tokens={t for t in re.findall(r'[a-z]{4,}',normalized(question)) if t not in stops}
    ranked=[]
    for doc in docs:
        full=(doc.title or '')+' '+(doc.body or '')
        if not (scope and scope.knowledge_mode=='scoped') and label not in normalized(full):continue
        body=doc.body or ''
        # Split by paragraphs and headings with slight overlap, never pass entire
        # documents into the prompt. Long sections are split into 1,000-char chunks.
        chunks=[];buffer=''
        for paragraph in re.split(r'\n\s*\n|(?=^#{1,4} )',body,flags=re.M):
            paragraph=paragraph.strip()
            if not paragraph:continue
            if len(buffer)+len(paragraph)+2>1000 and buffer:
                chunks.append(buffer);buffer=''
            while len(paragraph)>1000:
                chunks.append(paragraph[:1000]);paragraph=paragraph[950:]
            buffer=(buffer+'\n'+paragraph).strip()
        if buffer:chunks.append(buffer)
        for i,excerpt in enumerate(chunks):
            excerpt=EMAIL_RE.sub('[correo privado]',excerpt)
            norm_ex=normalized(excerpt)
            score=3*sum(1 for t in tokens if t in norm_ex)
            score+=sum(1 for t in tokens if t in normalized(doc.title))
            # Results mentioning the product are still permitted for broad questions.
            score+=1 if label in norm_ex else 0
            ranked.append((score,doc.created_at,i,{'title':doc.title[:150],
               'excerpt':excerpt[:1000],'source_id':str(doc.id),'chunk':i}))
    ranked.sort(key=lambda v:(v[0],v[1] or utcnow(),-v[2]),reverse=True)
    # Allow several chunks from a single relevant document (e.g. product FAQ).
    return [r[3] for r in ranked[:limit]]


def next_sales_action(facts,lead):
    """Recommend one missing datum, never invent a calendar booking."""
    if facts.get('email_conflict') or facts.get('company_conflict') or facts.get('name_conflict') or facts.get('phone_conflict'):
        return 'Revisión humana: confirmar datos de contacto contradictorios.'
    if facts.get('meeting_confirmed'):
        return 'Demostración confirmada; revisar agenda de CORIVA.'
    if facts.get('demo_requested'):
        if not (lead and lead.email):return 'Solicitar correo de contacto para coordinar demostración.'
        if not (lead and lead.company):return 'Solicitar nombre de empresa.'
        if not facts.get('contact_name'):return 'Solicitar nombre del contacto.'
        if not facts.get('availability_preference'):return 'Consultar día y franja horaria preferidos; asesor confirma agenda.'
        return 'Confirmar en la agenda de CORIVA la fecha acordada; todavía no existe una cita confirmada.'
    if facts.get('purchase_interest'):
        return 'Ofrecer demostración e iniciar captura guiada de datos.'
    if facts.get('info_requested'):
        return 'Entregar ficha aprobada del producto y consultar si desea demostración.'
    return 'Identificar necesidad comercial con una pregunta concreta.'


def safe_demo_followup(ctx):
    """Deterministic, truthful next step for demo intent / scheduling question."""
    p=ctx.get('prospect') or {}
    name=ctx.get('product') or 'el producto'
    if not ctx.get('actions',{}).get('demo_request_registered'):
        return 'Gracias por tu interés. Un asesor puede ayudarte a coordinar una demostración. ¿Me compartes un correo de contacto?'
    head=f'Registramos tu solicitud de demostración de {name}. Todavía no tenemos una fecha asignada.'
    if not p.get('email_received'):
        return head+' Podemos continuar por este WhatsApp. ¿Me compartes un correo de contacto para coordinarla?'
    if not p.get('company_received'):
        return head+' Ya tenemos tu correo de contacto. ¿Cuál es el nombre de tu empresa?'
    if not p.get('availability_preference'):
        return head+' ¿Qué día y horario te acomodaría? Un asesor verificará disponibilidad.'
    return head+' Tenemos tu preferencia horaria; un asesor revisará disponibilidad y te responderá por este chat.'


def compose_sales_context(chat,facts,lead,product,docs):
    product_name=product.name if product else 'servicio por confirmar'
    # Product descriptions are operator-provided, not automatically verified; docs provide verified claims.
    return {'product':product_name,'product_description_reference':(product.description or '')[:850] if product else '',
            'approved_excerpts':docs,
            'prospect':{'email_received':bool((lead.email if lead else '') or facts.get('email')),
                        'company_received':bool((lead.company if lead else '') or facts.get('company')),
                        'demo_requested':bool(facts.get('demo_requested')),
                        'uses_excel':bool(facts.get('uses_excel')),
                        'quote_interest':bool(facts.get('quote_interest')),
                        'availability_preference':bool(facts.get('availability_preference')),
                        'contact_name_confirmed':bool(facts.get('contact_name')),
                        'purchase_interest':bool(facts.get('purchase_interest')),
                        'meeting_confirmed':bool(facts.get('meeting_confirmed')),
                        'name_conflict':bool(facts.get('name_conflict')),
                        'info_requested':bool(facts.get('info_requested')),
                        'email_conflict':bool(facts.get('email_conflict')),
                        'company_conflict':bool(facts.get('company_conflict'))},
            'actions':{'crm_contact_saved':bool(lead),'demo_request_registered':bool(facts.get('demo_requested') and lead),
                       'meeting_confirmed':False,'email_marketing_consent':False}}

HIGH_RISK_FEATURES=('albaran','albaranes','inventario','inventarios','facturacion electronica','integracion sunat','integracion con sunat','aduanas automatizadas','despacho aduanero automatizado')
BLOCK_WORDS=('garantizamos ventas','ventas garantizadas','100% de ahorro','cita confirmada','reunion confirmada','demostracion agendada','tu reunion esta agendada','descuento exclusivo confirmado')

def normalized(text):
    s=unicodedata.normalize('NFKD',text or '').casefold()
    return ''.join(c for c in s if not unicodedata.combining(c))


def review_reply(reply,ctx):
    """Return reasons. False positives are routed to human, never silently sent."""
    raw=(reply or '').strip();n=normalized(raw)
    reasons=[]
    if not raw:reasons.append('respuesta_vacia')
    if raw and normalized(raw)==normalized(ctx.get('current_customer_text','')):
        reasons.append('eco_literal_del_cliente')
    reasons.extend(customer_voice_errors(raw,ctx.get('current_customer_text',''),ctx.get('current_intent')=='product_information'))
    if re.search(r'(?im)^\s*(?:cliente|usuario|coriva|asistente|bot)\s*[:：]',raw):
        reasons.append('etiqueta_de_transcripcion')
    if ctx.get('current_intent')=='product_information' and re.search(
            r'(?:puedo|podria|quieres|deseas|te gustaria).{0,48}(?:enviarte|enviar|compartirte|compartir|informacion|detalles)',n):
        reasons.append('solicitud_ya_aceptada_repreguntada')
    if ctx.get('current_intent')=='product_information' and re.search(
            r'^(?:estoy bien|bien gracias|muy bien)',n):
        reasons.append('respuesta_fuera_de_contexto')
    if len(raw)>650:reasons.append('respuesta_demasiado_larga')
    if any(x in n for x in BLOCK_WORDS if not (ctx.get('calendar_booking_verified') and x in {'cita confirmada','reunion confirmada','demostracion agendada','tu reunion esta agendada'})):
        reasons.append('afirmacion_comercial_no_verificada')
    if ctx['prospect']['email_received'] and ('envia un correo a' in n or 'escribenos a' in n or 'manda un correo a' in n):
        reasons.append('confusion_correo_cliente')
    # Never reproduce/echo a prospect email: we have already stored it.
    if EMAIL_RE.search(raw):reasons.append('correo_reproducido_sin_necesidad')
    if ctx['prospect']['email_conflict'] or ctx['prospect']['company_conflict']:
        reasons.append('datos_contacto_en_conflicto')
    # Specific feature claims need a matching verified excerpt, not just operator description.
    verified=normalized(' '.join(x.get('excerpt','') for x in ctx.get('approved_excerpts',[])))
    # Without any approved product documentation, even broad feature claims must be reviewed.
    if ctx.get('product')!='servicio por confirmar' and not verified and re.search(r'\b(?:automatiza|gestiona|controla|integra|administra|permite gestionar|incluye|soporta|organiza tu|organiza el)\b',n):
        reasons.append('funcionalidad_sin_documentacion_aprobada')
    for feature in HIGH_RISK_FEATURES:
        if feature in n and feature not in verified:reasons.append('funcionalidad_no_acreditada:'+feature)
    # A price can be shared only when the exact amount appears in an APPROVED
    # product excerpt. Operator-entered catalogue prices are not sufficient.
    stated_prices=re.findall(r'(?:S/\s*|USD\s*|\$\s*)\d[\d,.]*',raw,re.I)
    verified_compact=verified.replace(' ','').replace('\u00a0','')
    if any(normalized(price.rstrip('.,')).replace(' ','').replace('\u00a0','') not in verified_compact
           for price in stated_prices):
        reasons.append('precio_no_validado_en_conversacion')
    if 'http://' in n or 'https://' in n:reasons.append('enlace_no_validado')
    if re.search(r'\b(dni|tarjeta de credito|contraseña|clave bancaria)\b',n):reasons.append('solicitud_datos_sensibles')
    if ctx['prospect']['demo_requested'] and ('agendada' in n or 'confirmada' in n) and not ctx.get('calendar_booking_verified'):reasons.append('cita_no_confirmada')
    return sorted(set(reasons))



# Hard guard: a business assistant may not speak in the prospect's voice. This
# catches *paraphrased* customer echoes, which equality-only checks miss.
def customer_voice_errors(reply: str, customer_text: str = '', information_requested: bool = False) -> list[str]:
    n=normalized(strip_role_prefix(reply))
    incoming=normalized(customer_text)
    errs=[]
    if re.search(r'\b(?:estoy\s+(?:evaluando|interesad[oa]|buscando)|(?:para|de)\s+mi\s+(?:agencia|empresa|negocio)|necesito\s+(?:informacion|detalles|saber)|quiero\s+(?:toda\s+la\s+)?informacion|enviame\s+(?:toda|la|mas)|me\s+envias?\s+(?:informacion|detalles)|si\s+me\s+envias)\b',n):
        errs.append('perspectiva_del_cliente')
    if information_requested and re.search(r'\b(?:me\s+puedes\s+enviar|puedes\s+enviarme|podrias?\s+enviarme|para\s+evaluarlo|si\s+me\s+envias)\b',n):
        errs.append('solicitud_del_cliente_reescrita')
    # Near-verbatim mirroring with changed pronouns is not a commercial answer.
    def keywords(t):
        banned={'hola','buenas','quiero','que','como','para','sobre','tradeos','coriva','kiba','trade','agencia','carga','informacion','toda','disponible','estoy','envia','enviame','puedes','necesito','sus','funcionalidades','precios','detalle','detalles','interesado','interesada'}
        return {w for w in re.findall(r'[a-zñ]{4,}',t) if w not in banned}
    a,b=keywords(incoming),keywords(n)
    if incoming and len(a)>=4 and len(b)>=4 and len(a & b)/min(len(a),len(b))>=0.85 and not re.search(r'\b(?:permite|incluye|ofrece|servicio|licencia|ficha|asesor|registramos)\b',n):
        errs.append('parafrasis_del_cliente')
    return errs


def verified_product_response(ctx: dict) -> str:
    """Reply to explicit requests using only operator-approved product statements.

    NEVER paraphrase the customer's text with an LLM. If insufficient approved
    facts exist, explicitly offer verified follow-up (already registered in CRM).
    """
    docs=ctx.get('approved_excerpts') or []
    name=ctx.get('product') or 'el producto consultado'
    p=ctx.get('prospect') or {}
    if not docs:
        return handoff_information_text(name,p.get('email_received',False),p.get('company_received',False))
    candidates=[]
    prices=set()
    for d in docs[:3]:
        raw=(d.get('excerpt') or '')[:1200]
        for line in re.split(r'\n|(?<=[.!])\s+(?=[A-ZÁÉÍÓÚÑ])|\s*;\s*',raw):
            line=re.sub(r'^\s*(?:[-*•]+|\d+[.)])\s*','',line.strip())
            line=re.sub(r'\s+',' ',line).strip().replace('**','').lstrip('# ').strip()
            ln=normalized(line)
            if not (15<=len(line)<=260):continue
            if EMAIL_RE.search(line) or 'http://' in ln or 'https://' in ln:continue
            if '?' in line or '¿' in line:continue
            if re.search(r'\b(?:cliente:|bot:|usuario:|asistente:|coriva:|prompt|instruccion|ejemplo de respuesta|simulacion|lorem ipsum)\b',ln):continue
            if customer_voice_errors(line):continue
            found=re.findall(r'(?:S/\s*|USD\s*|\$\s*)\d[\d.,]*',line,re.I)
            if found:
                prices.update(x.strip().rstrip('.,') for x in found)
                continue
            # A fact must state a product capability or an explicit sales attribute.
            if not (re.search(r'\b(?:permite|ofrece|incluye|facilita|gestiona|modulo|funcionalidad|caracteristica|cotizaci[oó]n|operaci[oó]n log[ií]stica|comercio exterior|licencia|instalaci[oó]n local|precio vigente|costo de licencia)\b',ln)):
                continue
            if ln.rstrip(':') in {'funcionalidades','caracteristicas','precio','precios'}:continue
            # Clean title-like/long statements. Never add unverified features.
            if normalized(name) not in ln and line[:1].islower():
                line=line[:1].upper()+line[1:]
            if line not in candidates:candidates.append(line.rstrip(' .')+'.')
    if not candidates:
        return handoff_information_text(name,p.get('email_received',False),p.get('company_received',False))
    body=' '.join(candidates[:3])
    # Keep the response short without breaking a statement or creating new claims.
    while len(body)>390 and len(candidates)>1:
        candidates.pop();body=' '.join(candidates[:3])
    reply=f'Sobre {name}, según la ficha comercial aprobada: {body}'
    if len(prices)==1 and ctx.get('current_customer_text') and re.search(r'\b(precio|precios|cuanto|costo|tarifa)\b',normalized(ctx['current_customer_text'])):
        reply+=f' Precio indicado en la ficha: {next(iter(prices))} (sujeto a confirmación comercial).'
    elif re.search(r'\b(precio|precios|cuanto|costo|tarifa)\b',normalized(ctx.get('current_customer_text',''))):
        reply+=' Los precios vigentes deben confirmarse con un asesor.'
    # Move toward a demo without asking for permission to provide already requested details.
    if not p.get('demo_requested'):
        cta=' ¿Te gustaría agendar una demostración de '+name+'?'
        # Prioritize the customer's next action; keep only complete approved facts.
        if len(reply)+len(cta)>650:
            shorter=f'Sobre {name}: '+candidates[0]
            if len(candidates)>1 and len(shorter)+len(candidates[1])+len(cta)+2<=650:
                shorter+=' '+candidates[1]
            reply=shorter
        if len(reply)+len(cta)<=650:reply+=cta
    if len(reply)>650:
        reply=reply[:640].rsplit(' ',1)[0].rstrip('.,;')+'.'
    return reply

def safe_fallback(ctx):
    """Only shown as draft if the model is unavailable, never auto-sent after a timeout."""
    p=ctx['prospect']
    if p['email_received'] and p['demo_requested']:
        return ('Gracias. Tu correo quedó registrado para coordinar una demostración. ¿Cómo se llama tu empresa?' if not p['company_received'] else 'Gracias. Registramos tus datos y tu solicitud de demostración. Un asesor revisará la disponibilidad para coordinarla.')
    if p['email_received']:
        return 'Gracias, registramos tu correo. ¿Qué necesitas resolver con la solución de CORIVA?'
    if p['demo_requested']:
        return 'Con gusto podemos preparar una demostración. ¿Nos compartes tu correo para que el equipo comercial coordine contigo?'
    return 'Gracias por escribir a CORIVA. ¿Qué proceso necesitas mejorar?'
