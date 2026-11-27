import json
from typing import Any
import httpx
from .config import settings

REGISTRY = {
 'director': {'label':'Director de Growth','description':'Prioriza oferta, metas y ciclo comercial','phase':1},
 'research': {'label':'Investigador de mercado','description':'Formula hipótesis sobre ICP, competidores y señales de demanda','phase':1},
 'ads': {'label':'Especialista en publicidad','description':'Diseña campañas y propone optimizaciones con controles','phase':1},
 'creative': {'label':'Director creativo','description':'Copy publicitario, contenido y guiones','phase':2},
 'video': {'label':'Productor audiovisual','description':'Storyboards y brief de montaje con clips reales','phase':2},
 'sales': {'label':'Ejecutivo comercial IA','description':'Califica leads y prepara respuestas sin inventar condiciones','phase':3},
 'analyst': {'label':'Analista de rentabilidad','description':'Interpreta datos reales y genera recomendaciones','phase':4},
}

def profile_dict(profile) -> dict:
 return {key:getattr(profile,key) for key in ('name','offer','audience','proof','positioning','website','contact_whatsapp','offer_price','target_margin')}

def system_prompt(role:str,profile:dict) -> str:
 return f'''Eres el agente {REGISTRY[role]['label']} del sistema privado de marketing de CORIVA PERÚ S.A.C.
Objetivo: captación responsable de oportunidades B2B y seguimiento comercial.
Perfil verificado por el operador: {json.dumps(profile,ensure_ascii=False)}.
Reglas: NO inventes clientes, cifras, testimonios, precios, testimonios, competidores investigados, estudios de mercado, garantías ni métricas. Si falta información, señala HIPÓTESIS POR VALIDAR. No incluyas datos sensibles ni secretos. Los anuncios, gastos, envíos y reuniones requieren revisión humana. No prometas ventas. Para WhatsApp evita mensajes promocionales no consentidos. Responde en español profesional, concreto y con un JSON válido con las claves "title", "summary", "actions" (lista de textos), "risks" (lista de textos) y "draft" (texto listo para revisar).'''

def local_strategy(role:str,p:dict, instruction:str='',kpis:dict|None=None)->dict[str,Any]:
 offer = p.get('offer') or 'solución tecnológica CORIVA aún por concretar'
 buyer = p.get('audience') or 'responsables de operaciones o tecnología de empresas peruanas (hipótesis)'
 proof = p.get('proof') or 'aún no se registró evidencia comercial aprobada'
 core={
 'director':(
  'Plan comercial por etapas',
  f'Una sola oferta: {offer}. Comprador objetivo: {buyer}.',
  ['Validar dolor, precio y ticket con cinco conversaciones comerciales','Publicar landing con un CTA de diagnóstico','Instrumentar CRM para registrar fuente y avance','Revisar oportunidades calificadas cada semana'],
  ['La audiencia es una hipótesis hasta contrastarla con compradores reales','No escalar pauta sin medir reuniones calificadas'],
  f'Propuesta de valor inicial: {offer}. Evidencia disponible: {proof}. CTA: solicitar diagnóstico empresarial.'),
 'research':(
  'Hipótesis de mercado por validar',
  f'Investigación propuesta para {buyer}; no se ha realizado búsqueda web ni comprobado demanda automáticamente.',
  ['Entrevistar cinco compradores potenciales','Consultar competencia en buscadores y documentar URLs/fechas','Comparar problemas, presupuestos, objeciones y procesos de compra','Registrar qué alternativas usan hoy y por qué las cambiarían'],
  ['No interpretar hipótesis como hechos verificados','Validar normativa y permisos antes de usar datos de contactos'],
  f'Ficha ICP preliminar: sector y rol por contrastar; dolor a investigar relacionado con {offer}. Pregunta: ¿qué problema necesita resolver este trimestre?'),
 'ads':(
  'Plan de campañas en borrador',
  f'Una única campaña inicial para captar consultas de {buyer}; priorizar intención y claridad de oferta.',
  ['Preparar dos variantes de mensajes y una landing con formulario','Establecer tope de S/ 15 diarios para piloto (editable)','Conservar borradores hasta aprobación humana','Medir costo por lead válido, reunión y propuesta'],
  ['Con presupuesto bajo, dividir en cuatro campañas puede impedir aprender','Meta no garantiza solicitudes empresariales calificadas'],
  f'Copy inicial para revisión: ¿Buscas resolver un proceso crítico con tecnología? Conoce la propuesta de CORIVA: {offer}. Agenda un diagnóstico sin compromiso.'),
 'creative':(
  'Concepto creativo para captación B2B',
  f'Contenido centrado en un problema real que resuelve {offer}.',
  ['Preparar variante A: dolor operacional','Preparar variante B: resultado verificable, sin cifras inventadas','Mostrar demo o pantallas reales','Revisar copy, marca y permiso de uso del material'],
  ['No usar testimonios o casos inexistentes','Los copies necesitan aprobación editorial'],
  f'No todos los problemas se resuelven con más herramientas. En CORIVA trabajamos en {offer}. Si te interesa evaluar cómo aplicarlo a tu operación, conversemos.'),
 'video':(
  'Brief audiovisual con material real',
  f'Video vertical de 30 a 45 s para explicar {offer}; requiere clips reales del producto/equipo.',
  ['0–5 s: mostrar un dolor concreto','5–15 s: toma real del problema o una demo','15–30 s: evidencia o explicación del flujo','30–45 s: invitación a diagnóstico'],
  ['No se puede generar metraje humano realista solo con texto usando FFmpeg','Licencias y consentimiento de imágenes y música deben revisarse'],
  f'Guion: ¿Tu equipo todavía pierde tiempo con procesos manuales? [Mostrar pantalla real]. CORIVA ofrece {offer}. Conversemos sobre tu caso.'),
 'sales':(
  'Asistencia comercial supervisada',
  'Atender y calificar sin confirmar descuentos, calendarios o resultados inexistentes.',
  ['Identificar empresa y cargo','Entender necesidad y urgencia','Registrar presupuesto si el prospecto desea compartirlo','Proponer reunión con un responsable humano'],
  ['No divulgar precios distintos al perfil aprobado','No enviar mensajes fuera de políticas de WhatsApp'],
  f'Gracias por contactar a CORIVA. Para orientarte sobre {offer}, ¿podrías contarme el tipo de empresa y el proceso que deseas mejorar? Un especialista revisará tu caso.'),
 'analyst':(
  'Revisión de desempeño comercial',
  'El análisis solo usa las métricas efectivamente registradas en el sistema.',
  ['Inspeccionar leads válidos y reuniones por fuente','Calcular inversión, CPL y costo por reunión si existen datos','Comparar margen atribuible de ventas ganadas contra gasto real','Pausar propuestas de escalado ante falta de medición'],
  ['Los resultados en blanco no indican cero rendimiento externo','La atribución depende de UTM y registro comercial'],
  f'Datos disponibles: {json.dumps(kpis or {},ensure_ascii=False)}. Recomendación: validar origen y estado de los prospectos antes de incrementar la pauta.'),
 }
 title,summary,actions,risks,draft=core[role]
 return {'agent':role,'provider':'rules','title':title,'summary':summary,'actions':actions,'risks':risks,'draft':draft,'instruction':instruction,'unverified':True}

