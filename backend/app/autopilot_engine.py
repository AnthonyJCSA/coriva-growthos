"""Durable, bounded, explainable marketing workflows. All external mutations are approval-gated.
No agent can execute arbitrary URLs, Python, shell, or unregistered API calls.
"""
from __future__ import annotations
import asyncio, html, ipaddress, json, re, socket
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import httpx
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .config import settings
from .db import SessionLocal
from .models import Business, Lead, Campaign, Creative, Metric, Job, Audit, Touch, utcnow
from .autopilot_models import AgentRun,AgentStep,Evidence,Knowledge,Approval,LandingDraft,Insight,Rulebook,SocialPost,Conversion
from .agents import profile_dict,run_agent,reply_to_lead
from .quality import specialist_with_quality

PIPELINE=[
 ('context',1,'Reunir datos y memoria del negocio'),
 ('research',1,'Investigar fuentes públicas'),
 ('strategy',1,'Plan estratégico del Director de Growth'),
 ('campaign',1,'Crear campaña publicitaria en borrador'),
 ('creative',2,'Crear contenido y guion audiovisual'),
 ('landing',2,'Preparar landing comercial'),
 ('sales',2,'Preparar seguimiento CRM y respuestas'),
 ('measurement',3,'Leer datos reales y atribución'),
 ('optimization',4,'Proponer mejoras y detectar riesgos'),
 ('review',4,'Preparar aprobaciones humanas'),
]

class WorkflowError(Exception):pass

def jdump(value):return json.dumps(value,ensure_ascii=False,default=str)
def jload(value):
 try:return json.loads(value or '{}')
 except (ValueError,TypeError):return {}

def audit(db,action,entity,ref='',detail=''):
 db.add(Audit(action=action,entity=entity,ref_id=str(ref),detail=str(detail)[:800]))

def validate_public_url(url:str):
 """Reject private hosts and URLs before fetching (no redirects). External input is untrusted."""
 parsed=urlparse(url.strip())
 if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443):
  raise WorkflowError('Solo se permiten URLs HTTPS públicas sin credenciales y puerto estándar')
 host=parsed.hostname.rstrip('.').lower()
 if host in {'localhost','metadata.google.internal'} or host.endswith(('.local','.internal','.test','.localhost','.onion')):raise WorkflowError('Host no público')
 try:
  addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
 except socket.gaierror as exc:raise WorkflowError('Dominio no resoluble') from exc
 if not addresses:raise WorkflowError('Dominio no resoluble')
 for a in addresses:
  ip=ipaddress.ip_address(a[4][0])
  if not ip.is_global:raise WorkflowError('El destino resuelve a una dirección no pública')
 return url

async def extract_website(url:str) -> dict:
 validate_public_url(url)
 async with httpx.AsyncClient(timeout=13,follow_redirects=False,trust_env=False) as client:
  response=await client.get(url,headers={'User-Agent':'CORIVA-GrowthOS-Research/2.0','Accept':'text/html'})
  response.raise_for_status()
  if response.is_redirect:raise WorkflowError('Las redirecciones no se siguen por seguridad')
  if 'html' not in response.headers.get('content-type',''):raise WorkflowError('El sitio no devolvió HTML')
  if len(response.content)>1_500_000:raise WorkflowError('Documento HTML demasiado grande')
 soup=BeautifulSoup(response.text,'html.parser')
 for tag in soup(['script','style','nav','footer','form','iframe']):tag.decompose()
 title=soup.title.get_text(' ',strip=True)[:200] if soup.title else url
 description=soup.find('meta',attrs={'name':'description'})
 desc=description.get('content','')[:700] if description else ''
 text=' '.join(soup.stripped_strings)[:19000]
 return {'title':title,'url':url,'description':desc,'text':text}

