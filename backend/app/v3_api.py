"""GrowthOS 3.0 additive API. External actions are disabled unless explicitly configured and authorized."""
from __future__ import annotations
import asyncio, html, json, re, secrets, hashlib, hmac, smtplib, ssl, time
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from urllib.parse import quote, urlparse
from collections import defaultdict
from io import BytesIO
from fastapi import APIRouter,Depends,HTTPException,Header,Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel,Field
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
import httpx
from .config import settings
from .db import session,SessionLocal
from .models import Business,Lead,Campaign,Creative,Audit,Touch,Meeting,Metric,utcnow
from .autopilot_models import Approval,Conversion
from .v3_models import (V3Business,V3Product,V3AgentConfig,V3Idea,V3ContentReview,V3Magnet,V3Landing,
 V3EmailSequence,V3EmailQueue,V3Funnel,V3FunnelEvent,V3VideoJob,V3Signal,V3Preference,V3AgentTrace,V3LicenseSale,V3CampaignLink,V3EditorialItem)
from .v3_core import (DEFAULT_PROBLEMS,DEFAULT_ANGLES,DEFAULT_FORMATS,AGENT_ROLES,make_matrix,audit_copy,manual_cost,
 slugify,validate_funnel,verify_hmac,email_sequence,EMAIL_TEMPLATE_DAYS)
from .agents import run_agent,profile_dict,score_lead

router=APIRouter(prefix='/api/v3',tags=['GrowthOS 3.0'])
def auth(x_api_key:str|None=Header(None)):
 if not x_api_key or not secrets.compare_digest(x_api_key,settings().app_api_key):raise HTTPException(401,'Autorización requerida')
 return True

def dep():yield from session()
def j(obj):return json.dumps(obj,ensure_ascii=False,default=str)
def load(raw):return json.loads(raw or '{}')
def record(x):return {c.name:getattr(x,c.name) for c in x.__table__.columns}
def require(db,cls,id):
 x=db.get(cls,id)
 if not x:raise HTTPException(404,'Registro inexistente')
 return x

def audit(db,kind,ref,detail=''):
 db.add(Audit(action=kind,entity='growthos_v3',ref_id=str(ref),detail=str(detail)[:800]))

def paused(db):
 item=db.get(V3Preference,'emergency_stop')
 return bool(item and load(item.value_json).get('enabled',False))

def seed_v3(db):
 """Idempotent bootstrap. Prices from supplied 3.0 specification; available units UNKNOWN until sales confirmed."""
 ws=db.scalar(select(V3Business).where(V3Business.brand=='CORIVA'))
 if not ws:
  ws=V3Business(name='CORIVA PERÚ S.A.C.',brand='CORIVA',context_json=j({'country':'Perú','mode':'internal','verification':'operator_required'}))
  db.add(ws);db.flush()
 product=db.scalar(select(V3Product).where(V3Product.workspace_id==ws.id,V3Product.name=='CORIVA TradeOS'))
 if not product:
  product=V3Product(workspace_id=ws.id,name='CORIVA TradeOS',description='Software local para operación logística y comercio exterior; funcionalidades sujetas a documentación verificada',audience='Agencias de carga, operadores logísticos y empresas de comercio exterior en Perú',tiers_json=j([{'paid_license_from':1,'paid_license_to':5,'price_pen_igv_included':4547},{'paid_license_from':6,'paid_license_to':None,'price_pen_igv_included':5783}]),claims_json=j([]))
  db.add(product)
 for key,label in AGENT_ROLES.items():
  if not db.get(V3AgentConfig,key):db.add(V3AgentConfig(id=key,label=label,tools_json=j(['context_read','draft','quality_review'])))
 if not db.get(V3Preference,'emergency_stop'):db.add(V3Preference(name='emergency_stop',value_json=j({'enabled':False})))
 db.commit()
 return ws,product

class WorkspaceIn(BaseModel):
 name:str=Field(...,min_length=2,max_length=180)
 brand:str=Field(...,min_length=2,max_length=180)
 voice:str=Field('Profesional, concreto, humano',max_length=1200)
 color:str=Field('#2563eb',pattern=r'^#[a-fA-F0-9]{6}$')
 context:dict={}

@router.get('/workspaces',dependencies=[Depends(auth)])
def workspaces(db:Session=Depends(dep)):
 return [{**record(x),'context':load(x.context_json)} for x in db.scalars(select(V3Business)).all()]

@router.post('/workspaces',dependencies=[Depends(auth)])
def new_workspace(v:WorkspaceIn,db:Session=Depends(dep)):
 x=V3Business(name=v.name,brand=v.brand,voice=v.voice,color=v.color,context_json=j(v.context));db.add(x);db.commit();db.refresh(x);return record(x)

@router.put('/workspaces/{wid}',dependencies=[Depends(auth)])
def edit_workspace(wid:str,v:WorkspaceIn,db:Session=Depends(dep)):
 x=require(db,V3Business,wid);x.name=v.name;x.brand=v.brand;x.voice=v.voice;x.color=v.color;x.context_json=j(v.context);audit(db,'workspace_update',wid);db.commit();return record(x)

class ProductIn(BaseModel):
 workspace_id:str
 name:str=Field(...,min_length=3,max_length=160)
 description:str=Field('',max_length=5000)
 audience:str=Field('',max_length=3000)
 currency:str=Field('PEN',pattern=r'^[A-Z]{3}$')
 tiers:list[dict]=Field(default_factory=list,max_length=12)
 claims:list[str]=Field(default_factory=list,max_length=30)

@router.get('/products',dependencies=[Depends(auth)])
def products(db:Session=Depends(dep)):
 return [{**record(x),'tiers':load(x.tiers_json),'claims':load(x.claims_json)} for x in db.scalars(select(V3Product)).all()]

@router.post('/products',dependencies=[Depends(auth)])
def new_product(v:ProductIn,db:Session=Depends(dep)):
 require(db,V3Business,v.workspace_id)
 x=V3Product(workspace_id=v.workspace_id,name=v.name,description=v.description,audience=v.audience,currency=v.currency,tiers_json=j(v.tiers),claims_json=j(v.claims));db.add(x);db.commit();db.refresh(x);return record(x)

@router.put('/products/{pid}',dependencies=[Depends(auth)])
def edit_product(pid:str,v:ProductIn,db:Session=Depends(dep)):
 x=require(db,V3Product,pid)
 require(db,V3Business,v.workspace_id)
 for key in ('workspace_id','name','description','audience','currency'):setattr(x,key,getattr(v,key))
 x.tiers_json=j(v.tiers);x.claims_json=j(v.claims);audit(db,'product_update',pid);db.commit();return record(x)

class SaleIn(BaseModel):
 product_id:str
 lead_id:str=''
 amount_pen:float=Field(...,ge=0,le=10000000)
 paid:bool=False
 founder_free:bool=False
 invoice_ref:str=Field('',max_length=150)

