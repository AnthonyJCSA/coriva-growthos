"""Google Calendar OAuth + verified booking for the CORIVA WhatsApp sales funnel.

Only a successfully inserted Google event is a confirmed appointment. All
external traffic uses the authorized owner's Google OAuth refresh token.
"""
from __future__ import annotations
import base64
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, time, date
from urllib.parse import urlencode, quote
from zoneinfo import ZoneInfo
import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from .config import settings
from .models import Meeting, Lead, Audit
from .whatsapp_web_models import WebPreference
from .wa_sales_models import WaSalesMemory, WaSalesOpportunity

LIMA=ZoneInfo('America/Lima')
SCOPE='https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.events.freebusy'
GOOGLE='https://www.googleapis.com/calendar/v3'
LOCAL_HOURS=(9,19)

class CalendarError(Exception):
    pass

def configuration_ready():
    s=settings()
    return bool(s.google_calendar_oauth_client_id and s.google_calendar_oauth_client_secret
                and s.google_calendar_oauth_redirect_uri and len(s.google_calendar_encryption_key)>=32)

def _fernet():
    s=settings()
    if len(s.google_calendar_encryption_key)<32:
        raise CalendarError('Configura una clave de cifrado de Google Calendar antes de conectar')
    digest=hashlib.sha256(s.google_calendar_encryption_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))

def _pref(db,key):
    p=db.get(WebPreference,key)
    if not p:return {}
    try:return json.loads(p.value or '{}')
    except (ValueError,TypeError):return {}

def _save(db,key,data):
    row=db.get(WebPreference,key)
    if row is None:
        row=WebPreference(key=key,value='{}');db.add(row)
    row.value=json.dumps(data,ensure_ascii=False)
    db.flush()

def is_connected(db):
    p=_pref(db,'google_calendar_oauth_token')
    return bool(configuration_ready() and p.get('refresh_token_encrypted'))

def oauth_start(db):
    if not configuration_ready():raise CalendarError('Configura credenciales OAuth y clave de cifrado en .env')
    state=secrets.token_urlsafe(36)
    _save(db,'google_calendar_oauth_pending',{'state_hash':hashlib.sha256(state.encode()).hexdigest(),
                                              'expires_at':(datetime.now(LIMA)+timedelta(minutes=10)).isoformat()})
    db.commit()
    params={'client_id':settings().google_calendar_oauth_client_id,
            'redirect_uri':settings().google_calendar_oauth_redirect_uri,
            'response_type':'code','scope':SCOPE,'access_type':'offline','prompt':'consent',
            'include_granted_scopes':'false','state':state}
    return 'https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(params)

async def oauth_finish(db,state,code):
    pending=_pref(db,'google_calendar_oauth_pending')
    if not pending or not state or not secrets.compare_digest(pending.get('state_hash',''),hashlib.sha256(state.encode()).hexdigest()):
        raise CalendarError('Solicitud OAuth no válida o ya usada')
    expires=datetime.fromisoformat(pending['expires_at'])
    if datetime.now(LIMA)>expires:raise CalendarError('Autorización vencida; vuelve a conectar desde GrowthOS')
    _save(db,'google_calendar_oauth_pending',{})
    db.commit()  # one-time state, even if token exchange fails
    s=settings()
    async with httpx.AsyncClient(timeout=20) as client:
        try:r=await client.post('https://oauth2.googleapis.com/token',data={
            'client_id':s.google_calendar_oauth_client_id,
            'client_secret':s.google_calendar_oauth_client_secret,
            'redirect_uri':s.google_calendar_oauth_redirect_uri,
            'code':code,'grant_type':'authorization_code'})
        except httpx.HTTPError as exc:raise CalendarError('Google no respondió a la autorización') from exc
    if r.status_code!=200:raise CalendarError('Google rechazó el intercambio OAuth')
    token=r.json()
    refresh=token.get('refresh_token')
    if not refresh:raise CalendarError('Google no devolvió refresh token; vuelve a autorizar con acceso offline')
    scopes=set((token.get('scope') or '').split())
    if scopes and not set(SCOPE.split()).issubset(scopes):
        raise CalendarError('La cuenta no concedió los permisos requeridos de Calendar')
    _save(db,'google_calendar_oauth_token',{'refresh_token_encrypted':_fernet().encrypt(refresh.encode()).decode(),
                                            'connected_at':datetime.now(LIMA).isoformat(),
                                            'scopes':list(scopes)})
    db.add(Audit(action='google_calendar_oauth_connected',entity='integration',ref_id='calendar',detail='Cuenta autorizó disponibilidad y creación de reuniones'))
    db.commit()