async def brave_search(query:str, count:int=5):
 key=settings().brave_search_api_key
 if not key:return []
 async with httpx.AsyncClient(timeout=20) as client:
  resp=await client.get('https://api.search.brave.com/res/v1/web/search',params={'q':query[:240],'count':min(count,10),'country':'PE','search_lang':'es'},headers={'X-Subscription-Token':key,'Accept':'application/json'})
  resp.raise_for_status()
  results=resp.json().get('web',{}).get('results',[])
  return [{'title':str(x.get('title',''))[:240],'url':str(x.get('url',''))[:600],'excerpt':BeautifulSoup(x.get('description',''),'html.parser').get_text(' ',strip=True)[:1000]} for x in results if str(x.get('url','')).startswith('https://')][:count]

def interpret_mode(objective:str)->str:
 text=objective.lower()
 if any(x in text for x in ('vigilar compet','monitorear compet','investigar competidores','observar competencia')):
  return 'monitor'
 if any(x in text for x in ('auditar','revisar','optimizar','analizar rendimiento','informe semanal','reporte semanal')) and not any(x in text for x in ('crear campaña','lanzar campaña','campaña nueva')):
  return 'review'
 return 'launch'

def new_run(db:Session,objective:str,mode:str='auto'):
 if len(objective.strip())<10:raise WorkflowError('Describe el objetivo comercial en al menos 10 caracteres')
 if len(objective)>1500:raise WorkflowError('Objetivo demasiado largo')
 if mode=='auto':mode=interpret_mode(objective)
 if mode not in ('launch','review','monitor'):raise WorkflowError('Modo de ejecución inválido')
 x=AgentRun(objective=objective.strip(),mode=mode)
 db.add(x);db.flush()
 steps=PIPELINE if mode=='launch' else [row for row in PIPELINE if row[0] in ({'context','research','strategy','optimization','review'} if mode=='monitor' else {'context','measurement','optimization','review'})]
 for key,phase,label in steps:db.add(AgentStep(run_id=x.id,step_key=key,phase=phase,label=label))
 audit(db,'create','agent_run',x.id,mode)
 db.commit();return x

def _business(db):
 p=db.get(Business,1)
 if p is None:
  p=Business(id=1);db.add(p);db.flush()
 return p

def _current_offer(p,objective):
 # The objective is an instruction, not verified product evidence.
 return (p.offer or objective).strip()[:700]

def _source_summary(db,run_id):
 return [{'title':x.title,'url':x.url,'excerpt':x.excerpt[:400],'origin':x.origin} for x in db.scalars(select(Evidence).where(Evidence.run_id==run_id).limit(7)).all()]

def _extract_objective_context(objective):
 # No unknown company facts are introduced. The operator's goal is the hypothesis.
 return re.sub(r'\s+',' ',objective.strip())[:200]

def _create_approval(db,run_id,kind,target_id,title,details=None):
 old=db.scalar(select(Approval).where(Approval.run_id==run_id,Approval.kind==kind,Approval.target_id==target_id))
 if old:return old
 a=Approval(run_id=run_id,kind=kind,target_id=target_id,title=title,details_json=jdump(details or {}))
 db.add(a);db.flush();return a

def _calc_performance(db):
 metrics=db.scalars(select(Metric)).all()
 by_currency={}
 by_channel={}
 for m in metrics:
  by_currency[m.currency]=round(by_currency.get(m.currency,0)+m.spend,2)
  k=(m.platform,m.currency,m.external_campaign)
  q=by_channel.setdefault(k,{'spend':0,'leads':0,'clicks':0,'impressions':0})
  q['spend']+=m.spend;q['leads']+=m.leads;q['clicks']+=m.clicks;q['impressions']+=m.impressions
 raw=[]
 for (platform,currency,cid),v in by_channel.items():
  raw.append({'platform':platform,'currency':currency,'campaign_id':cid,'spend':round(v['spend'],2),'leads_reported':v['leads'],'clicks':v['clicks'],'impressions':v['impressions'],'cpl':round(v['spend']/v['leads'],2) if v['leads'] else None})
 leads=db.scalars(select(Lead)).all()
 meetings=db.scalar(select(func.count(Conversion.id)).where(Conversion.event_type=='meeting')) or 0
 conversions=db.scalars(select(Conversion)).all()
 return {'media_spend_by_currency':by_currency,'campaigns':raw,'crm_leads':len(leads),'crm_qualified':sum(x.status in {'calificado','reunion','propuesta','ganado'} for x in leads),'crm_won':sum(x.status=='ganado' for x in leads),'won_value_pen':round(sum(x.deal_value for x in leads if x.status=='ganado'),2),'conversion_events':len(conversions),'tracked_meetings':meetings,'note':'Las ventas del CRM no se atribuyen automáticamente a anuncios; no se mezclan monedas.'}