@router.post('/sales',dependencies=[Depends(auth)])
def register_sale(v:SaleIn,db:Session=Depends(dep)):
 require(db,V3Product,v.product_id)
 if v.paid and not v.founder_free and not v.invoice_ref.strip():raise HTTPException(422,'Una venta pagada requiere referencia verificable del pago')
 if v.founder_free and (v.paid or v.amount_pen>0):raise HTTPException(422,'La licencia fundadora gratuita no cuenta como pagada')
 if v.invoice_ref and db.scalar(select(V3LicenseSale).where(V3LicenseSale.product_id==v.product_id,V3LicenseSale.invoice_ref==v.invoice_ref)):
  raise HTTPException(409,'Referencia de pago ya registrada')
 x=V3LicenseSale(**v.model_dump());db.add(x);audit(db,'sale_registered',v.product_id,'Pago declarado y referenciado por operador: '+str(v.paid));db.commit();return record(x)

@router.get('/products/{pid}/offer',dependencies=[Depends(auth)])
def offer(pid:str,db:Session=Depends(dep)):
 x=require(db,V3Product,pid)
 verified=db.scalar(select(func.count()).select_from(V3LicenseSale).where(V3LicenseSale.product_id==pid,V3LicenseSale.paid.is_(True),V3LicenseSale.founder_free.is_(False))) or 0
 tier=next((v for v in load(x.tiers_json) if verified+1>=v.get('paid_license_from',0) and (v.get('paid_license_to') is None or verified+1<=v['paid_license_to'])),None)
 return {'product_id':pid,'operator_attested_paid_sales':verified,'next_license_price':tier,'warning':'El contador refleja SOLO pagos registrados y verificados en GrowthOS; validar pagos históricos antes de ofrecer escasez o precio de lanzamiento.'}

class MatrixIn(BaseModel):
 workspace_id:str
 product_id:str
 problems:list[str]|None=None
 angles:list[str]|None=None
 formats:list[str]|None=None
 channel:str=Field('linkedin',max_length=40)
 limit:int=Field(100,ge=1,le=1000)
 persist:bool=True

@router.post('/content/matrix',dependencies=[Depends(auth)])
def matrix(v:MatrixIn,db:Session=Depends(dep)):
 p=require(db,V3Product,v.product_id)
 if p.workspace_id!=v.workspace_id:raise HTTPException(422,'Producto fuera del workspace')
 try:items=make_matrix(v.problems,v.angles,v.formats,v.channel,v.limit)
 except ValueError as e:raise HTTPException(422,str(e))
 saved=0
 if v.persist:
  existing={(r.problem,r.angle,r.format) for r in db.scalars(select(V3Idea).where(V3Idea.workspace_id==v.workspace_id,V3Idea.product_id==v.product_id)).all()}
  for item in items:
   key=(item['problem'],item['angle'],item['format'])
   if key in existing:continue
   db.add(V3Idea(workspace_id=v.workspace_id,product_id=v.product_id,problem=item['problem'],angle=item['angle'],format=item['format'],channel=item['channel'],score=item['score'],reasoning=j(item['explanation'])))
   existing.add(key);saved+=1
  db.commit()
 return {'total_potential':len(make_matrix(v.problems,v.angles,v.formats,v.channel,1000)),'returned':len(items),'stored_new':saved,'ideas':items,'ranking':'Heurístico y explicable; no datos de conversión observados'}

@router.get('/content/ideas',dependencies=[Depends(auth)])
def ideas(product_id:str='',db:Session=Depends(dep)):
 q=select(V3Idea).order_by(V3Idea.score.desc()).limit(1000)
 if product_id:q=q.where(V3Idea.product_id==product_id)
 return [record(x) for x in db.scalars(q).all()]

class AuditIn(BaseModel):
 text:str=Field(...,min_length=1,max_length=15000)
 brand:str=Field('CORIVA',max_length=120)
 threshold:int=Field(75,ge=0,le=100)
 kind:str=Field('copy',max_length=40)

@router.post('/content/audit',dependencies=[Depends(auth)])
def review(v:AuditIn,db:Session=Depends(dep)):
 result=audit_copy(v.text,v.brand,threshold=v.threshold)
 x=V3ContentReview(kind=v.kind,original=v.text,revised=result['revised'],rubric_json=j(result['rubric']),score=result['score'],approved=result['approved']);db.add(x);db.commit()
 return {'review_id':x.id,**result}

@router.get('/content/audits',dependencies=[Depends(auth)])
def reviews(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3ContentReview).order_by(V3ContentReview.created_at.desc()).limit(100)).all()]

class MagnetIn(BaseModel):
 workspace_id:str
 product_id:str
 title:str=Field(...,min_length=5,max_length=220)
 kind:str='calculator'
 config:dict={}

@router.post('/micromagnets',dependencies=[Depends(auth)])
def create_magnet(v:MagnetIn,db:Session=Depends(dep)):
 p=require(db,V3Product,v.product_id)
 if p.workspace_id!=v.workspace_id:raise HTTPException(422,'Producto fuera de workspace')
 if v.kind not in ('calculator','checklist'):raise HTTPException(422,'Tipos disponibles: calculator y checklist')
 x=V3Magnet(workspace_id=v.workspace_id,product_id=v.product_id,title=v.title,kind=v.kind,slug=slugify(v.title)+'-'+secrets.token_hex(3),config_json=j(v.config));db.add(x);db.commit();return record(x)

@router.get('/micromagnets/{mid}/export.pdf',dependencies=[Depends(auth)])
def micromagnet_pdf(mid:str,db:Session=Depends(dep)):
 from reportlab.lib.styles import getSampleStyleSheet
 from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,ListFlowable,ListItem
 from reportlab.lib.enums import TA_LEFT
 x=require(db,V3Magnet,mid)
 buf=BytesIO();doc=SimpleDocTemplate(buf,pagesize=(595,842),leftMargin=45,rightMargin=45,topMargin=45,bottomMargin=45)
 styles=getSampleStyleSheet();story=[Paragraph(html.escape(x.title),styles['Title']),Spacer(1,16),Paragraph('CORIVA PERÚ · Material orientativo, sin resultados garantizados.',styles['BodyText']),Spacer(1,14)]
 config=load(x.config_json)
 if x.kind=='checklist':
  items=config.get('items',[])
  if not isinstance(items,list):items=[]
  story.append(Paragraph('Checklist de revisión',styles['Heading2']))
  for item in items[:45]:story.append(Paragraph('[  ]  '+html.escape(str(item)[:300]),styles['BodyText']));story.append(Spacer(1,9))
 elif x.kind=='calculator':
  story.append(Paragraph('Calculadora de costo manual de operación',styles['Heading2']))
  story.append(Paragraph('Costo laboral mensual estimado = número de operaciones × minutos por operación ÷ 60 × costo laboral por hora.',styles['BodyText']))
  story.append(Spacer(1,10));story.append(Paragraph('La aplicación web permite introducir valores y obtener resultados numéricos verificables.',styles['BodyText']))
 doc.build(story);buf.seek(0)
 return StreamingResponse(buf,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="coriva-micromagnet.pdf"'})

@router.get('/micromagnets',dependencies=[Depends(auth)])
def magnets(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3Magnet).order_by(V3Magnet.created_at.desc())).all()]

