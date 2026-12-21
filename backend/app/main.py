"""CORIVA GrowthOS internal-first backend.
Publishing, messaging and ad spending require explicit approval; external connection is optional.
"""
from __future__ import annotations
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict
from pathlib import Path
import csv, io, json, os, secrets, time
import httpx
from fastapi import FastAPI, Depends, HTTPException, Header, Request, UploadFile, File, Body
from fastapi.responses import StreamingResponse, PlainTextResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field
from .config import settings
from .db import Base,engine,session,SessionLocal
from .models import Business,Lead,Campaign,Creative,Touch,Meeting,Metric,Asset,Job,Audit,utcnow
from .agents import REGISTRY,run_agent,profile_dict,score_lead,reply_to_lead
from .integrations import availability,verify_signature,whatsapp_send,meta_create_paused,meta_insights,google_ads_insights,create_calendar_event,IntegrationError
from .video import render_clips,VideoError
from .v3_api import router as v3_router, seed_v3
from .whatsapp_web_api import router as wa_router
from .model_hub import router as model_router
from .whatsapp_web_models import WebChat,WebMessage,WebPreference
from .wa_sales_models import WaSalesMemory,WaSalesOpportunity,WaSalesReview
from .artwork import render_post
from .projects_api import router as projects_router, bootstrap_projects
from .project_models import GrowthProject, GrowthProjectLink

@asynccontextmanager
async def lifespan(app:FastAPI):
 if len(settings().app_api_key)<20: raise RuntimeError('APP_API_KEY obligatorio, mínimo 20 caracteres. Ejecuta scripts/setup.ps1.')
 Base.metadata.create_all(bind=engine)
 with SessionLocal() as db:
  if not db.get(Business,1): db.add(Business(id=1));db.commit()
  seed_v3(db)
  bootstrap_projects(db)
  from .migration50 import migrate
  migrate(db)
  from .ops51 import migrate as migrate_ops
  migrate_ops(db)
  from .autonomous52 import migrate as migrate_autonomous
  migrate_autonomous(db)
 yield

app=FastAPI(title='CORIVA GrowthOS',version='3.4.0',docs_url='/api/docs',openapi_url='/api/openapi.json',lifespan=lifespan)
from .autopilot_api import router as autopilot_router
app.include_router(autopilot_router)
app.include_router(v3_router)
app.include_router(projects_router)
app.include_router(wa_router)
app.include_router(model_router)
from .agent41 import router as agent41_router
app.include_router(agent41_router)
from .payments41 import router as payments41_router
app.include_router(payments41_router)
from .commerce50 import router as commerce50_router
app.include_router(commerce50_router)
from .ops51 import router as ops51_router
app.include_router(ops51_router)
from .autonomous52 import router as autonomous52_router
app.include_router(autonomous52_router)
from .moodle54 import router as moodle54_router
app.include_router(moodle54_router)
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in settings().app_cors_origins.split(',') if x.strip()],allow_methods=['GET','POST','PUT','PATCH','DELETE'],allow_headers=['X-API-Key','X-Operator-Token','Content-Type'])

def auth(x_api_key:str|None=Header(None)):
 if not x_api_key or not secrets.compare_digest(x_api_key,settings().app_api_key):raise HTTPException(401,'API Key incorrecta')
 return True

def db_dep():yield from session()

def obj(record):return {c.name:getattr(record,c.name) for c in record.__table__.columns}

def audit(db,action,entity,ref='',detail=''):
 db.add(Audit(action=action,entity=entity,ref_id=str(ref),detail=str(detail)[:800]))

def get_or_404(db,model,key):
 record=db.get(model,key)
 if not record:raise HTTPException(404,'Registro no encontrado')
 return record

class ProfileIn(BaseModel):
 name:str='CORIVA PERÚ S.A.C.'
 offer:str=''
 audience:str=''
 proof:str=''
 positioning:str=''
 website:str=''
 contact_whatsapp:str=''
 offer_price:float=Field(0,ge=0)
 target_margin:float=Field(40,ge=0,le=100)

