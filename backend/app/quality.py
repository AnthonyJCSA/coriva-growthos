"""Bounded iterative quality gate for LLM-generated drafts; prevent risky claims before review.
Heuristics are conservative, not a replacement for legal/editorial review.
"""
import re
from .agents import run_agent,local_strategy

BLACKLIST=[
 (r'\bgaranti[zs]a(?:mos|do|da|dos)?\s+(?:ventas|clientes|ingresos|rentabilidad)\b','Promesa de resultados no sustentados'),
 (r'\b\d{1,3}\s*%\s+(?:de\s+)?(?:rentabilidad|resultados|éxito|mas ventas|más ventas)\b','Porcentaje comercial no respaldado'),
 (r'\b(?:m[aá]s de|tenemos)\s+\d{2,}\s+clientes\b','Volumen de clientes no respaldado'),
 (r'\b(?:caso de éxito|testimonio de cliente|premiados|certificados)\b','Prueba social que requiere fuente aprobada'),
]

def evaluate(result,profile):
 errors=[]
 if not isinstance(result,dict):return ['Respuesta del agente no estructurada']
 for required in ('title','summary','actions','risks','draft'):
  if required not in result:errors.append('Campo faltante '+required)
 if not isinstance(result.get('actions'),list) or not isinstance(result.get('risks'),list):errors.append('Las acciones y riesgos deben ser listas')
 text=str(result.get('draft',''))
 if len(text)>10000:errors.append('Borrador excesivamente extenso')
 for regex,message in BLACKLIST:
  if re.search(regex,text,flags=re.I) and not str(profile.get('proof','')).strip():errors.append(message)
 return errors

async def specialist_with_quality(role,profile,instruction,kpis=None,max_attempts=3):
 """Retries bad text with explicit feedback, then degrades to transparent rules."""
 reviews=[]
 for attempt in range(1,max_attempts+1):
  response=await run_agent(role,profile,instruction,kpis)
  findings=evaluate(response,profile)
  reviews.append({'attempt':attempt,'provider':response.get('provider'),'passed':not findings,'issues':findings})
  if not findings:return response,reviews
  instruction+='\nCORRECCIÓN OBLIGATORIA DE QA: '+'; '.join(findings)+'; no inventes evidencias ni resultados.'
 fallback=local_strategy(role,profile,instruction,kpis)
 fallback['quality_fallback']=True
 reviews.append({'attempt':max_attempts+1,'provider':'rules','passed':True,'issues':['Fallback de seguridad por QA']})
 return fallback,reviews