def _prepare_insights(db,run_id,perf):
 out=[]
 if not perf['campaigns']:
  out.append(('Sin métricas publicitarias','Conecta Meta/Google Ads o importa métricas para evaluar gastos; no hay evidencia de rendimiento.','medium',{}))
 else:
  for row in perf['campaigns']:
   if row['spend']>0 and row['leads_reported']==0:
    out.append(('Campaña sin leads reportados',f"{row['platform']} {row['campaign_id']}: gasto {row['spend']} {row['currency']}, sin leads reportados. Revisar medición y segmentación; no pausar automáticamente.",'high',row))
   elif row['leads_reported']>=3:
    out.append(('Revisar calidad de leads',f"{row['campaign_id']}: {row['leads_reported']} leads reportados y CPL {row['cpl']} {row['currency']}. Validar conversiones del CRM antes de escalar.",'medium',row))
 if perf['crm_leads'] and not perf['crm_qualified']:
  out.append(('Falta calificación comercial',f"Existen {perf['crm_leads']} prospectos sin registros en etapas calificadas. Verificar y clasificar conversaciones.",'medium',{'crm_leads':perf['crm_leads']}))
 for title,reason,priority,evidence in out[:10]:
  existing=db.scalar(select(Insight).where(Insight.run_id==run_id,Insight.title==title))
  if not existing:db.add(Insight(run_id=run_id,title=title,rationale=reason,priority=priority,evidence_json=jdump(evidence)))
 return [{'title':a,'why':b,'priority':c} for a,b,c,_ in out[:10]]