class LeadIn(BaseModel):
 name:str=Field('',max_length=180)
 company:str=Field('',max_length=200)
 email:str=Field('',max_length=240)
 phone:str=Field('',max_length=60)
 need:str=Field('',max_length=6000)
 source:str=Field('manual',max_length=70)
 status:str='nuevo'
 budget:float=Field(0,ge=0)
 deal_value:float=Field(0,ge=0)
 consent_marketing:bool=False
 privacy_accepted:bool=False
 notes:str=''

class LeadEdit(BaseModel):
 name:str|None=None
 company:str|None=None
 email:str|None=None
 phone:str|None=None
 need:str|None=None
 source:str|None=None
 status:str|None=None
 budget:float|None=Field(None,ge=0)
 deal_value:float|None=Field(None,ge=0)
 consent_marketing:bool|None=None
 privacy_accepted:bool|None=None
 notes:str|None=None

VALID_STAGES={'nuevo','contactado','calificado','reunion','propuesta','ganado','perdido'}
VALID_PLATFORMS={'meta','google','linkedin','organic'}

def new_lead(db,data:LeadIn):
 if data.status not in VALID_STAGES:raise HTTPException(422,'Estado de lead inválido')
 l=Lead(**data.model_dump()); l.score=score_lead(l.name,l.company,l.email,l.need,l.budget)
 db.add(l);db.flush();audit(db,'create','lead',l.id,l.source);db.commit();db.refresh(l)
 return l

@app.get('/api/health')
def health():return {'ok':True,'name':'CORIVA GrowthOS','version':'3.4.0','mode':'internal','project_manager_version':'4.0.0-rc2'}

@app.get('/api/integrations',dependencies=[Depends(auth)])
def integrations():
 from .model_hub import runtime_model
 return {'providers':availability(),'ai_provider':runtime_model()[0],'ai_model':runtime_model()[1],'public_form_enabled':settings().public_form_enabled}

@app.get('/api/profile',dependencies=[Depends(auth)])
def profile(db:Session=Depends(db_dep)):return obj(db.get(Business,1))

@app.put('/api/profile',dependencies=[Depends(auth)])
def profile_update(payload:ProfileIn,db:Session=Depends(db_dep)):
 p=db.get(Business,1)
 for k,v in payload.model_dump().items():setattr(p,k,v)
 audit(db,'update','profile','1');db.commit();return obj(p)

@app.get('/api/agents',dependencies=[Depends(auth)])
def agents():return [{'id':k,**v} for k,v in REGISTRY.items()]

class AgentRequest(BaseModel):instruction:str=Field('',max_length=2000)
@app.post('/api/agents/{role}/run',dependencies=[Depends(auth)])
async def agent_run(role:str,payload:AgentRequest,db:Session=Depends(db_dep)):
 if role not in REGISTRY:raise HTTPException(404,'Agente desconocido')
 try:result=await run_agent(role,profile_dict(db.get(Business,1)),payload.instruction,kpis=dashboard_data(db) if role=='analyst' else None)
 except (ValueError,httpx.HTTPError) as exc:raise HTTPException(502,f'Agente IA: {str(exc)[:230]}') from exc
 audit(db,'agent_run',role,detail=result['provider']);db.commit()
 return result

@app.get('/api/leads',dependencies=[Depends(auth)])
def leads(db:Session=Depends(db_dep)):
 return [obj(x) for x in db.scalars(select(Lead).order_by(Lead.created_at.desc()).limit(2000)).all()]

@app.post('/api/leads',dependencies=[Depends(auth)])
def lead_add(payload:LeadIn,db:Session=Depends(db_dep)):return obj(new_lead(db,payload))

@app.put('/api/leads/{lead_id}',dependencies=[Depends(auth)])
def lead_update(lead_id:str,payload:LeadEdit,db:Session=Depends(db_dep)):
 l=get_or_404(db,Lead,lead_id)
 for k,v in payload.model_dump(exclude_unset=True).items():
  if k=='status' and v not in VALID_STAGES:raise HTTPException(422,'Estado inválido')
  if v is not None:setattr(l,k,v)
 l.score=score_lead(l.name,l.company,l.email,l.need,l.budget)
 audit(db,'update','lead',l.id,l.status);db.commit();return obj(l)

