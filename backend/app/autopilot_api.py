"""GrowthOS 2.0 internal Copilot API: approvals, ingestion, orchestration, scheduled work."""
from __future__ import annotations
from datetime import datetime, timedelta
import io, json, os, secrets, time, re, httpx
from collections import defaultdict
from typing import Literal
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Header, File, UploadFile, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from pypdf import PdfReader
from docx import Document
from .config import settings
from .db import session,SessionLocal
from .models import Business,Lead,Creative,Campaign,Touch,Metric,Audit,utcnow
from .agents import score_lead
from .autopilot_models import AgentRun,AgentStep,Evidence,Knowledge,Approval,LandingDraft,SocialPost,Rulebook,Insight,Conversion,MetaBundle
from .autopilot_engine import new_run,execute_run,run_detail,record_to_dict,latest_runs,extract_website,WorkflowError,jload,jdump,audit,_calc_performance,scheduled_tick,process_social

router=APIRouter(prefix='/api/copilot',tags=['GrowthOS 2.0'])

def auth(x_api_key:str|None=Header(default=None)):
 if not x_api_key or not secrets.compare_digest(x_api_key,settings().app_api_key):raise HTTPException(401,'Acceso privado obligatorio')
 return True

def dep():yield from session()

class StartRequest(BaseModel):
 objective:str=Field(...,min_length=10,max_length=1500)
 mode:Literal['auto','launch','review','monitor']='auto'

@router.post('/runs',dependencies=[Depends(auth)])
def start(payload:StartRequest,db:Session=Depends(dep)):
 try:run=new_run(db,payload.objective,payload.mode)
 except WorkflowError as exc:raise HTTPException(422,str(exc)) from exc
 return {'id':run.id,'mode':run.mode,'status':'queued','message':'Ejecución en cola; el trabajador continuará en segundo plano mientras el sistema esté encendido.'}

@router.get('/runs',dependencies=[Depends(auth)])
def runs(db:Session=Depends(dep)):return latest_runs(db,35)

@router.get('/runs/{run_id}',dependencies=[Depends(auth)])
def run_get(run_id:str,db:Session=Depends(dep)):
 data=run_detail(db,run_id)
 if not data:raise HTTPException(404,'Ejecución no encontrada')
 return data

@router.post('/runs/{run_id}/process',dependencies=[Depends(auth)])
async def run_process(run_id:str,db:Session=Depends(dep)):
 run=db.get(AgentRun,run_id)
 if not run:raise HTTPException(404,'No existe')
 if run.status in {'completed','awaiting_review'}:return run_detail(db,run_id)
 if run.status=='failed':
  # Explicit retry; completed steps are retained, only failed step is retried.
  run.status='queued';run.error='';run.lease_at=None;db.commit()
 await execute_run(run_id)
 db.expire_all();return run_detail(db,run_id)

@router.get('/approvals',dependencies=[Depends(auth)])
def approvals(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(Approval).order_by(Approval.created_at.desc()).limit(200)).all()]

class Decide(BaseModel):
 decision:Literal['approve','reject']
 note:str=Field('',max_length=500)