@router.post('/micromagnets/{mid}/publish',dependencies=[Depends(auth)])
def publish_magnet(mid:str,db:Session=Depends(dep)):
 if paused(db):raise HTTPException(409,'Pausa global activa')
 if not settings().public_form_enabled:raise HTTPException(409,'PUBLIC_FORM_ENABLED=false; publicar solo tras configurar acceso público HTTPS')
 x=require(db,V3Magnet,mid);x.status='published';audit(db,'magnet_published',mid);db.commit();return record(x)

class CalculatorIn(BaseModel):
 operations:int=Field(...,ge=0,le=1000000)
 minutes:float=Field(...,ge=0,le=1440)
 hourly_cost_pen:float=Field(...,ge=0,le=100000)

@router.post('/public/micromagnets/{slug}/calculate')
def calculate_magnet(slug:str,v:CalculatorIn,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404,'Micromagnet no publicado')
 x=db.scalar(select(V3Magnet).where(V3Magnet.slug==slug,V3Magnet.status=='published'))
 if not x or x.kind!='calculator':raise HTTPException(404,'Calculadora no disponible')
 try:return manual_cost(v.operations,v.minutes,v.hourly_cost_pen)
 except ValueError as e:raise HTTPException(422,str(e))

@router.get('/public/micromagnets/{slug}',response_class=HTMLResponse)
def public_magnet(slug:str,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404)
 x=db.scalar(select(V3Magnet).where(V3Magnet.slug==slug,V3Magnet.status=='published'))
 if not x:raise HTTPException(404)
 x.views+=1;db.commit()
 title=html.escape(x.title)
 if x.kind=='checklist':
  items=load(x.config_json).get('items',[])
  body=''.join('<label><input type="checkbox"> '+html.escape(str(item)[:200])+'</label><p></p>' for item in items[:30])
 else:
  body='<form id="calc"><label>Operaciones mensuales <input id="ops" type="number" min="0" max="1000000" required></label><label>Minutos por operación <input id="mins" type="number" min="0" max="1440" step="0.5" required></label><label>Costo laboral por hora (S/) <input id="rate" type="number" min="0" max="100000" step="0.01" required></label><button>Calcular</button></form><output id="out" aria-live="polite"></output><script>document.querySelector("#calc").addEventListener("submit",async e=>{e.preventDefault();const r=await fetch(location.pathname+"/calculate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({operations:Number(ops.value),minutes:Number(mins.value),hourly_cost_pen:Number(rate.value)})});const d=await r.json();document.querySelector("#out").textContent=r.ok?"Costo manual estimado: S/ "+d.manual_labor_cost_pen.toFixed(2)+"; "+d.disclaimer:"Revisa los valores ingresados"})</script>'
 return '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'self\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; connect-src \'self\'"><title>'+title+'</title><style>body{font:17px system-ui;max-width:650px;margin:5vh auto;padding:24px;color:#14223a}label{display:block;margin:16px 0}input{padding:10px;border:1px solid #bbb;border-radius:8px}button{padding:12px 20px;background:#163f83;border:0;border-radius:9px;color:white}output{display:block;margin-top:24px}</style><h1>'+title+'</h1><p>Herramienta de diagnóstico de CORIVA. Los resultados son estimaciones, no ahorros garantizados.</p>'+body+'</html>'

class LandingIn(BaseModel):
 workspace_id:str
 product_id:str
 magnet_id:str=''
 headline:str=Field(...,min_length=5,max_length=220)
 subtitle:str=Field('',max_length=4000)
 proof:str=Field('',max_length=3000)
 cta:str=Field('Solicitar demostración',max_length=120)
 variant:str=Field('A',pattern=r'^[AB]$')

@router.post('/landings',dependencies=[Depends(auth)])
def create_landing(v:LandingIn,db:Session=Depends(dep)):
 p=require(db,V3Product,v.product_id)
 if p.workspace_id!=v.workspace_id:raise HTTPException(422,'Producto fuera del workspace')
 if v.magnet_id:require(db,V3Magnet,v.magnet_id)
 x=V3Landing(**v.model_dump(exclude={'variant'}),variant=v.variant,slug=slugify(v.headline)+'-'+secrets.token_hex(3));db.add(x);db.commit();return record(x)

@router.get('/landings',dependencies=[Depends(auth)])
def list_landings(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3Landing).order_by(V3Landing.created_at.desc())).all()]

@router.post('/landings/{lid}/publish',dependencies=[Depends(auth)])
def publish_landing(lid:str,db:Session=Depends(dep)):
 if paused(db) or not settings().public_form_enabled:raise HTTPException(409,'Deshabilitado por pausa global o PUBLIC_FORM_ENABLED=false')
 x=require(db,V3Landing,lid);x.status='published';audit(db,'landing_published',lid);db.commit();return record(x)

@router.get('/public/landings/{slug}',response_class=HTMLResponse)
def public_landing(slug:str,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404)
 x=db.scalar(select(V3Landing).where(V3Landing.slug==slug,V3Landing.status=='published'))
 if not x:raise HTTPException(404)
 x.visits+=1;db.commit()
 from .landing_factory import render_landing
 product=db.get(V3Product,x.product_id);workspace=db.get(V3Business,x.workspace_id)
 magnet=db.get(V3Magnet,x.magnet_id) if x.magnet_id else None
 return render_landing(x,product,workspace,magnet)