@app.delete('/api/leads/{lead_id}',dependencies=[Depends(auth)])
def lead_delete(lead_id:str,db:Session=Depends(db_dep)):
 l=get_or_404(db,Lead,lead_id)
 for row in db.scalars(select(Touch).where(Touch.lead_id==lead_id)).all():db.delete(row)
 for row in db.scalars(select(Meeting).where(Meeting.lead_id==lead_id)).all():db.delete(row)
 db.delete(l);audit(db,'delete','lead',lead_id);db.commit();return {'ok':True}

@app.get('/api/leads/export.csv',dependencies=[Depends(auth)])
def export_leads(db:Session=Depends(db_dep)):
 output=io.StringIO();writer=csv.writer(output)
 cols=['id','name','company','email','phone','need','source','status','budget','deal_value','score','consent_marketing','privacy_accepted','created_at']
 writer.writerow(cols)
 for lead in db.scalars(select(Lead).order_by(Lead.created_at.desc())).all():
  writer.writerow([getattr(lead,k) for k in cols])
 return StreamingResponse(iter([output.getvalue().encode('utf-8-sig')]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=coriva_leads.csv'})

class PublicLead(BaseModel):
 name:str=Field(...,min_length=2,max_length=180)
 company:str=Field('',max_length=200)
 email:str=Field('',max_length=240)
 phone:str=Field('',max_length=60)
 need:str=Field(...,min_length=8,max_length=2000)
 consent_marketing:bool=False
 privacy_accepted:bool=False
 website_honeypot:str=''

_rate:dict[str,list[float]]=defaultdict(list)
@app.get('/api/public/offer')
def public_offer(db:Session=Depends(db_dep)):
 if not settings().public_form_enabled:raise HTTPException(404,'Página pública deshabilitada')
 p=db.get(Business,1)
 return {'name':p.name,'offer':p.offer,'positioning':p.positioning,'website':p.website,'contact_whatsapp':p.contact_whatsapp}

@app.post('/api/public/leads')
def public_lead(payload:PublicLead,request:Request,db:Session=Depends(db_dep)):
 if not settings().public_form_enabled:raise HTTPException(404,'Formulario público deshabilitado')
 if payload.website_honeypot:return {'received':True}
 if not payload.privacy_accepted:raise HTTPException(422,'Debes aceptar la política de tratamiento de datos')
 ip=request.client.host if request.client else 'unknown';now=time.monotonic()
 _rate[ip]=[t for t in _rate[ip] if now-t<3600]
 if len(_rate[ip])>=10:raise HTTPException(429,'Límite de solicitudes')
 _rate[ip].append(now)
 l=new_lead(db,LeadIn(**payload.model_dump(exclude={'website_honeypot'}),source='landing'))
 return {'received':True,'reference':l.id}

class CampaignIn(BaseModel):
 name:str=Field(...,min_length=3,max_length=200)
 platform:str='meta'
 objective:str='leads'
 audience:str=''
 message:str=''
 budget_daily:float=Field(15,ge=1,le=100000)

@app.get('/api/campaigns',dependencies=[Depends(auth)])
def campaigns(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Campaign).order_by(Campaign.created_at.desc())).all()]

@app.post('/api/campaigns',dependencies=[Depends(auth)])
def campaign_add(p:CampaignIn,db:Session=Depends(db_dep)):
 if p.platform not in VALID_PLATFORMS:raise HTTPException(422,'Plataforma inválida')
 x=Campaign(**p.model_dump());db.add(x);db.flush();audit(db,'draft','campaign',x.id);db.commit();return obj(x)

@app.post('/api/campaigns/generate',dependencies=[Depends(auth)])
def campaign_generate(db:Session=Depends(db_dep)):
 p=db.get(Business,1)
 if not p.offer.strip():raise HTTPException(422,'Configura primero el producto/oferta en Ajustes')
 x=Campaign(name=f'{p.offer[:80]} — Captación B2B',platform='meta',objective='leads',audience=p.audience or 'Audiencia B2B pendiente de validación',message=f'{p.offer}. Solicita un diagnóstico con CORIVA.',budget_daily=15)
 db.add(x);db.flush();audit(db,'generate','campaign',x.id);db.commit();return obj(x)