@router.post('/approvals/{approval_id}/decide',dependencies=[Depends(auth)])
def decide(approval_id:str,payload:Decide,db:Session=Depends(dep)):
 a=db.get(Approval,approval_id)
 if not a:raise HTTPException(404,'Aprobación no encontrada')
 if a.status!='pending':raise HTTPException(409,'Esta decisión ya fue registrada')
 if payload.decision=='approve':
  if a.kind=='campaign_draft':
   x=db.get(Campaign,a.target_id)
   if not x or x.status!='borrador':raise HTTPException(409,'La campaña cambió de estado')
   x.status='aprobada'
  elif a.kind=='creative':
   x=db.get(Creative,a.target_id)
   if not x or x.status!='borrador':raise HTTPException(409,'La pieza cambió de estado')
   x.status='aprobada'
  elif a.kind=='landing':
   x=db.get(LandingDraft,a.target_id)
   if not x or x.status!='draft':raise HTTPException(409,'La landing cambió de estado')
   if not settings().public_form_enabled:raise HTTPException(422,'Activa PUBLIC_FORM_ENABLED=true para publicar un formulario al público; puedes aprobar después')
   x.status='published'
  elif a.kind=='knowledge':
   x=db.get(Knowledge,a.target_id)
   if not x or x.status!='provisional':raise HTTPException(409,'La información cambió de estado')
   x.status='approved'
  elif a.kind=='business_profile':
   candidate=jload(a.details_json)
   p=db.get(Business,1)
   # Preserve existing data; onboarding never silently replaces a verified offer.
   if candidate.get('website') and not p.website:p.website=candidate['website'][:350]
   if candidate.get('offer') and not p.offer:p.offer=candidate['offer'][:800]
   if candidate.get('positioning') and not p.positioning:p.positioning=candidate['positioning'][:1000]
  elif a.kind=='meta_bundle':
   x=db.get(MetaBundle,a.target_id)
   if not x or x.status!='pending_approval':raise HTTPException(409,'Paquete Meta cambió de estado')
   x.status='approved'
  elif a.kind=='social_post':
   x=db.get(SocialPost,a.target_id)
   if not x or x.status!='pending_approval':raise HTTPException(409,'La publicación cambió de estado')
   creative=db.get(Creative,x.creative_id)
   if not creative or creative.status!='aprobada':raise HTTPException(409,'Primero aprueba la creatividad en Contenido')
   x.status='approved';x.approved_at=utcnow()
  else:raise HTTPException(422,'Tipo de aprobación no reconocido')
 a.status='approved' if payload.decision=='approve' else 'rejected'
 a.decided_at=utcnow();a.note=payload.note
 audit(db,'approval_'+a.status,a.kind,a.target_id,a.run_id);db.commit()
 if a.run_id:
  remaining=db.scalar(select(func.count(Approval.id)).where(Approval.run_id==a.run_id,Approval.status=='pending'))
  run=db.get(AgentRun,a.run_id)
  if run and run.status=='awaiting_review' and remaining==0:run.status='completed';db.commit()
 return record_to_dict(a)

class BatchApproval(BaseModel):
 ids:list[str]=Field(...,min_length=1,max_length=30)

@router.post('/approvals/batch-creatives',dependencies=[Depends(auth)])
def approve_creative_batch(payload:BatchApproval,db:Session=Depends(dep)):
 # Batch only editorial assets; never approves money, outbound social or public data changes.
 rows=db.scalars(select(Approval).where(Approval.id.in_(payload.ids))).all()
 if len(rows)!=len(set(payload.ids)):raise HTTPException(404,'Una o más aprobaciones no existen')
 for x in rows:
  if x.kind!='creative' or x.status!='pending':raise HTTPException(409,'Solo se pueden aprobar piezas creativas pendientes en lote')
  creative=db.get(Creative,x.target_id)
  if not creative or creative.status!='borrador':raise HTTPException(409,'Un creativo ya no es borrador')
 for x in rows:
  db.get(Creative,x.target_id).status='aprobada'
  x.status='approved';x.decided_at=utcnow()
  audit(db,'batch_approved','creative',x.target_id)
 db.commit()
 return {'approved':len(rows),'external_action':False}

@router.get('/knowledge',dependencies=[Depends(auth)])
def knowledge(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(Knowledge).order_by(Knowledge.created_at.desc()).limit(80)).all()]

class KnowledgeInput(BaseModel):
 title:str=Field(...,min_length=3,max_length=240)
 body:str=Field(...,min_length=10,max_length=25000)
 source:str=Field('operator',max_length=400)

@router.post('/knowledge',dependencies=[Depends(auth)])
def knowledge_add(payload:KnowledgeInput,db:Session=Depends(dep)):
 k=Knowledge(**payload.model_dump());db.add(k);db.flush()
 a=Approval(kind='knowledge',target_id=k.id,title='Confirmar conocimiento: '+k.title)
 db.add(a);audit(db,'ingest','knowledge',k.id);db.commit()
 return {'knowledge':record_to_dict(k),'approval_id':a.id}

class OnboardSite(BaseModel):url:HttpUrl

@router.post('/onboard/site',dependencies=[Depends(auth)])
async def onboard_site(payload:OnboardSite,db:Session=Depends(dep)):
 try:info=await extract_website(str(payload.url))
 except Exception as exc:raise HTTPException(422,'No se pudo leer de forma segura el sitio: '+str(exc)[:180]) from exc
 body=(info['description']+'\n'+info['text'])[:23000]
 k=Knowledge(title='Sitio: '+info['title'][:210],body=body,source=info['url'])
 db.add(k);db.flush()
 db.add(Approval(kind='knowledge',target_id=k.id,title='Validar información web: '+info['title'][:120]))
 candidate={'website':info['url'],'offer':info['description'] or info['title'],'positioning':info['description']}
 a=Approval(kind='business_profile',title='Aplicar propuesta de perfil desde sitio (solo campos vacíos)',details_json=jdump(candidate))
 db.add(a);audit(db,'read_web','knowledge',k.id,info['url']);db.commit()
 return {'title':info['title'],'characters':len(body),'source':info['url'],'status':'awaiting_approval','note':'Se propuso el perfil pero todavía no se modificó; solo se completan campos vacíos.'}

