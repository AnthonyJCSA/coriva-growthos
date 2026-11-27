"""Auditable deterministic core; no unverified claims or executable code from LLMs."""
import re, math, json, hashlib, hmac, unicodedata
from itertools import product
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from typing import Any
from urllib.parse import urlparse

DEFAULT_PROBLEMS=[
 'Demoras en preparar cotizaciones','Duplicidad de registros','Seguimiento manual de operaciones',
 'Documentos dispersos en correos','Falta de trazabilidad de tareas','Dificultad para medir costos',
 'Información operativa en múltiples Excel','Errores de transcripción','Reprocesos de información',
 'Falta de visibilidad del estado de las solicitudes']
DEFAULT_ANGLES=['Pregunta','Historia del problema','Demostración de producto','Antes y después sin cifras inventadas',
 'Checklist útil','Error habitual','Comparación de métodos','Mini tutorial','Caso hipotético rotulado','Invitación a diagnóstico']
DEFAULT_FORMATS=['LinkedIn texto','Carrusel','Reel','Short','Video demostración','Infografía','Email educativo',
 'Checklist','Artículo','Pregunta interactiva']
AGENT_ROLES={
 'marketing_director':'Estrategia y prioridades','market_researcher':'Mercado y fuentes',
 'audience_analyst':'Segmentación','content_strategist':'Matriz editorial',
 'content_chef':'Ideas continuas','copywriter':'Textos de conversión',
 'content_auditor':'Calidad y riesgos','disruptive_ideas':'Ángulos originales',
 'micromagnet_creator':'Recursos interactivos','sales_scriptwriter':'Guiones audiovisuales',
 'funnel_architect':'Embudos','email_specialist':'Secuencias autorizadas',
 'lead_qualifier':'Clasificación de interesados','sales_assistant':'Seguimiento autorizado',
 'revenue_analyst':'Ingresos observados','growth_optimizer':'Experimentos',
 'autopilot_orchestrator':'Coordinación y control'}

def normalize(s):
 return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or '')).strip().casefold())

def slugify(s):
 t=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
 return re.sub(r'(^-|-$)','',re.sub(r'[^a-z0-9]+','-',t))[:70] or 'recurso'