class PublicLead(BaseModel):
 name:str=Field(...,min_length=2,max_length=180)
 company:str=Field('',max_length=200)
 email:str=Field(...,min_length=5,max_length=240,pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
 need:str=Field(...,min_length=8,max_length=2000)
 privacy_accepted:bool
 consent_marketing:bool=False
 website_honeypot:str=''
 utm_source:str=Field('',max_length=70)
 utm_campaign:str=Field('',max_length=120)

_flood:dict[str,list[float]]=defaultdict(list)
@router.post('/public/landings/{slug}/leads')
def public_lead(slug:str,v:PublicLead,request:Request,db:Session=Depends(dep)):
 if not settings().public_form_enabled:raise HTTPException(404)
 landing=db.scalar(select(V3Landing).where(V3Landing.slug==slug,V3Landing.status=='published'))
 if not landing:raise HTTPException(404)
 if v.website_honeypot:return {'accepted':True,'duplicate':False}
 if not v.privacy_accepted:raise HTTPException(422,'Es necesaria la aceptación de privacidad')
 ip=request.client.host if request.client else 'unknown';now=time.monotonic()
 history=_flood[ip]=[t for t in _flood[ip] if now-t<120]
 if len(history)>=6:raise HTTPException(429,'Demasiados intentos')
 history.append(now)
 existing=db.scalar(select(Lead).where(Lead.email==v.email.lower(),Lead.source=='v3:'+landing.id))
 if existing:return {'accepted':True,'duplicate':True}
 lead=Lead(name=v.name,company=v.company,email=v.email.lower(),need=v.need,source='v3:'+landing.id,privacy_accepted=True,consent_marketing=v.consent_marketing)
 lead.score=score_lead(v.name,v.company,v.email,v.need,0)
 db.add(lead);landing.signups+=1;db.flush()
 audit(db,'landing_lead',landing.id,j({'lead_id':lead.id,'utm_source':v.utm_source,'utm_campaign':v.utm_campaign}))
 db.commit()
 # Dispatch only internally enabled, validated workflows. A failure does not lose the captured lead.
 for f in db.scalars(select(V3Funnel).where(V3Funnel.workspace_id==landing.workspace_id,V3Funnel.enabled.is_(True))).all():
  try:trigger(f.id,TriggerIn(lead_id=lead.id,event_type='lead_created',event_key='landing:'+landing.id+':'+lead.id),db)
  except Exception as exc:
   audit(db,'funnel_dispatch_error',f.id,type(exc).__name__);db.commit()
 return {'accepted':True,'duplicate':False}

class SequenceIn(BaseModel):
 workspace_id:str
 product_id:str
 name:str=Field(...,min_length=4,max_length=160)
 messages:list[dict]|None=None

@router.post('/email/sequences',dependencies=[Depends(auth)])
def create_sequence(v:SequenceIn,db:Session=Depends(dep)):
 p=require(db,V3Product,v.product_id)
 if p.workspace_id!=v.workspace_id:raise HTTPException(422,'Producto fuera del workspace')
 messages=v.messages or email_sequence(p.name)
 if not 1<=len(messages)<=20 or any(not isinstance(m.get('day'),int) or m['day']<0 or m['day']>365 or not m.get('subject') or not m.get('body') for m in messages):raise HTTPException(422,'Secuencia inválida')
 x=V3EmailSequence(workspace_id=v.workspace_id,product_id=v.product_id,name=v.name,messages_json=j(messages));db.add(x);db.commit();return record(x)

@router.get('/email/sequences',dependencies=[Depends(auth)])
def sequences(db:Session=Depends(dep)):return [{**record(x),'messages':load(x.messages_json)} for x in db.scalars(select(V3EmailSequence)).all()]

@router.post('/email/sequences/{sid}/enable',dependencies=[Depends(auth)])
def enable_sequence(sid:str,db:Session=Depends(dep)):
 if paused(db):raise HTTPException(409,'Pausa global activa')
 x=require(db,V3EmailSequence,sid);x.enabled=True;audit(db,'email_sequence_enabled',sid);db.commit();return record(x)

class EnrollIn(BaseModel):
 sequence_id:str
 lead_id:str

@router.post('/email/enroll',dependencies=[Depends(auth)])
def enroll(v:EnrollIn,db:Session=Depends(dep)):
 x=require(db,V3EmailSequence,v.sequence_id);lead=require(db,Lead,v.lead_id)
 if not x.enabled:raise HTTPException(409,'Secuencia no habilitada')
 if not lead.consent_marketing or not lead.email:raise HTTPException(403,'Contacto sin consentimiento comercial o sin email')
 if paused(db):raise HTTPException(409,'Pausa global activa')
 queued=0
 for step,m in enumerate(load(x.messages_json)):
  old=db.scalar(select(V3EmailQueue).where(V3EmailQueue.sequence_id==x.id,V3EmailQueue.lead_id==lead.id,V3EmailQueue.step==step))
  if old:continue
  db.add(V3EmailQueue(sequence_id=x.id,lead_id=lead.id,step=step,scheduled_at=utcnow()+timedelta(days=m['day'])));queued+=1
 db.commit();return {'queued':queued,'status':'queued_not_sent','outbound_enabled':settings().email_outbound_enabled}

def unsubscribe_token(lead_id:str)->str:
 return hmac.new(settings().app_api_key.encode(),('unsubscribe:'+lead_id).encode(),hashlib.sha256).hexdigest()

@router.get('/public/email/unsubscribe/{lead_id}/{token}',response_class=HTMLResponse)
def unsubscribe_form(lead_id:str,token:str):
 if not hmac.compare_digest(token,unsubscribe_token(lead_id)):raise HTTPException(404)
 return '<!doctype html><html lang="es"><meta charset="utf-8"><title>Darse de baja</title><body style="max-width:560px;margin:8vh auto;font:18px system-ui"><h1>Cancelar comunicaciones comerciales</h1><p>Confirma que deseas dejar de recibir correos promocionales de CORIVA.</p><form method="post"><button style="padding:12px">Confirmar baja</button></form></body></html>'

@router.post('/public/email/unsubscribe/{lead_id}/{token}')
def unsubscribe_public(lead_id:str,token:str,db:Session=Depends(dep)):
 if not hmac.compare_digest(token,unsubscribe_token(lead_id)):raise HTTPException(404)
 lead=require(db,Lead,lead_id);lead.consent_marketing=False
 for row in db.scalars(select(V3EmailQueue).where(V3EmailQueue.lead_id==lead_id,V3EmailQueue.status=='queued')).all():row.status='suppressed'
 audit(db,'public_unsubscribe',lead_id)
 db.commit();return {'ok':True,'unsubscribe':True}

@router.get('/email/queue',dependencies=[Depends(auth)])
def email_queue(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3EmailQueue).order_by(V3EmailQueue.scheduled_at).limit(300)).all()]

@router.post('/email/stop/{lead_id}',dependencies=[Depends(auth)])
def stop_email(lead_id:str,db:Session=Depends(dep)):
 lead=require(db,Lead,lead_id);lead.consent_marketing=False
 for q in db.scalars(select(V3EmailQueue).where(V3EmailQueue.lead_id==lead_id,V3EmailQueue.status=='queued')).all():q.status='suppressed'
 audit(db,'email_optout',lead_id);db.commit();return {'ok':True}

class FunnelIn(BaseModel):
 workspace_id:str
 name:str=Field(...,min_length=4,max_length=160)
 definition:dict

@router.post('/funnels',dependencies=[Depends(auth)])
def create_funnel(v:FunnelIn,db:Session=Depends(dep)):
 require(db,V3Business,v.workspace_id)
 try:validation=validate_funnel(v.definition)
 except ValueError as e:raise HTTPException(422,str(e))
 x=V3Funnel(workspace_id=v.workspace_id,name=v.name,definition_json=j(v.definition));db.add(x);db.commit();return {'funnel':record(x),'validation':validation}

@router.get('/funnels',dependencies=[Depends(auth)])
def funnels(db:Session=Depends(dep)):return [{**record(x),'definition':load(x.definition_json)} for x in db.scalars(select(V3Funnel)).all()]

@router.post('/funnels/{fid}/enable',dependencies=[Depends(auth)])
def enable_funnel(fid:str,db:Session=Depends(dep)):
 if paused(db):raise HTTPException(409,'Pausa global activa')
 x=require(db,V3Funnel,fid);x.enabled=True;audit(db,'funnel_enabled',fid);db.commit();return record(x)

class TriggerIn(BaseModel):
 lead_id:str
 event_type:str=Field(...,max_length=60)
 event_key:str=Field(...,min_length=8,max_length=100)