@router.post('/onboard/file',dependencies=[Depends(auth)])
async def onboard_file(file:UploadFile=File(...),db:Session=Depends(dep)):
 name=(file.filename or 'documento')[:220]
 ext=os.path.splitext(name)[1].lower()
 if ext not in {'.pdf','.docx','.txt','.md'}:raise HTTPException(415,'Admite PDF, DOCX, TXT y MD')
 data=await file.read(6_000_001)
 if len(data)>6_000_000:raise HTTPException(413,'Máximo 6 MB')
 try:
  if ext=='.pdf':
   reader=PdfReader(io.BytesIO(data),strict=False)
   if reader.is_encrypted:raise ValueError('PDF cifrado no compatible')
   text='\n'.join((page.extract_text() or '') for page in list(reader.pages)[:35])
  elif ext=='.docx':text='\n'.join(p.text for p in Document(io.BytesIO(data)).paragraphs)
  else:text=data.decode('utf-8-sig')
 except Exception as exc:raise HTTPException(422,'No se pudo leer texto del archivo: '+str(exc)[:180]) from exc
 text=text.strip()[:30000]
 if len(text)<30:raise HTTPException(422,'Archivo sin texto suficiente; los PDF escaneados requieren extracción externa')
 k=Knowledge(title='Documento: '+name,body=text,source='uploaded:'+name)
 db.add(k);db.flush()
 a=Approval(kind='knowledge',target_id=k.id,title='Validar conocimiento del archivo '+name)
 db.add(a);audit(db,'ingest','knowledge',k.id,name);db.commit()
 return {'knowledge_id':k.id,'approval_id':a.id,'characters':len(text),'status':'provisional','no_unverified_claims':True}

@router.get('/landings',dependencies=[Depends(auth)])
def landings(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(LandingDraft).order_by(LandingDraft.created_at.desc()).limit(80)).all()]

@router.get('/landing/{slug}',dependencies=[Depends(auth)])
def landing_preview(slug:str,db:Session=Depends(dep)):
 x=db.scalar(select(LandingDraft).where(LandingDraft.slug==slug))
 if not x:raise HTTPException(404,'Landing no encontrada')
 return {**record_to_dict(x),'public_url':f'/landing-ai.html?slug={x.slug}' if x.status=='published' else None}

@router.get('/public/landing/{slug}')
def public_landing(slug:str,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404,'Formulario inactivo')
 x=db.scalar(select(LandingDraft).where(LandingDraft.slug==slug,LandingDraft.status=='published'))
 if not x:raise HTTPException(404,'Landing no publicada')
 return {'headline':x.headline,'subtitle':x.subtitle,'cta':x.cta,'slug':x.slug,'business':'CORIVA PERÚ S.A.C.'}

class PublicLeadIn(BaseModel):
 name:str=Field(...,min_length=2,max_length=180)
 company:str=Field('',max_length=200)
 email:str=Field('',max_length=240)
 phone:str=Field('',max_length=60)
 need:str=Field(...,min_length=8,max_length=2000)
 privacy_accepted:bool
 consent_marketing:bool=False
 website_honeypot:str=''
 campaign:str=Field('',max_length=120)