def disconnect(db):
    _save(db,'google_calendar_oauth_token',{})
    db.add(Audit(action='google_calendar_disconnected',entity='integration',ref_id='calendar',detail='Token local eliminado; revocar también en la cuenta Google si aplica'))
    db.commit()

async def _access_token(db):
    stored=_pref(db,'google_calendar_oauth_token')
    encrypted=stored.get('refresh_token_encrypted')
    if not encrypted:raise CalendarError('Google Calendar no está conectado en GrowthOS')
    try:refresh=_fernet().decrypt(encrypted.encode()).decode()
    except (InvalidToken,ValueError) as exc:raise CalendarError('No se pudo descifrar la conexión; reconecta Google') from exc
    s=settings()
    async with httpx.AsyncClient(timeout=20) as client:
        try:r=await client.post('https://oauth2.googleapis.com/token',data={
            'client_id':s.google_calendar_oauth_client_id,'client_secret':s.google_calendar_oauth_client_secret,
            'refresh_token':refresh,'grant_type':'refresh_token'})
        except httpx.HTTPError as exc:raise CalendarError('No se pudo actualizar la sesión de Google') from exc
    if r.status_code!=200:raise CalendarError('Google no permitió renovar el acceso; reconecta la cuenta')
    access=r.json().get('access_token')
    if not access:raise CalendarError('La respuesta OAuth de Google no tiene access_token')
    return access

def _calendar_id():
    return settings().google_calendar_id or 'primary'

def _datetime(dt):
    if dt.tzinfo is None:raise CalendarError('Las fechas de Calendar requieren zona horaria')
    return dt.isoformat()

async def busy_periods(db,start,end):
    """Fail closed on missing permissions or API errors. Output aware datetime ranges."""
    if not(start.tzinfo and end.tzinfo and end>start):raise CalendarError('Intervalo de consulta de calendario inválido')
    token=await _access_token(db)
    cid=_calendar_id()
    payload={'timeMin':_datetime(start),'timeMax':_datetime(end),
             'timeZone':'America/Lima','items':[{'id':cid}]}
    async with httpx.AsyncClient(timeout=25) as client:
        try:r=await client.post(GOOGLE+'/freeBusy',headers={'Authorization':'Bearer '+token},json=payload)
        except httpx.HTTPError as exc:raise CalendarError('No se pudo consultar disponibilidad de Google') from exc
    if r.status_code!=200:raise CalendarError('Google no autorizó consultar disponibilidad (HTTP '+str(r.status_code)+')')
    all_calendars=r.json().get('calendars',{})
    calendar=all_calendars.get(cid)
    if calendar is None and cid=='primary' and len(all_calendars)==1:
        calendar=next(iter(all_calendars.values()))
    if not isinstance(calendar,dict) or calendar.get('errors'):
        raise CalendarError('Google no devolvió disponibilidad válida para el calendario seleccionado')
    result=[]
    for block in calendar.get('busy',[]):
        try:result.append((datetime.fromisoformat(block['start'].replace('Z','+00:00')),
                           datetime.fromisoformat(block['end'].replace('Z','+00:00'))))
        except (TypeError,ValueError,KeyError) as exc:raise CalendarError('Google devolvió intervalos de ocupación inválidos') from exc
    return result

def overlaps(start,end,periods):
    return any(start<b and end>a for a,b in periods)

def local_busy(db,start,end):
    # GrowthOS stores naive local wall time. Do not mix with UTC for this legacy model.
    naivestart=start.astimezone(LIMA).replace(tzinfo=None)
    naiveend=end.astimezone(LIMA).replace(tzinfo=None)
    data=db.scalars(select(Meeting).where(Meeting.start_at>=naivestart-timedelta(days=1),
                                          Meeting.start_at<naiveend)).all()
    return [(m.start_at.replace(tzinfo=LIMA),(m.start_at+timedelta(minutes=m.duration_minutes)).replace(tzinfo=LIMA)) for m in data]