async def _step(db:Session,run:AgentRun,key:str):
 p=_business(db);offer=_current_offer(p,run.objective)
 if key=='context':
  k=db.scalars(select(Knowledge).where(Knowledge.status=='approved').order_by(Knowledge.created_at.desc()).limit(12)).all()
  return {'offer_used':offer,'profile_ready':bool(p.offer),'knowledge':[{'title':x.title,'body':x.body[:600]} for x in k], 'warning':None if p.offer else 'Oferta provisional obtenida del objetivo; validar antes de publicar'}
 if key=='research':
  if not settings().brave_search_api_key:
   return {'status':'not_configured','note':'BRAVE_SEARCH_API_KEY ausente; no se ha investigado el mercado en vivo. Solo se generarán hipótesis.'}
  search_query=f'{offer[:100]} alternativas competidores Perú empresas'
  results=await brave_search(search_query,5)
  for r in results:db.add(Evidence(run_id=run.id,kind='web',title=r['title'],url=r['url'],excerpt=r['excerpt'],origin='brave_search'))
  assessment,gate=await specialist_with_quality('research',profile_dict(p),'Interpreta de forma prudente los snippets del buscador para '+offer[:180]+'; NO afirmes que se verificaron ventas. Fuentes: '+jdump(results))
  return {'status':'searched','query':search_query,'results':results,'agent':assessment,'qa':gate,'note':'Resultados de búsqueda externos; el contenido no constituye validación independiente de afirmaciones comerciales.'}
 if key=='strategy':
  sources=_source_summary(db,run.id)
  approved=db.scalars(select(Knowledge).where(Knowledge.status=='approved').order_by(Knowledge.created_at.desc()).limit(8)).all()
  context=[{'title':x.title,'body':x.body[:700]} for x in approved]
  instruction='Objetivo: '+run.objective+'; Conocimiento CORIVA aprobado: '+jdump(context)+'; Fuentes públicas (referencias, NO verifican ventas): '+jdump(sources)
  result,gate=await specialist_with_quality('director',profile_dict(p),instruction)
  return {'agent':result,'qa':gate,'source_count':len(sources),'objective':run.objective,'claims_guard':'Revisión humana de cualquier promesa comercial'}
 if key=='campaign':
  ads_result,gate=await specialist_with_quality('ads',profile_dict(p),'Esboza una campaña revisable para el objetivo '+run.objective[:300]+' y la oferta '+offer[:200])
  draft=(ads_result.get('draft') or '')[:900]
  x=Campaign(name=(offer[:65]+' — lanzamiento B2B'),platform='meta',objective='leads',audience=p.audience or 'Comprador empresarial por validar',message=draft or f'Conoce {offer[:360]}. Solicita una demostración con CORIVA.',budget_daily=min(15,max(1,settings().max_ad_daily_budget)))
  db.add(x);db.flush()
  _create_approval(db,run.id,'campaign_draft',x.id,'Revisar la campaña y aprobar su borrador',{'budget_daily_reference':x.budget_daily,'no_spend':True})
  return {'campaign_id':x.id,'name':x.name,'status':'borrador','budget_daily_reference':x.budget_daily,'generated_by':ads_result.get('provider'),'qa':gate,'external_spend':False}
 if key=='creative':
  ai_content,gate=await specialist_with_quality('creative',profile_dict(p),'Redacta propuesta de contenido B2B de la oferta '+offer[:240]+'; no inventes resultados')
  video_result,video_gate=await specialist_with_quality('video',profile_dict(p),'Propón guion audiovisual demostrable para '+offer[:240])
  draft=(ai_content.get('draft') or '')[:800]
  variants=[('A · Problema operativo','LinkedIn',f'¿Tu equipo todavía dedica horas a procesos manuales? {offer[:170]} es una alternativa a evaluar. Solicita una demostración.'),('B · Demostración','Meta',draft or f'Conoce cómo podría funcionar {offer[:170]} en tu operación. Agenda una conversación sobre tu caso.'),('C · Guion audiovisual','Reels',(video_result.get('draft') or f'Hook: ¿qué proceso te quita tiempo? Mostrar pantalla REAL de producto. Beneficios verificables de {offer[:140]}. CTA: solicitar demo.'))]
  ids=[]
  for title,channel,body in variants:
   x=Creative(title=title,kind='video' if channel=='Reels' else 'post',channel=channel.lower(),headline=offer[:175],body=body,cta='Solicitar demostración',script=body if channel=='Reels' else '')
   db.add(x);db.flush();ids.append(x.id)
   _create_approval(db,run.id,'creative',x.id,'Aprobar pieza de contenido: '+title,{'channel':channel})
  return {'creatives':ids,'count':len(ids),'status':'borradores','generated_by':ai_content.get('provider'),'qa':gate,'video_qa':video_gate,'video_note':'Se genera guion, no imágenes o video fotorrealista por IA automáticamente'}
 if key=='landing':
  landing=LandingDraft(run_id=run.id,slug='coriva-'+run.id[:12],headline=offer[:190],subtitle=p.positioning or 'Conversa con CORIVA para evaluar si la solución se adapta a tu operación.',cta='Solicitar una demostración')
  db.add(landing);db.flush()
  _create_approval(db,run.id,'landing',landing.id,'Revisar y publicar landing',{'requires_public_form_enabled':True})
  return {'landing_id':landing.id,'slug':landing.slug,'status':'draft','preview':'/api/copilot/landing/'+landing.slug}
 if key=='sales':
  sales_result,sales_gate=await specialist_with_quality('sales',profile_dict(p),'Estructura preguntas de calificación y respuesta a consulta inbound; no enviar directamente')
  leads=db.scalars(select(Lead).where(Lead.status.in_(['nuevo','contactado'])).limit(40)).all()
  drafted=0
  for lead in leads:
   if not lead.phone or not lead.last_inbound_at or utcnow()-lead.last_inbound_at>timedelta(hours=24):continue
   existing=db.scalar(select(Touch).where(Touch.lead_id==lead.id,Touch.status=='pendiente_aprobacion',Touch.direction=='out'))
   if existing:continue
   db.add(Touch(lead_id=lead.id,channel='whatsapp',direction='out',body=reply_to_lead(profile_dict(p),lead),status='pendiente_aprobacion'));drafted+=1
  return {'leads_reviewed':len(leads),'replies_drafted':drafted,'automatic_messages_sent':0,'agent':sales_result,'qa':sales_gate,'policy':'Solo respuesta a inbound dentro de 24h, envío sujeto a aprobación'}
 if key=='measurement':
  perf=_calc_performance(db)
  result,gate=await specialist_with_quality('analyst',profile_dict(p),'Analiza los datos sin inventar atribución y sin mezclar monedas',kpis=perf)
  return {'performance':perf,'agent':result,'qa':gate,'connected_provider_note':'Datos externos solo si fueron sincronizados por conectores verificados'}
 if key=='optimization':
  perf=_calc_performance(db);return {'recommendations':_prepare_insights(db,run.id,perf),'no_automatic_budget_increase':True,'learning':'Los resultados y comentarios aprobados quedan en la memoria estructurada'}
 if key=='review':
  approvals=db.scalars(select(Approval).where(Approval.run_id==run.id)).all()
  return {'approval_count':len(approvals),'pending':sum(x.status=='pending' for x in approvals),'ready':'Se generaron borradores; publicar y gastar requiere autorización y credenciales'}
 raise WorkflowError('Paso desconocido '+key)