_public_rate:dict[str,list[float]]=defaultdict(list)
@router.post('/public/landing/{slug}/leads')
def receive_landing_lead(slug:str,payload:PublicLeadIn,request:Request,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404,'Formulario inactivo')
 landing=db.scalar(select(LandingDraft).where(LandingDraft.slug==slug,LandingDraft.status=='published'))
 if not landing:raise HTTPException(404,'No publicada')
 if payload.website_honeypot:return {'received':True}
 if not payload.privacy_accepted:raise HTTPException(422,'Acepta la política de privacidad')
 ip=request.client.host if request.client else 'unknown';now=time.monotonic()
 _public_rate[ip]=[t for t in _public_rate[ip] if now-t<3600]
 if len(_public_rate[ip])>=8:raise HTTPException(429,'Demasiadas solicitudes')
 _public_rate[ip].append(now)
 # Idempotence by phone/email scoped to landing; never overwrite consent silently.
 existing=None
 if payload.phone:existing=db.scalar(select(Lead).where(Lead.phone==payload.phone,Lead.source=='landing:'+slug))
 if not existing and payload.email:existing=db.scalar(select(Lead).where(Lead.email==payload.email,Lead.source=='landing:'+slug))
 if existing:
  return {'received':True,'reference':existing.id,'duplicate':True}
 lead=Lead(name=payload.name,company=payload.company,email=payload.email,phone=payload.phone,need=payload.need,source='landing:'+slug,privacy_accepted=True,consent_marketing=payload.consent_marketing)
 lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget)
 db.add(lead);db.flush()
 db.add(Conversion(lead_id=lead.id,event_type='lead',source=lead.source,campaign_id=payload.campaign))
 audit(db,'public_capture','lead',lead.id,lead.source);db.commit()
 return {'received':True,'reference':lead.id}

class SocialRequest(BaseModel):
 creative_id:str
 channel:Literal['export','facebook_page']='export'
 scheduled_at:datetime

@router.get('/social',dependencies=[Depends(auth)])
def social(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(SocialPost).order_by(SocialPost.scheduled_at.desc()).limit(100)).all()]

@router.post('/social',dependencies=[Depends(auth)])
def social_schedule(payload:SocialRequest,db:Session=Depends(dep)):
 creative=db.get(Creative,payload.creative_id)
 if not creative:raise HTTPException(404,'Creativo no encontrado')
 if creative.status!='aprobada':raise HTTPException(409,'Aprueba primero el creativo')
 if payload.channel=='facebook_page' and not (settings().meta_page_id and settings().meta_page_access_token):raise HTTPException(422,'Configura token y Page ID antes de programar')
 at=payload.scheduled_at
 if at.tzinfo:at=at.astimezone(__import__('datetime').timezone.utc).replace(tzinfo=None)
 if at<utcnow()-timedelta(minutes=2):raise HTTPException(422,'No programes en el pasado')
 s=SocialPost(creative_id=creative.id,channel=payload.channel,scheduled_at=at)
 db.add(s);db.flush()
 a=Approval(kind='social_post',target_id=s.id,title=f'Aprobar publicación {payload.channel}: {creative.title}',details_json=jdump({'scheduled_at':at.isoformat(),'channel':payload.channel}))
 db.add(a);audit(db,'schedule','social_post',s.id);db.commit()
 return {'post':record_to_dict(s),'approval_id':a.id,'external_action':False}

class ConversionIn(BaseModel):
 lead_id:str
 event_type:Literal['lead','qualified','meeting','proposal','won','lost']
 source:str=Field('crm',max_length=70)
 campaign_id:str=Field('',max_length=120)
 value:float=Field(0,ge=0)
 currency:str=Field('PEN',max_length=12)
 note:str=Field('',max_length=600)

@router.get('/conversions',dependencies=[Depends(auth)])
def conversions(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(Conversion).order_by(Conversion.occurred_at.desc()).limit(200)).all()]

@router.post('/conversions',dependencies=[Depends(auth)])
def conversion_add(payload:ConversionIn,db:Session=Depends(dep)):
 lead=db.get(Lead,payload.lead_id)
 if not lead:raise HTTPException(404,'Lead no encontrado')
 c=Conversion(**payload.model_dump());db.add(c);db.flush()
 if payload.event_type=='won' and payload.currency=='PEN':
  lead.status='ganado';lead.deal_value=payload.value
 elif payload.event_type in {'qualified','meeting','proposal','lost'}:
  stages={'qualified':'calificado','meeting':'reunion','proposal':'propuesta','lost':'perdido'}
  lead.status=stages[payload.event_type]
 audit(db,'conversion',c.event_type,c.id,lead.id);db.commit()
 return record_to_dict(c)

@router.get('/performance',dependencies=[Depends(auth)])
def performance(db:Session=Depends(dep)):
 return _calc_performance(db)

@router.get('/insights',dependencies=[Depends(auth)])
def insights(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(Insight).order_by(Insight.created_at.desc()).limit(100)).all()]

class Feedback(BaseModel):
 status:Literal['accepted','dismissed']
 note:str=Field('',max_length=1000)