@app.post('/api/campaigns/{campaign_id}/approve',dependencies=[Depends(auth)])
def campaign_approve(campaign_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Campaign,campaign_id)
 if x.status!='borrador':raise HTTPException(409,'Solo borradores se aprueban')
 x.status='aprobada';audit(db,'approve','campaign',x.id);db.commit();return obj(x)

@app.post('/api/campaigns/{campaign_id}/meta-paused',dependencies=[Depends(auth)])
async def campaign_publish_paused(campaign_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Campaign,campaign_id)
 if x.status!='aprobada' or x.platform!='meta':raise HTTPException(409,'Primero aprueba una campaña Meta')
 try:external=await meta_create_paused(x.name)
 except IntegrationError as exc:raise HTTPException(502,str(exc)) from exc
 x.external_id=external;x.status='en_meta_pausada';audit(db,'external_create_paused','campaign',x.id,external);db.commit();return obj(x)

class CreativeIn(BaseModel):
 title:str='Contenido CORIVA'
 kind:str='post'
 channel:str='linkedin'
 headline:str=''
 body:str=''
 cta:str='Solicita una reunión'
 script:str=''

@app.get('/api/creatives',dependencies=[Depends(auth)])
def creatives(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Creative).order_by(Creative.created_at.desc())).all()]

@app.post('/api/creatives',dependencies=[Depends(auth)])
def creative_add(p:CreativeIn,db:Session=Depends(db_dep)):
 x=Creative(**p.model_dump());db.add(x);db.flush();audit(db,'draft','creative',x.id);db.commit();return obj(x)

@app.post('/api/creatives/generate',dependencies=[Depends(auth)])
def creative_generate(db:Session=Depends(db_dep)):
 p=db.get(Business,1)
 if not p.offer.strip():raise HTTPException(422,'Configura primero la oferta comercial')
 variants=[('Dolor operativo',f'¿Tu empresa aún dedica horas a tareas repetitivas? Conoce cómo CORIVA aborda {p.offer}.','linkedin','post'),('Demostración real',f'Así estamos trabajando en {p.offer}. Te mostramos un ejemplo verificable y conversamos sobre tu situación.','meta','anuncio'),('Guion de video',f'Inicio: mostrar el problema real. Desarrollo: mostrar una demostración de {p.offer}. Cierre: invitación a conversar con CORIVA.','reels','video')]
 output=[]
 for title,body,channel,kind in variants:
  x=Creative(title=title,kind=kind,channel=channel,headline=p.offer[:130],body=body,cta='Solicita un diagnóstico',script=body if kind=='video' else '')
  db.add(x);db.flush();audit(db,'generate','creative',x.id);output.append(obj(x))
 db.commit();return output

@app.post('/api/creatives/{creative_id}/render-image',dependencies=[Depends(auth)])
def creative_render_image(creative_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Creative,creative_id)
 name=render_post(x.headline,x.body,x.cta,x.channel)
 asset=Asset(original_name='CORIVA_'+x.kind+'.png',stored_name=name,mime='image/png')
 db.add(asset);db.flush();audit(db,'render','creative_image',asset.id,x.id);db.commit()
 return obj(asset)

@app.post('/api/creatives/{creative_id}/approve',dependencies=[Depends(auth)])
def creative_approve(creative_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Creative,creative_id)
 if x.status!='borrador':raise HTTPException(409,'Solo borradores se aprueban')
 x.status='aprobada';audit(db,'approve','creative',x.id);db.commit();return obj(x)

@app.get('/api/messages',dependencies=[Depends(auth)])
def messages(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Touch).order_by(Touch.created_at.desc()).limit(300)).all()]

class MessageRequest(BaseModel):lead_id:str;body:str=Field(...,min_length=1,max_length=4096)
@app.post('/api/messages/draft',dependencies=[Depends(auth)])
def message_draft(p:MessageRequest,db:Session=Depends(db_dep)):
 get_or_404(db,Lead,p.lead_id)
 x=Touch(lead_id=p.lead_id,channel='whatsapp',direction='out',body=p.body,status='pendiente_aprobacion')
 db.add(x);db.flush();audit(db,'draft','message',x.id);db.commit();return obj(x)