def business_time(start,duration=30):
    here=start.astimezone(LIMA)
    end=here+timedelta(minutes=duration)
    return (here.weekday()<5 and here.hour>=LOCAL_HOURS[0] and end.date()==here.date()
            and (end.hour<LOCAL_HOURS[1] or (end.hour==LOCAL_HOURS[1] and end.minute==0)))

async def available_slots(db,now=None,days=14,max_slots=3,duration=30):
    now=now or datetime.now(LIMA)
    here=now.astimezone(LIMA)
    start=here+timedelta(hours=2)
    finish=here+timedelta(days=days)
    busy=await busy_periods(db,start,finish)
    result=[]
    for i in range(days+1):
        d=(here+timedelta(days=i)).date()
        if d.weekday()>=5:continue
        for hour in (10,11,15,16):
            candidate=datetime.combine(d,time(hour),tzinfo=LIMA)
            end=candidate+timedelta(minutes=duration)
            if candidate<=start or end>finish:continue
            if overlaps(candidate,end,busy) or overlaps(candidate,end,local_busy(db,candidate,end)):continue
            result.append(candidate)
            if len(result)>=max_slots:return result
    return result

_WEEKDAYS={'lunes':0,'martes':1,'miercoles':2,'jueves':3,'viernes':4,'sabado':5,'domingo':6}

def _norm(text):
    import unicodedata
    s=unicodedata.normalize('NFKD',text or '').casefold()
    return ''.join(c for c in s if not unicodedata.combining(c))

def parse_preference(text,now=None):
    """Parse unambiguous Spanish future day+time, or refuse to guess AM/PM."""
    now=(now or datetime.now(LIMA)).astimezone(LIMA)
    s=_norm(text).replace('p. m.','pm').replace('a. m.','am').replace('p.m.','pm').replace('a.m.','am')
    day=None
    iso=re.search(r'\b(20\d\d)-(\d{1,2})-(\d{1,2})\b',s)
    dmy=re.search(r'\b(\d{1,2})/(\d{1,2})(?:/(20\d\d))?\b',s)
    try:
        if iso:day=date(int(iso[1]),int(iso[2]),int(iso[3]))
        elif dmy:day=date(int(dmy[3] or now.year),int(dmy[2]),int(dmy[1]))
    except ValueError:return None
    if day is None:
        if 'pasado manana' in s:day=(now+timedelta(days=2)).date()
        elif 'manana' in s:day=(now+timedelta(days=1)).date()
        elif 'hoy' in s:day=now.date()
        else:
            match=next((value for word,value in _WEEKDAYS.items() if re.search(r'\b'+word+r'\b',s)),None)
            if match is None:return None
            delta=(match-now.weekday())%7
            day=(now+timedelta(days=delta)).date()
    # An explicit clock marker is mandatory; do not interpret the date as a time.
    clock=re.search(r'\b(?:a\s+las?\s+|a\s+la\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b',s)
    if not clock:
        clock=re.search(r'\ba\s+las?\s+(\d{1,2}):(\d{2})\b',s)
    if not clock:return None
    h=int(clock[1]);mi=int(clock[2] or 0)
    if clock.lastindex>=3 and clock[3]:
        if not(1<=h<=12):return None
        h=(h%12)+(12 if clock[3]=='pm' else 0)
    if h>=24 or mi>=60:return None
    candidate=datetime.combine(day,time(h,mi),tzinfo=LIMA)
    if candidate<=now+timedelta(hours=2) and not (iso or dmy):
        # Weekday without year refers to the next future occurrence.
        if 'hoy' not in s and 'manana' not in s and 'pasado manana' not in s:
            candidate+=timedelta(days=7)
    return candidate

