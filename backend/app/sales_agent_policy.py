"""CORIVA Sales Agent v3.4: deterministic dialogue policy.

Sources of truth: CRM facts for client identity; approved knowledge for product
claims; booking adapter for meetings. Model text is never a state transition.
Pure functions make the routing testable without model, bridge or database.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import re, unicodedata

POLICY_VERSION = '3.4.0'


def norm(value: str) -> str:
    normalized = unicodedata.normalize('NFKD', str(value or '')).casefold()
    return ''.join(x for x in normalized if not unicodedata.combining(x))


def asks_for_sales_process(value: str) -> bool:
    """A customer asking what data CORIVA needs is NOT asking for a brochure."""
    t = norm(value)
    patterns = (
        r'\bque\s+(?:datos|informacion|requisitos|documentos?)\s+(?:necesitan?|requieren?|hace falta|debo enviar|te doy|les doy)\b',
        r'\bque\s+(?:necesitan?|requieren?)\s+de\s+mi\b',
        r'\bque\s+(?:informacion|datos)\s+(?:necesita|necesitan|requiere|requieren)\s+de\s+mi\b',
        r'\bpara\s+(?:la|una|mi)\s+demostracion\s+que\b',
        r'\b(?:continuar|coordinar|agendar|confirmar|realizar)\s+(?:con\s+)?(?:la|mi|una)?\s*demostracion\b',
    )
    return any(re.search(p, t) for p in patterns)


def explicitly_requests_demo(text: str) -> bool:
    t = norm(text)
    # Match demo, demonstration, appointment, presentation explicitly, not vague affirmations.
    return bool(re.search(r'\b(?:demo|demostracion|agendar|coordinar\s+una\s+reunion|presentacion\s+del\s+sistema)\b',t))


def explicitly_requests_product_info(text: str) -> bool:
    t = norm(text)
    if asks_for_sales_process(t): return False
    return bool(re.search(r'\b(?:informacion|detalles|brochure|catalogo|caracteristicas|funcionalidades|precios?|tarifas?|cuanto\s+(?:cuesta|sale|vale)|ficha\s+(?:tecnica|comercial)|que\s+hace|que\s+incluye|como\s+funciona)\b',t))


def intent_for_turn(text: str, facts: dict | None = None, previous_reply: str = '') -> str:
    """Select a single route; demo CRM state outranks incidental 'información'."""
    facts = facts or {}
    t = norm(text).strip()
    # Product info is allowed during a demo only when it is an actual question
    # about the product, not '¿qué información necesita de mí?'.
    explicit_info = explicitly_requests_product_info(text)
    wants_demo = explicitly_requests_demo(text)
    if facts.get('demo_requested'):
        return 'product_information_with_demo_cta' if explicit_info and not asks_for_sales_process(t) and not wants_demo else 'demo_funnel'
    if wants_demo:
        return 'demo_funnel'
    # A short acceptance inherits the most recent *actual* assistant offer.
    if re.fullmatch(r'(?:si|claro|por supuesto|dale|de acuerdo|ok|perfecto|adelante)(?:\s+por favor)?',t.strip(' .!?¡¿')):
        prev=norm(previous_reply)
        if 'informacion' in prev or 'detalles' in prev or 'ficha comercial' in prev:
            return 'product_information'
    if re.search(r'\b(?:comprar|contratar|adquirir|compro|contrato|adquiero|como\s+lo\s+compro|como\s+lo\s+adquiero)\b', t):
        return 'purchase_funnel'
    if explicit_info:
        return 'product_information'
    if facts.get('purchase_interest'):
        return 'purchase_funnel'
    return 'general'


def missing_field(prospect: dict) -> str:
    if not prospect.get('demo_requested'): return 'demo_consent'
    if not prospect.get('email_received'): return 'email'
    if not prospect.get('company_received'): return 'company'
    if not prospect.get('contact_name_confirmed'): return 'contact_name'
    if not prospect.get('availability_preference'): return 'availability'
    if prospect.get('meeting_confirmed'): return 'completed'
    return 'pending_confirmation'


def funnel_stage(prospect: dict) -> str:
    if prospect.get('meeting_confirmed'): return 'scheduled'
    if prospect.get('demo_requested'):
        missing = missing_field(prospect)
        return 'ready_for_human_confirmation' if missing == 'pending_confirmation' else 'collecting_'+missing
    if prospect.get('purchase_interest'):return 'interested'
    if prospect.get('info_requested'):return 'informed'
    return 'discovery'


def next_prompt(prospect:dict, product_name:str='TradeOS')->str:
    step=missing_field(prospect)
    return {
        'demo_consent':f'¿Te gustaría recibir una demostración de {product_name}?',
        'email':'¿Cuál es tu correo de contacto para coordinar la demostración?',
        'company':'¿Cómo se llama tu empresa o agencia de carga?',
        'contact_name':'¿Cómo te llamas para registrar la solicitud?',
        'availability':'¿Qué día y horario prefieres para la demostración? Indícanos la hora de Lima.',
        'pending_confirmation':'La solicitud quedó registrada y está pendiente de confirmar disponibilidad. Te contactaremos por este WhatsApp.',
        'completed':'Tu demostración ya está confirmada. Si necesitas cambiarla, indícanos por este chat.',
    }[step]


def decision_report(text:str, facts:dict, prospect:dict, previous_reply:str='')->dict:
    intent=intent_for_turn(text,facts,previous_reply)
    return {'policy_version':POLICY_VERSION,'intent':intent,'funnel_stage':funnel_stage(prospect),
            'next_required_field':missing_field(prospect),
            'explanation':'CRM state drives the demo; documents only answer product questions'}