@app.post('/api/leads/{lead_id}/reply-draft',dependencies=[Depends(auth)])
def message_autodraft(lead_id:str,db:Session=Depends(db_dep)):
 lead=get_or_404(db,Lead,lead_id);p=profile_dict(db.get(Business,1))
 x=Touch(lead_id=lead.id,channel='whatsapp',direction='out',body=reply_to_lead(p,lead),status='pendiente_aprobacion')
 db.add(x);db.flush();audit(db,'agent_draft','message',x.id);db.commit();return obj(x)

@app.post('/api/messages/{message_id}/send',dependencies=[Depends(auth)])
async def message_send(message_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Touch,message_id)
 if x.direction!='out' or x.status!='pendiente_aprobacion':raise HTTPException(409,'No hay envío pendiente')
 lead=get_or_404(db,Lead,x.lead_id)
 if not lead.last_inbound_at or utcnow()-lead.last_inbound_at>timedelta(hours=24):raise HTTPException(409,'Fuera de ventana de 24 h de WhatsApp. Se requiere plantilla aprobada; no se enviará texto libre.')
 try:external=await whatsapp_send(lead.phone,x.body)
 except IntegrationError as exc:raise HTTPException(502,str(exc)) from exc
 x.status='enviado';x.external_id=external;audit(db,'send','message',x.id);db.commit();return obj(x)

@app.get('/api/webhooks/whatsapp')
def webhook_verify(request:Request):
 q=request.query_params
 if not settings().whatsapp_verify_token or q.get('hub.mode')!='subscribe' or not secrets.compare_digest(q.get('hub.verify_token',''),settings().whatsapp_verify_token):raise HTTPException(403,'Validación fallida')
 return PlainTextResponse(q.get('hub.challenge',''))

@app.post('/api/webhooks/whatsapp')
async def webhook_receive(request:Request,db:Session=Depends(db_dep)):
 data=await request.body()
 if not verify_signature(data,request.headers.get('X-Hub-Signature-256','')):raise HTTPException(403,'Firma HMAC inválida')
 try:payload=json.loads(data)
 except ValueError:raise HTTPException(400,'JSON inválido')
 received=0
 auto_reply_ids=[]
 for entry in payload.get('entry',[]):
  for change in entry.get('changes',[]):
   value=change.get('value',{})
   name=(value.get('contacts') or [{}])[0].get('profile',{}).get('name','')[:180]
   for item in value.get('messages',[]):
    if item.get('type')!='text':continue  # audio requires transcription module; no false capability claim
    external=item.get('id')
    if not external or db.scalar(select(Touch).where(Touch.external_id==external)):continue
    phone=item.get('from','')[:60]
    if not phone:continue
    lead=db.scalar(select(Lead).where(Lead.phone==phone)) or db.scalar(select(Lead).where(Lead.phone=='+'+phone))
    if not lead:
     lead=Lead(name=name,phone=phone,source='whatsapp_inbound',consent_marketing=False)
     lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget);db.add(lead);db.flush()
    lead.last_inbound_at=utcnow()
    body=item.get('text',{}).get('body','')[:4096]
    if not lead.need and body:lead.need=body[:2000]
    lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget)
    db.add(Touch(lead_id=lead.id,channel='whatsapp',direction='in',body=body,status='recibido',external_id=external))
    draft=Touch(lead_id=lead.id,channel='whatsapp',direction='out',body=reply_to_lead(profile_dict(db.get(Business,1)),lead),status='pendiente_aprobacion')
    db.add(draft);db.flush()
    if settings().whatsapp_auto_reply:auto_reply_ids.append(draft.id)
    received+=1
    audit(db,'inbound','whatsapp',lead.id)
 db.commit()
 sent=0
 if settings().whatsapp_auto_reply and settings().whatsapp_token and settings().whatsapp_phone_number_id:
  for draft_id in auto_reply_ids:
   # One attempt only; an uncertain network outcome is not automatically retried.
   draft=db.get(Touch,draft_id);lead=db.get(Lead,draft.lead_id)
   if not lead.last_inbound_at or utcnow()-lead.last_inbound_at>timedelta(hours=24):continue
   draft.status='sending';db.commit()
   try:
    external=await whatsapp_send(lead.phone,draft.body)
    draft.external_id=external;draft.status='enviado';sent+=1;audit(db,'auto_reply','whatsapp',draft.id);db.commit()
   except IntegrationError as exc:
    draft.status='needs_reconciliation';audit(db,'auto_reply_error','whatsapp',draft.id,type(exc).__name__);db.commit()
 return {'received':True,'messages_processed':received,'automatic_send':sent>0,'messages_sent':sent}