def selected_slot(text,offered):
    n=_norm(text).strip().strip(' .!')
    m=re.fullmatch(r'(?:opcion\s*)?([1-3])',n)
    if not m:
        for t,i in (('primera',0),('segunda',1),('tercera',2),('la primera',0),('la segunda',1),('la tercera',2)):
            if n==t:m=str(i+1);break
    if m:
        idx=(int(m.group(1)) if hasattr(m,'group') else int(m))-1
        if idx<len(offered):
            try:return datetime.fromisoformat(offered[idx]).astimezone(LIMA)
            except (ValueError,TypeError):return None
    return None

def label_slot(dt):
    days=['lunes','martes','miércoles','jueves','viernes','sábado','domingo']
    local=dt.astimezone(LIMA)
    return f'{days[local.weekday()]} {local:%d/%m} a las {local:%H:%M}'

async def confirm_google_booking(db,op,lead,mem,start,duration=30):
    """No local confirmation unless Google accepted the event ID."""
    if op.status=='scheduled':return {'status':'already_scheduled','event_id':None}
    if not is_connected(db):raise CalendarError('Google Calendar todavía no está conectado')
    if not business_time(start,duration) or start<datetime.now(LIMA)+timedelta(minutes=10):
        raise CalendarError('El horario está fuera del horario comercial o en el pasado')
    end=start+timedelta(minutes=duration)
    cid=_calendar_id()
    token=await _access_token(db)
    # Deterministic provider ID makes a retry safe if Google created the event
    # but the local transaction or HTTP response did not complete.
    event_id='c'+hashlib.sha256(op.id.encode()).hexdigest()[:30]
    title='Demostración CORIVA TradeOS'
    from .v3_models import V3Product
    product=db.get(V3Product,op.product_key)
    if product:title='Demostración '+product.name[:100]
    url=GOOGLE+'/calendars/'+quote(cid,safe='')+'/events'
    headers={'Authorization':'Bearer '+token}
    event=None
    async with httpx.AsyncClient(timeout=25) as client:
        try:existing=await client.get(url+'/'+event_id,headers=headers)
        except httpx.HTTPError as exc:raise CalendarError('No se pudo revisar un posible evento ya creado') from exc
        if existing.status_code==200:
            event=existing.json()
        elif existing.status_code!=404:
            raise CalendarError('Google no permitió comprobar la idempotencia de esta reserva')
    if event is None:
        busy=await busy_periods(db,start,end)
        if overlaps(start,end,busy) or overlaps(start,end,local_busy(db,start,end)):
            return {'status':'busy','event_id':None}
        payload={'id':event_id,'summary':title,
                 'description':'Demostración solicitada por WhatsApp. Contacto y empresa registrados en GrowthOS.',
                 'start':{'dateTime':_datetime(start),'timeZone':'America/Lima'},
                 'end':{'dateTime':_datetime(end),'timeZone':'America/Lima'},
                 'transparency':'opaque'}
        async with httpx.AsyncClient(timeout=25) as client:
            try:r=await client.post(url,headers=headers,json=payload)
            except httpx.HTTPError as exc:raise CalendarError('No se pudo confirmar la creación del evento de Google') from exc
            if r.status_code==409:
                try:existing=await client.get(url+'/'+event_id,headers=headers)
                except httpx.HTTPError as exc:raise CalendarError('No se pudo verificar el evento existente') from exc
                if existing.status_code!=200:raise CalendarError('Conflicto con un evento Google no verificable')
                event=existing.json()
            elif r.status_code in (200,201):event=r.json()
            else:raise CalendarError('Google rechazó la creación de la cita (HTTP '+str(r.status_code)+')')
    if event.get('status')=='cancelled' or not event.get('start',{}).get('dateTime'):
        raise CalendarError('El evento de Google está cancelado o no tiene fecha')
    try:provider_start=datetime.fromisoformat(event['start']['dateTime'].replace('Z','+00:00'))
    except (ValueError,TypeError) as exc:raise CalendarError('Google devolvió una fecha inválida') from exc
    if provider_start!=start:raise CalendarError('Ya existe una reserva para esta oportunidad en otra fecha')
    if event.get('id')!=event_id:raise CalendarError('Google no confirmó el ID esperado del evento')
    start_local=start.astimezone(LIMA).replace(tzinfo=None)
    meeting=Meeting(lead_id=lead.id,title=title,start_at=start_local,duration_minutes=duration,status='google_calendar',google_event_id=event_id)
    db.add(meeting);db.flush()
    op.status='scheduled';op.notes=f'Google Calendar: {label_slot(start)}; meeting_id={meeting.id}; event_id={event_id}'
    lead.status='reunion'
    old=json.loads(mem.facts_json or '{}');old.update({'meeting_confirmed':True,'meeting_at':start.isoformat(),'google_event_id':event_id,'offered_slots':[]})
    mem.facts_json=json.dumps(old,ensure_ascii=False)
    db.add(Audit(action='wa_google_calendar_auto_scheduled',entity='meeting',ref_id=meeting.id,detail='Evento verificado por Google; confirmación por WhatsApp pendiente de envío'))
    db.commit()
    return {'status':'scheduled','event_id':event_id,'meeting_id':meeting.id}