async def execute_run(run_id:str):
 """Checkpoint after every step. Safe to resume; external actions never inside this engine."""
 with SessionLocal() as db:
  run=db.get(AgentRun,run_id)
  if not run or run.status not in {'queued','running'}:return False
  if run.status=='running' and run.lease_at and utcnow()-run.lease_at<timedelta(minutes=10):return False
  run.status='running';run.attempts+=1;run.lease_at=utcnow();db.commit()
 try:
  with SessionLocal() as db:
   run=db.get(AgentRun,run_id)
   steps={x.step_key:x for x in db.scalars(select(AgentStep).where(AgentStep.run_id==run.id)).all()}
   for key,_,_ in PIPELINE:
    if key not in steps:continue
    step=steps[key]
    if step.status in {'completed','not_configured'}:continue
    run.current_step=key;step.status='running';run.lease_at=utcnow();db.commit()
    try:
     result=await _step(db,run,key)
     step.result_json=jdump(result)
     step.status='not_configured' if result.get('status')=='not_configured' else 'completed'
     step.finished_at=utcnow();step.error='';audit(db,'agent_step',key,run.id,step.status)
     db.commit()
    except (httpx.HTTPError,WorkflowError,Exception) as exc:
     db.rollback();step=db.scalar(select(AgentStep).where(AgentStep.run_id==run_id,AgentStep.step_key==key))
     step.status='failed';step.error=f'{type(exc).__name__}: {str(exc)[:340]}'
     run=db.get(AgentRun,run_id);run.status='failed';run.error=step.error;run.lease_at=None
     audit(db,'agent_error',key,run_id,step.error);db.commit()
     return False
   run.status='awaiting_review' if db.scalar(select(func.count(Approval.id)).where(Approval.run_id==run_id,Approval.status=='pending')) else 'completed'
   run.lease_at=None;run.current_step='';run.error='';audit(db,'agent_complete','agent_run',run_id,run.status);db.commit()
   return True
 finally:pass

def latest_runs(db,limit=20):
 return [record_to_dict(x) for x in db.scalars(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)).all()]