@router.post('/funnels/{fid}/trigger',dependencies=[Depends(auth)])
def trigger(fid:str,v:TriggerIn,db:Session=Depends(dep)):
 if paused(db):raise HTTPException(409,'Pausa global activa')
 funnel=require(db,V3Funnel,fid);lead=require(db,Lead,v.lead_id)
 if not funnel.enabled:raise HTTPException(409,'Workflow deshabilitado')
 definition=load(funnel.definition_json)
 try:validation=validate_funnel(definition)
 except ValueError as e:raise HTTPException(422,str(e))
 node_map={n['id']:n for n in definition['nodes']}
 start_node=next(n for n in definition['nodes'] if n['type']=='trigger')
 ev_id=hashlib.sha256((fid+':'+v.event_key).encode()).hexdigest()
 old=db.scalar(select(V3FunnelEvent).where(V3FunnelEvent.event_key==ev_id))
 if old:return {'duplicate':True,'event':record(old)}
 ev=V3FunnelEvent(funnel_id=fid,lead_id=lead.id,event_type=v.event_type,event_key=ev_id,status='running');db.add(ev)
 actions=[]
 if (start_node.get('config') or {}).get('event_type') not in (None,v.event_type):
  ev.status='skipped';ev.state_json=j({'reason':'unmatched_trigger'});db.commit();return {'duplicate':False,'actions':[],'event':record(ev)}
 adjacency={n['id']:[] for n in definition['nodes']}
 for edge in definition['edges']:adjacency[edge['from']].append(edge)
 active={start_node['id']};halt=False
 for nid in validation['order']:
  if nid not in active or halt:continue
  n=node_map[nid];typ=n['type'];cfg=n.get('config') or {};branch='next'
  if typ=='lead_score':
   lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget);actions.append('lead_scored')
   if 'min_score' in cfg:branch='yes' if lead.score>=float(cfg['min_score']) else 'no'
  elif typ=='lead_tag':
   tag=re.sub(r'[^a-zA-Z0-9_ -]','',str(cfg.get('tag','')))[:45]
   if tag and ('[Tag:'+tag+']') not in lead.notes:lead.notes+='\n[Tag:'+tag+']'
   actions.append('lead_tagged')
  elif typ=='queue_email':
   seq=db.get(V3EmailSequence,str(cfg.get('sequence_id','')))
   if seq and seq.enabled and lead.consent_marketing and lead.email:
    for step,msg in enumerate(load(seq.messages_json)):
     if not db.scalar(select(V3EmailQueue).where(V3EmailQueue.sequence_id==seq.id,V3EmailQueue.lead_id==lead.id,V3EmailQueue.step==step)):
      db.add(V3EmailQueue(sequence_id=seq.id,lead_id=lead.id,step=step,scheduled_at=utcnow()+timedelta(days=msg['day'])))
    actions.append('email_queued_not_sent')
   else:actions.append('email_blocked_no_consent_or_sequence')
  elif typ=='notify_operator':audit(db,'funnel_notification',fid,'Revisar '+lead.id);actions.append('internal_notification')
  elif typ=='approval_gate':
   db.add(Approval(run_id='',kind='v3_funnel',target_id=ev.id,title='Aprobar flujo '+funnel.name,details_json=j({'lead_id':lead.id})))
   actions.append('approval_requested');halt=True
  elif typ=='stop':halt=True
  if not halt:
   for edge in adjacency[nid]:
    if edge.get('on','next')==branch or edge.get('on','next')=='next':active.add(edge['to'])
 ev.status='completed';ev.state_json=j({'actions':actions});audit(db,'funnel_trigger',fid,ev.event_key);db.commit();return {'duplicate':False,'actions':actions,'event':record(ev)}

class VideoIn(BaseModel):
 product_id:str
 kind:str=Field('reel',max_length=60)
 brief:dict

@router.post('/videos',dependencies=[Depends(auth)])
def video_create(v:VideoIn,db:Session=Depends(dep)):
 require(db,V3Product,v.product_id)
 job=V3VideoJob(product_id=v.product_id,kind=v.kind,brief_json=j(v.brief));db.add(job);db.commit();return record(job)

@router.get('/videos',dependencies=[Depends(auth)])
def video_list(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3VideoJob).order_by(V3VideoJob.created_at.desc())).all()]

@router.post('/videos/{jid}/submit',dependencies=[Depends(auth)])
async def video_submit(jid:str,db:Session=Depends(dep)):
 if paused(db):raise HTTPException(409,'Pausa global activa')
 s=settings()
 if not (s.video_factory_url and s.video_factory_api_key):raise HTTPException(409,'Video Factory requiere URL y token configurados; no hay integración real conectada')
 job=require(db,V3VideoJob,jid)
 if job.status not in ('draft','error'):raise HTTPException(409,'Trabajo ya enviado; evitar duplicación')
 payload={'schema_version':'1.0','idempotency_key':job.id,'kind':job.kind,'brief':load(job.brief_json)}
 # Adapter contract, not an assertion that existing Video Factory already implements it.
 try:
  async with httpx.AsyncClient(timeout=15) as client:
   r=await client.post(s.video_factory_url.rstrip('/')+s.video_factory_create_path,headers={'Authorization':'Bearer '+s.video_factory_api_key,'X-Idempotency-Key':job.id},json=payload)
   r.raise_for_status();data=r.json()
  if not isinstance(data.get('job_id'),str) or not data['job_id']:raise ValueError('Respuesta Video Factory no cumple contrato: job_id')
  job.remote_id=data['job_id'];job.status='submitted';job.result_json=j(data);db.commit();return record(job)
 except (httpx.HTTPError,ValueError) as exc:
  job.status='uncertain';job.error=type(exc).__name__+': requiere conciliación antes de reintentar';db.commit()
  raise HTTPException(502,job.error)

@router.get('/videos/{jid}/refresh',dependencies=[Depends(auth)])
async def video_refresh(jid:str,db:Session=Depends(dep)):
 job=require(db,V3VideoJob,jid);s=settings()
 if not job.remote_id or not s.video_factory_url:raise HTTPException(409,'No hay trabajo remoto verificado')
 try:
  async with httpx.AsyncClient(timeout=15) as client:
   r=await client.get(s.video_factory_url.rstrip('/')+s.video_factory_status_path.replace('{job_id}',quote(job.remote_id,safe='')),headers={'Authorization':'Bearer '+s.video_factory_api_key})
   r.raise_for_status();result=r.json()
  job.status=str(result.get('status','unknown'))[:35];job.result_json=j(result);db.commit();return record(job)
 except (httpx.HTTPError,ValueError) as exc:raise HTTPException(502,'No se pudo consultar Video Factory: '+type(exc).__name__)

@router.get('/agents',dependencies=[Depends(auth)])
def agents_v3(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3AgentConfig)).all()]

class AgentConfigIn(BaseModel):
 instruction:str=Field('',max_length=2500)
 enabled:bool=True
 provider:str=Field('inherited',pattern=r'^(inherited|rules|ollama|openai|compatible)$')