def content_score(problem,angle,form,channel='linkedin'):
 # ranking heuristic is planning estimate, never an observed CTR/CPL.
 key=normalize('|'.join([problem,angle,form,channel]))
 fingerprint=int(hashlib.sha256(key.encode()).hexdigest()[:6],16)%17
 commercial=12 if any(w in normalize(problem) for w in ['cost','demor','error','manual','duplic','trazab']) else 5
 relevance=22 if problem and len(problem)>12 else 9
 format_fit=12 if (channel.lower()=='linkedin' and form in ('LinkedIn texto','Carrusel','Artículo','Checklist')) or (channel.lower() in ('instagram','tiktok') and form in ('Reel','Short','Carrusel','Video demostración')) else 6
 score=min(95,35+commercial+relevance+format_fit+fingerprint//3)
 return score,{'heuristic':True,'basis':'relevancia textual, intención operacional y ajuste al canal, no predicción estadística','fit':format_fit,'commercial':commercial}

def make_matrix(problems=None,angles=None,formats=None,channel='linkedin',limit=1000):
 lists=[(problems or DEFAULT_PROBLEMS),(angles or DEFAULT_ANGLES),(formats or DEFAULT_FORMATS)]
 for seq in lists:
  if not 1<=len(seq)<=10 or any(not isinstance(s,str) or not 3<=len(s)<=240 for s in seq):raise ValueError('Cada dimensión requiere entre 1 y 10 textos de 3 a 240 caracteres')
 raw=[];seen=set()
 for p,a,f in product(*lists):
  fingerprint=normalize('|'.join([p,a,f]))
  if fingerprint in seen:continue
  seen.add(fingerprint)
  score,why=content_score(p,a,f,channel)
  raw.append({'problem':p,'angle':a,'format':f,'channel':channel,'score':score,'explanation':why})
 return sorted(raw,key=lambda x:(-x['score'],x['problem'],x['angle'],x['format']))[:limit]

AUDIT_FIELDS=['gancho','claridad','originalidad','credibilidad','persuasion','naturalidad','marca','cta','conversion','exactitud']
UNVERIFIED_RE=re.compile(r'\b(garantiz(?:amos|a)|100\s*%|n[uú]mero\s+1|l[ií]der\s+absoluto|ventas\s+aseguradas)\b',re.I)

def audit_copy(text,brand='CORIVA',cta='Solicita una demostración',threshold=75):
 text=str(text).strip();words=text.split();n=len(words)
 if not text:raise ValueError('El texto no puede estar vacío')
 sentences=[x.strip() for x in re.split(r'[.!?]+',text) if x.strip()]
 hallucination=bool(UNVERIFIED_RE.search(text))
 facets={
 'gancho': 85 if ('?' in text[:130] or ':' in text[:90]) else 55,
 'claridad': 85 if 15<=n<=160 else (60 if n<=250 else 35),
 'originalidad': 65 if len(set(normalize(text).split()))/max(n,1)>.65 else 45,
 'credibilidad': 20 if hallucination else 85,
 'persuasion': 80 if any(w in normalize(text) for w in ['ayud','resuelv','evit','simplific','mejor','ahorr']) else 55,
 'naturalidad': 85 if not re.search(r'!!!|\?\?\?|🚀{2,}',text) else 45,
 'marca': 90 if normalize(brand) in normalize(text) else 55,
 'cta': 90 if re.search(r'conversemos|solicita|agenda|escr[ií]b|cont[aá]ct|descarga',text,re.I) else 45,
 'conversion': 82 if ('?' in text or 'solicita' in normalize(text)) and n<220 else 55,
 'exactitud': 15 if hallucination else 85,
 }
 score=round(sum(facets.values())/len(facets))
 improvements=[]
 if facets['gancho']<75:improvements.append('Iniciar con una pregunta relevante para el comprador')
 if facets['marca']<75:improvements.append('Identificar la marca')
 if facets['cta']<75:improvements.append('Añadir un CTA concreto')
 if hallucination:improvements.append('Eliminar garantías o posiciones de liderazgo sin evidencia aprobada')
 if n>220:improvements.append('Reducir longitud y eliminar repeticiones')
 rewrite=text
 if hallucination:rewrite=UNVERIFIED_RE.sub('[AFIRMACIÓN NO VERIFICADA: ELIMINAR]',rewrite)
 if facets['gancho']<75:rewrite='¿Qué proceso consume más tiempo en tu operación?\n\n'+rewrite
 if facets['marca']<75:rewrite+='\n\n'+brand
 if facets['cta']<75:rewrite+='\n\n'+cta
 return {'score':score,'rubric':facets,'approved':score>=threshold and not hallucination,
 'weaknesses':improvements,'strengths':[x for x,v in facets.items() if v>=80],
 'revised':rewrite,'method':'heuristic_v3','warning':'Revisión editorial asistida por reglas; requiere aprobación humana para publicar'}

def money_amount(value):
 try: return Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
 except (InvalidOperation,ValueError):raise ValueError('Importe inválido')

def manual_cost(operations:int,minutes:float,hourly_cost:float):
 if not 0<=operations<=1000000 or not 0<=minutes<=1440 or not 0<=hourly_cost<=100000:raise ValueError('Parámetros fuera de rango')
 hours=(Decimal(str(operations))*Decimal(str(minutes)))/60
 amount=(hours*Decimal(str(hourly_cost))).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
 return {'operations':operations,'minutes_each':minutes,'labor_cost_per_hour_pen':hourly_cost,'total_hours':float(hours.quantize(Decimal('0.01'))),
 'manual_labor_cost_pen':float(amount),'disclaimer':'Estimación de costo laboral manual, no ahorro garantizado por usar CORIVA'}

ALLOWED_NODES={'trigger','lead_tag','lead_score','queue_email','notify_operator','approval_gate','stop'}
ALLOWED_EDGES={'yes','no','next'}
def validate_funnel(definition:dict):
 nodes=definition.get('nodes');edges=definition.get('edges')
 if not isinstance(nodes,list) or not isinstance(edges,list) or not 1<=len(nodes)<=40 or len(edges)>80:raise ValueError('Entre 1-40 nodos y hasta 80 conexiones')
 ids=[x.get('id') for x in nodes if isinstance(x,dict)]
 if len(set(ids))!=len(nodes) or any(not isinstance(x,str) or not 1<=len(x)<=50 for x in ids):raise ValueError('ID de nodo repetido o inválido')
 if any(n.get('type') not in ALLOWED_NODES for n in nodes):raise ValueError('Tipo de nodo no autorizado')
 if sum(n.get('type')=='trigger' for n in nodes)!=1:raise ValueError('Se requiere un único trigger')
 adj={x:[] for x in ids};indeg={x:0 for x in ids}
 for e in edges:
  if not isinstance(e,dict) or e.get('from') not in adj or e.get('to') not in adj or e.get('on','next') not in ALLOWED_EDGES:raise ValueError('Conexión inválida')
  adj[e['from']].append(e['to']);indeg[e['to']]+=1
 todo=[x for x in ids if indeg[x]==0];visited=[]
 while todo:
  n=todo.pop(0);visited.append(n)
  for to in adj[n]:
   indeg[to]-=1
   if indeg[to]==0:todo.append(to)
 if len(visited)!=len(ids):raise ValueError('El workflow contiene un ciclo; ejecución bloqueada')
 return {'ok':True,'order':visited,'nodes':len(ids),'edges':len(edges)}

def verify_hmac(secret:str,body:bytes,header:str):
 if not secret or not header.startswith('sha256='):return False
 expected=hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
 return hmac.compare_digest(header.removeprefix('sha256='),expected)

EMAIL_TEMPLATE_DAYS=[0,1,3,5,7]
def email_sequence(product_name):
 subjects=['Tu recurso solicitado','El costo de los procesos manuales','Cómo evaluar opciones tecnológicas','¿Te gustaría ver una demostración?','Conversemos sobre tu operación']
 body=[
 'Gracias por tu interés. Aquí tienes el recurso que solicitaste y un enlace para volver a consultarlo.',
 'Los procesos manuales pueden generar reprocesos. Este mensaje explica qué indicadores revisar, sin prometer ahorros.',
 f'Si estás evaluando {product_name}, podemos mostrar qué hace la solución y qué funciones están verificadas.',
 f'Podemos coordinar una demostración de {product_name} con el equipo de CORIVA.',
 '¿Te interesa conversar sobre tus necesidades? Puedes responder este correo o solicitar una reunión.']
 return [{'day':d,'subject':s,'body':b} for d,s,b in zip(EMAIL_TEMPLATE_DAYS,subjects,body)]