class MeetingIn(BaseModel):
 lead_id:str
 title:str='Diagnóstico CORIVA'
 start_at:datetime
 duration_minutes:int=Field(30,ge=15,le=120)
 sync_calendar:bool=False

@app.get('/api/meetings',dependencies=[Depends(auth)])
def meetings(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Meeting).order_by(Meeting.start_at.desc())).all()]

@app.post('/api/meetings',dependencies=[Depends(auth)])
def meeting_add(p:MeetingIn,db:Session=Depends(db_dep)):
 lead=get_or_404(db,Lead,p.lead_id)
 start=p.start_at.astimezone(ZoneInfo('America/Lima')).replace(tzinfo=None) if p.start_at.tzinfo else p.start_at
 external=''
 if p.sync_calendar:
  try:external=create_calendar_event(p.title,start,p.duration_minutes,lead.email) or ''
  except IntegrationError as exc:raise HTTPException(502,str(exc)) from exc
  if not external:raise HTTPException(422,'Google Calendar no configurado. La cita no se registró.')
 x=Meeting(lead_id=lead.id,title=p.title,start_at=start,duration_minutes=p.duration_minutes,status='google_calendar' if external else 'local',google_event_id=external)
 db.add(x);db.flush();lead.status='reunion';audit(db,'create','meeting',x.id);db.commit();return obj(x)

@app.get('/api/metrics',dependencies=[Depends(auth)])
def metrics(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Metric).order_by(Metric.day.desc()).limit(2000)).all()]

class MetricIn(BaseModel):
 platform:str='meta';currency:str='PEN';external_campaign:str='manual';campaign_name:str='';day:date;spend:float=Field(0,ge=0);impressions:int=Field(0,ge=0);clicks:int=Field(0,ge=0);leads:int=Field(0,ge=0)

def upsert_metrics(db,records):
 count=0
 for data in records:
  if not data.get('day') or not data.get('external_campaign'):continue
  x=db.scalar(select(Metric).where(Metric.platform==data['platform'],Metric.external_campaign==data['external_campaign'],Metric.day==data['day']))
  if not x:x=Metric();db.add(x)
  for k in ('platform','currency','external_campaign','campaign_name','day','spend','impressions','clicks','leads'):
   if k in data:setattr(x,k,data[k])
  count+=1
 return count

@app.post('/api/metrics',dependencies=[Depends(auth)])
def metric_add(p:MetricIn,db:Session=Depends(db_dep)):
 n=upsert_metrics(db,[{**p.model_dump(),'day':p.day.isoformat()}]);audit(db,'upsert','metric',detail=str(n));db.commit();return {'count':n}

class DateRange(BaseModel):since:date;until:date
@app.post('/api/metrics/sync/{provider}',dependencies=[Depends(auth)])
async def sync(provider:str,p:DateRange,db:Session=Depends(db_dep)):
 if (p.until-p.since).days>90 or p.until<p.since:raise HTTPException(422,'Rango de fechas máximo: 90 días')
 try:
  if provider=='meta':records=await meta_insights(str(p.since),str(p.until))
  elif provider=='google':records=await google_ads_insights(str(p.since),str(p.until))
  else:raise HTTPException(404,'Proveedor desconocido')
 except IntegrationError as exc:raise HTTPException(502,str(exc)) from exc
 n=upsert_metrics(db,records);audit(db,'sync',provider,detail=f'{n} registros');db.commit()
 return {'count':n,'provider':provider,'currency_note':'No se suman divisas distintas; comprueba la moneda de tu cuenta de publicidad.'}