@router.put('/agents/{aid}',dependencies=[Depends(auth)])
def agent_config(aid:str,v:AgentConfigIn,db:Session=Depends(dep)):
 x=require(db,V3AgentConfig,aid);x.instruction=v.instruction;x.enabled=v.enabled;x.provider=v.provider;db.commit();return record(x)

ROLE_MAP={'marketing_director':'director','market_researcher':'research','audience_analyst':'research',
 'content_strategist':'creative','content_chef':'creative','copywriter':'creative','content_auditor':'creative',
 'disruptive_ideas':'creative','micromagnet_creator':'creative','sales_scriptwriter':'video',
 'funnel_architect':'director','email_specialist':'sales','lead_qualifier':'sales','sales_assistant':'sales',
 'revenue_analyst':'analyst','growth_optimizer':'analyst','autopilot_orchestrator':'director'}
class AgentExecute(BaseModel):
 product_id:str
 objective:str=Field(...,min_length=10,max_length=1500)

@router.post('/agents/{aid}/execute',dependencies=[Depends(auth)])
async def agent_execute(aid:str,v:AgentExecute,db:Session=Depends(dep)):
 config=require(db,V3AgentConfig,aid);p=require(db,V3Product,v.product_id)
 if not config.enabled:raise HTTPException(409,'Agente deshabilitado')
 if paused(db):raise HTTPException(409,'Pausa global activa')
 # Explicit provider overrides cannot silently claim another provider. User must configure env accordingly.
 from .model_hub import runtime_model
 if config.provider not in ('inherited',runtime_model()[0]):raise HTTPException(409,'Proveedor del agente distinto al seleccionado en Model Hub')
 workspace=require(db,V3Business,p.workspace_id);approved_claims=load(p.claims_json)
 instruction='Objetivo: '+v.objective+'\nMarca:'+workspace.brand+'\nProducto:'+p.name+'\nDescripción:'+p.description+'\nAudiencia:'+p.audience+'\nClaims verificados por el operador:'+j(approved_claims)+'\nRestricciones:'+config.instruction+'\nNo ejecutar publicación, envío ni gasto.'
 trace=V3AgentTrace(agent_id=aid,action='execute',status='running');db.add(trace);db.flush();start=time.monotonic()
 try:
  result=await run_agent(ROLE_MAP[aid],{'name':workspace.name,'offer':p.name+' '+p.description,'audience':p.audience,'proof':j(approved_claims)},instruction)
  trace.status='completed';trace.detail_json=j({'provider':result['provider'],'draft':result.get('draft','')[:500]});config.calls+=1
 except Exception as exc:
  trace.status='error';trace.detail_json=j({'error_type':type(exc).__name__});config.errors+=1;db.commit();raise HTTPException(502,'Fallo al ejecutar el agente: '+type(exc).__name__)
 trace.duration_ms=int((time.monotonic()-start)*1000);db.commit()
 return {'trace_id':trace.id,'agent_id':aid,'result':result,'cost_usd':None,'note':'Tokens/costo no reportados por el proveedor actual; no se inventa importe'}

@router.get('/agents/traces',dependencies=[Depends(auth)])
def traces(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3AgentTrace).order_by(V3AgentTrace.created_at.desc()).limit(100)).all()]

class StopIn(BaseModel):
 enabled:bool

@router.put('/safety/emergency-stop',dependencies=[Depends(auth)])
def emergency(v:StopIn,db:Session=Depends(dep)):
 obj=db.get(V3Preference,'emergency_stop')
 if not obj:obj=V3Preference(name='emergency_stop');db.add(obj)
 obj.value_json=j({'enabled':v.enabled});audit(db,'emergency_stop',v.enabled);db.commit();return {'enabled':v.enabled}

@router.get('/safety',dependencies=[Depends(auth)])
def safety(db:Session=Depends(dep)):
 return {'emergency_stop':paused(db),'email_outbound_enabled':settings().email_outbound_enabled,'public_form_enabled':settings().public_form_enabled,'ad_spending':'always_requires_approval','publish_requires_approval':True}

@router.get('/integrations',dependencies=[Depends(auth)])
def integration_v3():
 s=settings()
 info={
 'ollama':bool(s.ai_provider=='ollama' and s.ollama_url),'openai':bool(s.ai_provider=='openai' and s.openai_api_key),
 'meta':bool(s.meta_token and s.meta_ad_account_id),'whatsapp':bool(s.whatsapp_token and s.whatsapp_phone_number_id),
 'google_ads':bool(s.google_ads_client_id and s.google_ads_refresh_token),
 'video_factory':bool(s.video_factory_url and s.video_factory_api_key),
 'smtp':bool(s.smtp_host and s.smtp_from and s.smtp_username and s.smtp_password),
 'tiktok':False,'linkedin_publishing':False,'youtube':False,'instagram_comments':False}
 return {'integrations':{k:{'configured':v,'verified_live':False,'note':'Configurar no equivale a prueba real; verificar permisos y realizar smoke test'} for k,v in info.items()},'external_actions_default':'OFF'}

class SignalIn(BaseModel):
 platform:str=Field(...,pattern=r'^(instagram|facebook|tiktok|linkedin|youtube|whatsapp)$')
 event_id:str=Field(...,min_length=5,max_length=160)
 kind:str=Field(...,max_length=50)
 text:str=Field('',max_length=4000)

@router.post('/social/ingest')
async def social_ingest(request:Request, x_coriva_signature:str|None=Header(None),db:Session=Depends(dep)):
 s=settings();body=await request.body()
 if not verify_hmac(s.social_event_secret,body,x_coriva_signature or ''):raise HTTPException(401,'Firma HMAC inválida')
 try:v=SignalIn.model_validate_json(body)
 except Exception:raise HTTPException(422,'Evento inválido')
 old=db.scalar(select(V3Signal).where(V3Signal.event_id==v.event_id))
 if old:return {'ok':True,'duplicate':True}
 x=V3Signal(platform=v.platform,event_id=v.event_id,kind=v.kind,text=v.text,action='review');db.add(x);audit(db,'social_signal',v.platform,v.kind);db.commit()
 return {'ok':True,'duplicate':False,'action':'review_no_automated_dm'}

@router.get('/social/signals',dependencies=[Depends(auth)])
def signals(db:Session=Depends(dep)):return [record(x) for x in db.scalars(select(V3Signal).order_by(V3Signal.received_at.desc()).limit(200)).all()]