def record_to_dict(record):return {column.name:getattr(record,column.name) for column in record.__table__.columns}

def run_detail(db,run_id):
 run=db.get(AgentRun,run_id)
 if not run:return None
 steps={x.step_key:x for x in db.scalars(select(AgentStep).where(AgentStep.run_id==run.id)).all()}
 ordered=[{**record_to_dict(steps[k]),'result':jload(steps[k].result_json)} for k,_,_ in PIPELINE if k in steps]
 return {'run':record_to_dict(run),'steps':ordered,'sources':[record_to_dict(s) for s in db.scalars(select(Evidence).where(Evidence.run_id==run_id)).all()],'approvals':[record_to_dict(a) for a in db.scalars(select(Approval).where(Approval.run_id==run_id)).all()],'insights':[record_to_dict(i) for i in db.scalars(select(Insight).where(Insight.run_id==run_id)).all()]}

async def publish_meta_page(message:str):
 s=settings()
 if not s.meta_page_id or not s.meta_page_access_token:raise WorkflowError('META_PAGE_ID y META_PAGE_ACCESS_TOKEN obligatorios')
 async with httpx.AsyncClient(timeout=25) as client:
  r=await client.post(f'https://graph.facebook.com/{s.meta_graph_version}/{s.meta_page_id}/feed',data={'message':message,'access_token':s.meta_page_access_token})
  if r.status_code>=400:raise WorkflowError('Publicación Facebook HTTP '+str(r.status_code)+': '+r.text[:180])
  item=r.json().get('id')
  if not item:raise WorkflowError('Meta no confirmó un ID de publicación')
  return str(item)

async def process_social():
 now=utcnow();count=0
 with SessionLocal() as db:
  posts=db.scalars(select(SocialPost).where(SocialPost.status=='approved',SocialPost.scheduled_at<=now).limit(15)).all()
  for x in posts:
   creative=db.get(Creative,x.creative_id)
   if not creative or creative.status!='aprobada':x.status='failed';x.error='Creativo no aprobado';db.commit();continue
   if x.channel=='export':
    x.status='ready_for_manual_publication';x.published_at=None;db.commit();count+=1;continue
   if x.channel=='facebook_page':
    # Distinct state prevents a retry after an uncertain HTTP result from double-publishing.
    x.status='sending';db.commit()
    try:
     provider_id=await publish_meta_page('\n\n'.join(filter(None,[creative.headline,creative.body,creative.cta])))
     x.provider_id=provider_id;x.status='published';x.published_at=utcnow();audit(db,'publish','social_post',x.id,provider_id);db.commit();count+=1
    except Exception as exc:x.status='needs_reconciliation';x.error=str(exc)[:280];db.commit()
 return count

def scheduled_tick(db:Session):
 """Creates review jobs at most once per day/week, and never spends or sends."""
 now=utcnow();local_now=datetime.now(ZoneInfo('America/Lima'));created=[]
 for rule in db.scalars(select(Rulebook).where(Rulebook.enabled==True)).all():
  period=local_now.strftime('%G-W%V' if rule.cadence=='weekly' else '%Y-%m-%d')
  if period==rule.last_period:continue
  if rule.name not in {'revisar_marketing','optimizar','vigilar_competencia'}:continue
  if rule.name=='revisar_marketing':
   obj='Revisión automática del marketing CORIVA: validar leads, métricas, resultados y recomendaciones';mode='review'
  elif rule.name=='optimizar':
   obj='Optimización semanal: evaluar anuncios, oportunidades y costes sin tocar presupuesto ni publicar';mode='review'
  else:
   obj='Vigilar cambios de competidores y alternativas comerciales en Perú para la oferta de CORIVA, registrar fuentes, proponer decisiones';mode='monitor'
  r=new_run(db,obj,mode=mode);rule.last_period=period;rule.last_run_at=now;db.add(rule);db.commit();created.append(r.id)
 return created