def dashboard_data(db:Session):
 leads=db.scalars(select(Lead)).all();ms=db.scalars(select(Metric)).all()
 spent={};impressions=0;clicks=0;platform_leads=0
 for m in ms:
  spent[m.currency]=round(spent.get(m.currency,0)+m.spend,2)
  impressions+=m.impressions;clicks+=m.clicks;platform_leads+=m.leads
 stage={k:0 for k in VALID_STAGES}
 for l in leads:stage[l.status]=stage.get(l.status,0)+1
 won=sum(l.deal_value for l in leads if l.status=='ganado')
 meetings=db.scalar(select(func.count(Meeting.id))) or 0
 qualified=stage['calificado']+stage['reunion']+stage['propuesta']+stage['ganado']
 return {'lead_count':len(leads),'qualified':qualified,'meetings':meetings,'proposals':stage['propuesta'],'customers':stage['ganado'],'won_revenue_soles':round(won,2),'spend_by_currency':spent,'impressions':impressions,'clicks':clicks,'ad_leads_reported':platform_leads,'stages':stage,'cost_per_lead_pen':round(spent['PEN']/len(leads),2) if len(leads)>0 and 'PEN' in spent and len(spent)==1 else None,'attribution_note':'Ingresos ganados ingresados manualmente; métricas de pauta no prueban atribución.'}

@app.get('/api/dashboard',dependencies=[Depends(auth)])
def dashboard(db:Session=Depends(db_dep)):return dashboard_data(db)

@app.get('/api/reports/weekly',dependencies=[Depends(auth)])
def weekly_report(db:Session=Depends(db_dep)):
 stats=dashboard_data(db)
 texts=['# CORIVA GrowthOS — Resumen comercial','',f'Generado: {utcnow().strftime("%Y-%m-%d %H:%M UTC")}','',f'- Prospectos: {stats["lead_count"]}',f'- Calificados o posteriores: {stats["qualified"]}',f'- Reuniones registradas: {stats["meetings"]}',f'- Clientes ganados: {stats["customers"]}',f'- Valor registrado de ventas ganadas (PEN): S/ {stats["won_revenue_soles"]:,.2f}',f'- Inversión publicitaria registrada por divisa: {stats["spend_by_currency"]}',f'- Leads reportados por plataformas: {stats["ad_leads_reported"]}','','## Pendientes y decisiones']
 for j in db.scalars(select(Job).where(Job.status=='pendiente').limit(10)).all():texts.append('- '+j.title)
 texts+=['','## Riesgos','- No se garantizan clientes ni rentabilidad.','- No sumar costos en divisas diferentes.','- Los indicadores de negocio dependen de registros completos en el CRM.','- Las atribuciones no están verificadas si no se registran fuentes y cierres.']
 return {'markdown':'\n'.join(texts),'stats':stats}

class JobIn(BaseModel):title:str;owner:str='CORIVA';category:str='comercial';due_at:datetime|None=None
@app.get('/api/jobs',dependencies=[Depends(auth)])
def jobs(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Job).order_by(Job.created_at.desc()).limit(200)).all()]
@app.post('/api/jobs',dependencies=[Depends(auth)])
def job_add(p:JobIn,db:Session=Depends(db_dep)):
 x=Job(**p.model_dump());db.add(x);db.flush();audit(db,'create','job',x.id);db.commit();return obj(x)
@app.post('/api/jobs/{job_id}/complete',dependencies=[Depends(auth)])
def job_complete(job_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Job,job_id);x.status='completado';audit(db,'complete','job',x.id);db.commit();return obj(x)