@router.get('/revenue',dependencies=[Depends(auth)])
def revenue(db:Session=Depends(dep)):
 leads=db.scalar(select(func.count()).select_from(Lead)) or 0
 qualified=db.scalar(select(func.count()).select_from(Lead).where(Lead.status.in_(['calificado','reunion','propuesta','ganado']))) or 0
 meetings=db.scalar(select(func.count()).select_from(Meeting)) or 0
 sale_total=db.scalar(select(func.sum(V3LicenseSale.amount_pen)).where(V3LicenseSale.paid.is_(True),V3LicenseSale.founder_free.is_(False))) or 0
 campaigns=db.scalar(select(func.count()).select_from(Campaign)) or 0
 published_landings=db.scalar(select(func.count()).select_from(V3Landing).where(V3Landing.status=='published')) or 0
 by_currency={}
 for currency,total in db.execute(select(Metric.currency,func.sum(Metric.spend)).group_by(Metric.currency)).all():by_currency[currency or 'UNKNOWN']=float(total or 0)
 return {'leads':leads,'qualified':qualified,'meetings':meetings,'paid_licenses_value_pen':float(sale_total),'campaign_drafts_or_active':campaigns,
 'published_landings':published_landings,'media_spend_by_currency':by_currency,
 'roi':None,'roas':None,'note':'ROI/ROAS no calculados sin atribución y costos completos verificables. Datos observados exclusivamente.'}

@router.get('/editorial',dependencies=[Depends(auth)])
def editorial(product_id:str='',db:Session=Depends(dep)):
 q=select(V3EditorialItem).order_by(V3EditorialItem.scheduled_for).limit(365)
 if product_id:q=q.where(V3EditorialItem.product_id==product_id)
 return [record(x) for x in db.scalars(q).all()]

@router.post('/pilot/tradeos',dependencies=[Depends(auth)])
def tradeos_pilot(db:Session=Depends(dep)):
 ws,product=seed_v3(db)
 existing=db.scalar(select(V3CampaignLink).where(V3CampaignLink.product_id==product.id))
 if existing:return {'created':False,'campaign_id':existing.campaign_id,'landing_id':existing.landing_id,'magnet_id':existing.magnet_id,'sequence_id':existing.sequence_id,'funnel_id':existing.funnel_id,'warning':'Piloto existente, no se duplicó ni publicó'}
 magnet=V3Magnet(workspace_id=ws.id,product_id=product.id,title='Calculadora de costo de tareas manuales TradeOS',kind='calculator',slug='costos-manuales-tradeos-'+secrets.token_hex(3),config_json=j({'currency':'PEN','variables':['operations','minutes','hourly_cost_pen']}))
 landing=V3Landing(workspace_id=ws.id,product_id=product.id,headline='Controla tus operaciones logísticas con información centralizada',subtitle='Conoce CORIVA TradeOS y solicita una demostración. Beneficios específicos sujetos a validación.',cta='Solicitar demostración',slug='demo-tradeos-'+secrets.token_hex(3))
 sequence=V3EmailSequence(workspace_id=ws.id,product_id=product.id,name='TradeOS: seguimiento educativo consentido',messages_json=j(email_sequence(product.name)))
 db.add_all([magnet,landing,sequence]);db.flush();landing.magnet_id=magnet.id
 funnel_definition={'nodes':[{'id':'start','type':'trigger','config':{'event_type':'lead_created'}},{'id':'score','type':'lead_score'},{'id':'notify','type':'notify_operator'},{'id':'email','type':'queue_email','config':{'sequence_id':sequence.id}},{'id':'stop','type':'stop'}], 'edges':[{'from':'start','to':'score'},{'from':'score','to':'notify'},{'from':'notify','to':'email'},{'from':'email','to':'stop'}]}
 funnel=V3Funnel(workspace_id=ws.id,name='TradeOS: captación hacia CRM',definition_json=j(funnel_definition));db.add(funnel);db.flush()
 campaign=Campaign(name='TradeOS · campaña 30 días · borrador',platform='meta',objective='leads',audience=product.audience,message='Solicita una demostración del software TradeOS. Sin compromisos de ahorro o resultados.',budget_daily=15,status='borrador');db.add(campaign);db.flush()
 link=V3CampaignLink(product_id=product.id,campaign_id=campaign.id,magnet_id=magnet.id,landing_id=landing.id,sequence_id=sequence.id,funnel_id=funnel.id);db.add(link)
 start_day=datetime.now(ZoneInfo('America/Lima')).replace(hour=10,minute=0,second=0,microsecond=0)
 for idx,item in enumerate(make_matrix(limit=30)):
  idea=db.scalar(select(V3Idea).where(V3Idea.workspace_id==ws.id,V3Idea.product_id==product.id,V3Idea.problem==item['problem'],V3Idea.angle==item['angle'],V3Idea.format==item['format']))
  if not idea:
   idea=V3Idea(workspace_id=ws.id,product_id=product.id,problem=item['problem'],angle=item['angle'],format=item['format'],channel=item['channel'],score=item['score'],reasoning=j(item['explanation']))
   db.add(idea);db.flush()
  db.add(V3EditorialItem(product_id=product.id,campaign_id=campaign.id,content_idea_id=idea.id,scheduled_for=(start_day+timedelta(days=idx)).replace(tzinfo=None),channel=item['channel'],title=item['problem'],caption=f'{item["problem"]}: {item["angle"]}. Contenido por redactar y validar.',status='draft'))
  if idx<5:
   db.add(Creative(title='TradeOS · '+item['angle'],headline=item['problem'],body=f'{item["problem"]}. Conoce cómo podría gestionarse este proceso con CORIVA TradeOS. Solicita una demostración.',cta='Solicitar demostración',channel='linkedin',status='borrador'))
 db.add(V3VideoJob(product_id=product.id,kind='reel',brief_json=j({'name':'Demo TradeOS 30s','source':'Grabaciones reales de software, pendientes de aportar por CORIVA','cta':'Solicita demostración'})))
 audit(db,'tradeos_pilot_drafts',campaign.id,'No se publicó ni envió contenido')
 db.commit()
 return {'created':True,'campaign_id':campaign.id,'product_id':product.id,'landing_id':landing.id,'magnet_id':magnet.id,'sequence_id':sequence.id,'funnel_id':funnel.id,'ideas':30,'editorial_days':30,'email_steps':5,'external_actions':0,'status':'draft_only','paid_sales_verified':0,'note':'La disponibilidad de precio de lanzamiento requiere registrar ventas verificadas existentes'}