async def run_agent(role:str,profile:dict,instruction:str='',kpis:dict|None=None)->dict:
 if role not in REGISTRY: raise ValueError('Agente desconocido')
 from .model_hub import runtime_model, chat
 provider,model=runtime_model()
 if provider == 'rules': return local_strategy(role,profile,instruction,kpis)
 user = f'Instrucción solicitada: {instruction or "Realiza el trabajo propio de tu rol"}. Métricas verificadas: {json.dumps(kpis or {},ensure_ascii=False)}.'
 messages=[{'role':'system','content':system_prompt(role,profile)},{'role':'user','content':user}]
 raw=await chat(messages,provider,model,json_mode=True,timeout=120)
 value=json.loads(raw)
 if not isinstance(value,dict) or not isinstance(value.get('actions'),list) or not isinstance(value.get('risks'),list) or not isinstance(value.get('draft'),str): raise ValueError('Respuesta IA inválida. No se guardaron cambios.')
 return {'agent':role,'provider':provider,'model':model,'title':str(value.get('title','')),'summary':str(value.get('summary','')),'actions':[str(x) for x in value['actions']][:12],'risks':[str(x) for x in value['risks']][:12],'draft':value['draft'][:10000],'unverified':True}

def score_lead(name='',company='',email='',need='',budget=0)->int:
 need=need or ''
 budget=budget or 0
 return min(100,(5 if name else 0)+(20 if company else 0)+(10 if email else 0)+(25 if len(need.strip())>=12 else (10 if need else 0))+(30 if budget>=5000 else (15 if budget>0 else 0))+10)

def reply_to_lead(p:dict,lead) -> str:
 # Reglas seguras para recepción de mensajes. No se inventa disponibilidad de agenda.
 name = (lead.name.split(' ')[0] if lead.name else '')
 greeting = f'Hola, {name}. ' if name else 'Hola. '
 offer = p.get('offer','').strip()
 if not offer:
  return greeting+'Gracias por escribir a CORIVA. ¿Podrías decirnos qué proceso de tu empresa necesitas mejorar? Nuestro equipo revisará tu solicitud.'
 return greeting+f'Gracias por contactar a CORIVA. Podemos conversar sobre {offer}. ¿Qué proceso deseas mejorar, en qué empresa trabajas y para cuándo necesitarías una solución? Un especialista continuará la atención.'