async def auto_demo_reply(db,chat,ctx,latest):
    """Return (reply, booked). Called after CRM fact extraction committed."""
    p=ctx['prospect'];fact=p
    if not fact.get('demo_requested'):
        return None,False
    from .wa_sales_engine import sales_funnel_reply,jload
    if not p.get('email_received') or not p.get('company_received') or not p.get('contact_name_confirmed'):
        return sales_funnel_reply(ctx,latest),False
    if not is_connected(db):
        return ('Ya tengo tus datos para la demostración. Todavía debemos conectar la agenda de Google para ofrecerte un horario confirmado. Un asesor continuará contigo por este chat.'),False
    mem=db.get(WaSalesMemory,chat.chat_id)
    old=jload(mem.facts_json) if mem else {}
    op=db.scalar(select(WaSalesOpportunity).where(WaSalesOpportunity.chat_id==chat.chat_id,
        WaSalesOpportunity.kind=='demo',WaSalesOpportunity.product_key==(mem.product_id if mem and mem.product_id else (chat.product_id or 'general'))))
    lead=db.get(Lead,chat.lead_id) if chat.lead_id else None
    if not op or not mem or not lead:return ('Registramos tu solicitud. Un asesor revisará los datos de contacto para coordinarla.'),False
    if op.status=='scheduled':return 'Tu demostración ya figura registrada en Google Calendar. Si necesitas cambiar el horario, puedo derivarte con un asesor.',True
    if any(old.get(x) for x in ('name_conflict','company_conflict','email_conflict')):
        return 'Hay datos de contacto por aclarar. Un asesor de CORIVA continuará contigo por este WhatsApp.',False
    offered=old.get('offered_slots') or []
    chosen=selected_slot(latest,offered) or parse_preference(latest)
    if chosen and business_time(chosen) and chosen>=datetime.now(LIMA)+timedelta(minutes=10):
        try:
            result=await confirm_google_booking(db,op,lead,mem,chosen)
            if result['status']=='scheduled':
                ctx['prospect']['meeting_confirmed']=True
                ctx['calendar_booking_verified']=True
                return ('¡Listo! Tu demostración de '+ctx['product']+' quedó registrada en Google Calendar para el '+label_slot(chosen)+' (hora de Lima). Te esperamos; si necesitas cambiarla, escríbenos por aquí.'),True
        except CalendarError:
            # Provider failed: no appointment is confirmed. A human must inspect
            # access/error before offering the same appointment again.
            return 'Google Calendar no confirmó la reserva de ese horario. Tu solicitud sigue pendiente y un asesor verificará la disponibilidad.',False
    try:available=await available_slots(db)
    except CalendarError:
        return 'Todavía no puedo consultar horarios libres en Google Calendar. Tu solicitud sigue registrada y la revisará un asesor; no hay una cita confirmada.',False
    if not available:return 'No encontré horarios disponibles en los próximos 14 días. Tu solicitud sigue pendiente y un asesor te propondrá una alternativa.',False
    old['offered_slots']=[x.isoformat() for x in available]
    mem.facts_json=json.dumps(old,ensure_ascii=False)
    db.commit()
    description='; '.join(f'{i+1}) {label_slot(x)}' for i,x in enumerate(available))
    return ('Gracias por tu interés. Tengo estos horarios libres para una demostración de 30 minutos (hora de Lima): '+description+'. Responde 1, 2 o 3 para reservar uno.'),False