@router.post('/pilot/product/{pid}',dependencies=[Depends(auth)])
def product_pilot(pid:str,db:Session=Depends(dep)):
 """Creates an idempotent, PRODUCT-SCOPED draft package; never publishes or sends."""
 product=require(db,V3Product,pid);workspace=require(db,V3Business,product.workspace_id)
 if paused(db):raise HTTPException(409,'Pausa global activada')
 existing=db.scalar(select(V3CampaignLink).where(V3CampaignLink.product_id==product.id))
 if existing:return {'created':False,'campaign_id':existing.campaign_id,'product_id':pid,'landing_id':existing.landing_id,'magnet_id':existing.magnet_id,'sequence_id':existing.sequence_id,'funnel_id':existing.funnel_id,'status':'already_exists'}
 checklist=V3Magnet(workspace_id=workspace.id,product_id=pid,title='Checklist para evaluar '+product.name,kind='checklist',slug='check-'+slugify(product.name)+'-'+secrets.token_hex(3),config_json=j({'items':['Identificar el problema principal','Documentar el proceso actual','Estimar tiempos y costos observables','Definir el resultado deseado','Identificar responsables internos','Solicitar información y demostración de la solución']}))
 landing=V3Landing(workspace_id=workspace.id,product_id=pid,headline='Conoce '+product.name,subtitle=(product.description[:400] or 'Conversemos sobre las necesidades de tu negocio'),cta='Solicitar información',slug='demo-'+slugify(product.name)+'-'+secrets.token_hex(3))
 sequence=V3EmailSequence(workspace_id=workspace.id,product_id=pid,name=product.name+' · secuencia educativa',messages_json=j(email_sequence(product.name)))
 db.add_all([checklist,landing,sequence]);db.flush();landing.magnet_id=checklist.id
 funnel=V3Funnel(workspace_id=workspace.id,name=product.name+' · captación CRM',definition_json=j({'nodes':[{'id':'start','type':'trigger','config':{'event_type':'lead_created'}},{'id':'score','type':'lead_score'},{'id':'notify','type':'notify_operator'},{'id':'stop','type':'stop'}],'edges':[{'from':'start','to':'score'},{'from':'score','to':'notify'},{'from':'notify','to':'stop'}]}))
 db.add(funnel);db.flush()
 campaign=Campaign(name=product.name[:115]+' · campaña de 30 días · borrador',platform='organic',objective='leads',audience=product.audience,message='Conoce '+product.name+'. Consulta su alcance y solicita información.',budget_daily=0,status='borrador')
 db.add(campaign);db.flush()
 db.add(V3CampaignLink(product_id=pid,campaign_id=campaign.id,magnet_id=checklist.id,landing_id=landing.id,sequence_id=sequence.id,funnel_id=funnel.id))
 problems=['Identificar necesidades del comprador','Comprender el proceso actual','Errores y puntos de fricción','Costos y tiempo observable','Criterios para seleccionar software','Dudas frecuentes antes de comprar','Objeciones comerciales reales','Cómo evaluar alternativas','Preguntas para una demostración','Qué información pedir al proveedor']
 day=datetime.now(ZoneInfo('America/Lima')).replace(hour=10,minute=0,second=0,microsecond=0)
 for idx,item in enumerate(make_matrix(problems=problems,limit=30)):
  idea=db.scalar(select(V3Idea).where(V3Idea.workspace_id==workspace.id,V3Idea.product_id==pid,V3Idea.problem==item['problem'],V3Idea.angle==item['angle'],V3Idea.format==item['format']))
  if not idea:
   idea=V3Idea(workspace_id=workspace.id,product_id=pid,problem=item['problem'],angle=item['angle'],format=item['format'],channel=item['channel'],score=item['score'],reasoning=j(item['explanation']))
   db.add(idea);db.flush()
  db.add(V3EditorialItem(product_id=pid,campaign_id=campaign.id,content_idea_id=idea.id,scheduled_for=(day+timedelta(days=idx)).replace(tzinfo=None),channel=item['channel'],title=item['problem'],caption=item['angle']+' aplicado a '+product.name+'; redactar y comprobar antes de publicar.',status='draft'))
  if idx<5:db.add(Creative(title=product.name[:95]+' · '+item['angle'],headline=item['problem'],body='¿Cómo aborda tu empresa '+item['problem'].lower()+'? Conoce '+product.name+'. Solicita información para evaluar si es adecuado para tu operación.',cta='Solicitar información',channel='linkedin',status='borrador'))
 db.add(V3VideoJob(product_id=pid,kind='reel',brief_json=j({'title':'Presentación de '+product.name,'product_id':pid,'source':'Aportar material autorizado; sin escenas generadas todavía','cta':'Solicita información'})))
 audit(db,'product_pilot_drafts',campaign.id,'Nuevo producto: '+product.name[:90])
 db.commit()
 return {'created':True,'campaign_id':campaign.id,'product_id':pid,'landing_id':landing.id,'magnet_id':checklist.id,'sequence_id':sequence.id,'funnel_id':funnel.id,'ideas':30,'editorial_days':30,'email_steps':5,'external_actions':0,'status':'draft_only'}

# Worker helper: actual SMTP send is fully opt-in; uncertain SMTP outcomes are never retried automatically.
def deliver_due_emails(limit=10):
 s=settings()
 if not s.email_outbound_enabled:return {'status':'disabled','sent':0}
 if not all([s.smtp_host,s.smtp_from,s.smtp_username,s.smtp_password]):return {'status':'missing_credentials','sent':0}
 if urlparse(s.email_public_base_url).scheme!='https' or not urlparse(s.email_public_base_url).netloc:return {'status':'missing_https_unsubscribe_url','sent':0}
 with SessionLocal() as db:
  if paused(db):return {'status':'emergency_stop','sent':0}
  sent_today=db.scalar(select(func.count()).select_from(V3EmailQueue).where(V3EmailQueue.status=='sent',V3EmailQueue.sent_at>=utcnow().replace(hour=0,minute=0,second=0))) or 0
  if sent_today>=s.email_daily_limit:return {'status':'daily_limit','sent':0}
  rows=db.scalars(select(V3EmailQueue).where(V3EmailQueue.status=='queued',V3EmailQueue.scheduled_at<=utcnow()).order_by(V3EmailQueue.scheduled_at).limit(min(limit,s.email_daily_limit-sent_today))).all()
  delivered=0
  for row in rows:
   lead=db.get(Lead,row.lead_id);seq=db.get(V3EmailSequence,row.sequence_id)
   recent_reply=bool(lead and db.scalar(select(Touch).where(Touch.lead_id==lead.id,Touch.direction=='in',Touch.created_at>row.created_at)))
   if not lead or not seq or not seq.enabled or not lead.consent_marketing or not lead.email or lead.status in ('reunion','propuesta','ganado','perdido') or recent_reply:
    row.status='suppressed';db.commit();continue
   messages=load(seq.messages_json)
   if row.step>=len(messages):row.status='error';db.commit();continue
   msg=messages[row.step];row.status='sending';db.commit()
   try:
    unsubscribe=s.email_public_base_url.rstrip('/')+'/api/v3/public/email/unsubscribe/'+lead.id+'/'+unsubscribe_token(lead.id)
    letter=EmailMessage();letter['From']=s.smtp_from;letter['To']=lead.email;letter['Subject']=msg['subject'];letter['List-Unsubscribe']='<'+unsubscribe+'>';letter.set_content(msg['body']+'\n\nPara darte de baja de comunicaciones comerciales, abre: '+unsubscribe)
    with smtplib.SMTP(s.smtp_host,s.smtp_port,timeout=12) as conn:
     conn.starttls(context=ssl.create_default_context());conn.login(s.smtp_username,s.smtp_password);conn.send_message(letter)
    row.status='sent';row.sent_at=utcnow();delivered+=1
   except Exception as exc:
    row.status='uncertain';row.error=type(exc).__name__+'; no reintentar automáticamente sin comprobar el proveedor'
   db.commit()
  return {'status':'processed','sent':delivered,'considered':len(rows)}