@router.post('/insights/{insight_id}/feedback',dependencies=[Depends(auth)])
def insight_feedback(insight_id:str,payload:Feedback,db:Session=Depends(dep)):
 insight=db.get(Insight,insight_id)
 if not insight:raise HTTPException(404,'Recomendación no encontrada')
 insight.status=payload.status
 if payload.note.strip():
  db.add(Knowledge(title='Decisión sobre '+insight.title,body=payload.note,source='feedback:'+insight.id,status='approved'))
 audit(db,'insight_feedback','insight',insight.id,payload.status);db.commit()
 return record_to_dict(insight)

@router.get('/rules',dependencies=[Depends(auth)])
def rules(db:Session=Depends(dep)):
 for name,cadence in [('revisar_marketing','daily'),('optimizar','weekly'),('vigilar_competencia','weekly')]:
  if not db.scalar(select(Rulebook).where(Rulebook.name==name)):
   db.add(Rulebook(name=name,cadence=cadence,enabled=False))
 db.commit()
 return [record_to_dict(x) for x in db.scalars(select(Rulebook)).all()]

class RuleUpdate(BaseModel):enabled:bool
@router.put('/rules/{name}',dependencies=[Depends(auth)])
def rule_update(name:str,payload:RuleUpdate,db:Session=Depends(dep)):
 if name not in {'revisar_marketing','optimizar','vigilar_competencia'}:raise HTTPException(404,'Regla no disponible')
 r=db.scalar(select(Rulebook).where(Rulebook.name==name))
 if not r:r=Rulebook(name=name,cadence='daily' if name=='revisar_marketing' else 'weekly');db.add(r)
 r.enabled=payload.enabled;audit(db,'rule_toggle','rulebook',name,str(payload.enabled));db.commit()
 return record_to_dict(r)

@router.post('/tick',dependencies=[Depends(auth)])
async def tick(db:Session=Depends(dep)):
 queued=scheduled_tick(db)
 published=await process_social()
 return {'runs_queued':queued,'social_processed':published,'external_spend':False,'note':'No se envían mensajes ni se cambian presupuestos por tareas programadas'}


class MetaBundleRequest(BaseModel):
 campaign_id:str
 creative_id:str
 landing_url:HttpUrl
 daily_budget:float=Field(...,gt=0,le=100000)

@router.get('/meta-bundles',dependencies=[Depends(auth)])
def meta_bundles(db:Session=Depends(dep)):
 return [record_to_dict(x) for x in db.scalars(select(MetaBundle).order_by(MetaBundle.created_at.desc()).limit(100)).all()]

@router.post('/meta-bundles',dependencies=[Depends(auth)])
def meta_bundle_create(payload:MetaBundleRequest,db:Session=Depends(dep)):
 c=db.get(Campaign,payload.campaign_id);a=db.get(Creative,payload.creative_id)
 if not c or not a:raise HTTPException(404,'Campaña o creativo inexistente')
 if c.status!='aprobada' or a.status!='aprobada' or c.platform!='meta':raise HTTPException(409,'Primero aprueba una campaña de Meta y un creativo')
 if payload.daily_budget>settings().max_ad_daily_budget:raise HTTPException(422,'El presupuesto supera MAX_AD_DAILY_BUDGET')
 if payload.landing_url.host in {'localhost','127.0.0.1'}:raise HTTPException(422,'Se requiere landing pública')
 bundle=MetaBundle(**payload.model_dump(exclude={'landing_url'}),landing_url=str(payload.landing_url));db.add(bundle);db.flush()
 a=Approval(kind='meta_bundle',target_id=bundle.id,title='AUTORIZAR creación de campaña, adset, imagen y anuncio PAUSADOS en Meta',details_json=jdump({'budget_daily_pen':bundle.daily_budget,'landing':bundle.landing_url,'status':'PAUSED','spend_enabled':False}))
 db.add(a);audit(db,'create_paused_bundle_request','meta_bundle',bundle.id);db.commit()
 return {'bundle':record_to_dict(bundle),'approval_id':a.id,'external_action':False}

@router.post('/meta-bundles/{bundle_id}/execute',dependencies=[Depends(auth)])
async def meta_bundle_execute(bundle_id:str,db:Session=Depends(dep)):
 from .meta_bundle import build_paused_bundle,MetaBundleError
 b=db.get(MetaBundle,bundle_id)
 if not b:raise HTTPException(404,'Paquete inexistente')
 if b.status!='approved':raise HTTPException(409,'Aprobación explícita pendiente o ejecución ya realizada')
 try:return await build_paused_bundle(bundle_id)
 except (MetaBundleError,httpx.HTTPError) as exc:raise HTTPException(502,str(exc)) from exc