@app.post('/api/automation/daily-review',dependencies=[Depends(auth)])
def daily_review(db:Session=Depends(db_dep)):
 stats=dashboard_data(db);p=db.get(Business,1)
 suggestions=[]
 if not p.offer.strip():suggestions.append('Definir un único producto y su oferta comercial')
 if stats['lead_count']>0 and not stats['meetings']:suggestions.append('Revisar prospectos recibidos sin reuniones agendadas')
 if stats['customers']==0 and stats['lead_count']>0:suggestions.append('Auditar etapa de cierre y objeciones de leads')
 if not db.scalar(select(func.count(Campaign.id))):suggestions.append('Preparar primera campaña en borrador con presupuesto máximo')
 if not db.scalar(select(func.count(Creative.id))):suggestions.append('Crear contenido inicial para la oferta vigente')
 created=[]
 for title in suggestions:
  exists=db.scalar(select(Job).where(Job.title==title,Job.status=='pendiente'))
  if not exists:
   x=Job(title=title,owner='Agente Growth',category='recomendacion');db.add(x);db.flush();created.append(obj(x))
 audit(db,'daily_review','automation',detail=str(len(created)));db.commit()
 return {'created':created,'reviewed_at':utcnow().isoformat(),'automatic_spend':False}

@app.get('/api/audit',dependencies=[Depends(auth)])
def audits(db:Session=Depends(db_dep)):
 return [obj(x) for x in db.scalars(select(Audit).order_by(Audit.at.desc()).limit(100)).all()]

MEDIA_ALLOWED={'.mp4':'video/mp4','.mov':'video/quicktime','.m4v':'video/x-m4v','.mp3':'audio/mpeg','.wav':'audio/wav','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg'}
@app.get('/api/assets',dependencies=[Depends(auth)])
def assets(db:Session=Depends(db_dep)):return [obj(x) for x in db.scalars(select(Asset).order_by(Asset.created_at.desc())).all()]

@app.post('/api/assets/upload',dependencies=[Depends(auth)])
async def upload(file:UploadFile=File(...),db:Session=Depends(db_dep)):
 suffix=Path(file.filename or '').suffix.lower()
 if suffix not in MEDIA_ALLOWED:raise HTTPException(415,'Extensión no admitida')
 root=Path(settings().media_dir);root.mkdir(exist_ok=True,parents=True)
 name=secrets.token_hex(16)+suffix;path=root/name
 total=0
 try:
  with path.open('wb') as f:
   while chunk:=await file.read(1024*1024):
    total+=len(chunk)
    if total>200*1024*1024:raise HTTPException(413,'Máximo 200 MB')
    f.write(chunk)
 except Exception:
  path.unlink(missing_ok=True);raise
 x=Asset(original_name=(file.filename or '')[:255],stored_name=name,mime=MEDIA_ALLOWED[suffix]);db.add(x);db.flush();audit(db,'upload','asset',x.id);db.commit();return obj(x)

class RenderRequest(BaseModel):
 asset_ids:list[str]=Field(...,min_length=1,max_length=8)
 headline:str=Field('',max_length=120)
 audio_asset_id:str|None=None

@app.post('/api/videos/render',dependencies=[Depends(auth)])
def video_render(p:RenderRequest,db:Session=Depends(db_dep)):
 clips=[]
 for aid in p.asset_ids:
  asset=get_or_404(db,Asset,aid)
  if Path(asset.stored_name).suffix not in {'.mp4','.mov','.m4v'}:raise HTTPException(422,'Solo clips de video para montaje')
  clips.append(str(Path(settings().media_dir)/asset.stored_name))
 audio=None
 if p.audio_asset_id:
  a=get_or_404(db,Asset,p.audio_asset_id)
  if Path(a.stored_name).suffix not in {'.mp3','.wav'}:raise HTTPException(422,'Audio no admitido')
  audio=str(Path(settings().media_dir)/a.stored_name)
 try:name=render_clips(clips,p.headline,audio)
 except VideoError as exc:raise HTTPException(422,str(exc)) from exc
 x=Asset(original_name='Montaje CORIVA.mp4',stored_name=name,mime='video/mp4');db.add(x);db.flush();audit(db,'render','video',x.id);db.commit();return obj(x)

@app.get('/api/assets/{asset_id}/download',dependencies=[Depends(auth)])
def download(asset_id:str,db:Session=Depends(db_dep)):
 x=get_or_404(db,Asset,asset_id)
 path=Path(settings().media_dir)/x.stored_name
 if not path.is_file():raise HTTPException(404,'Archivo físico ausente')
 return FileResponse(path,filename=x.original_name,media_type=x.mime)
