"""Conservative intent policy for a shared personal/business WhatsApp line.
No network calls, AI-driven transactions, or autonomous marketing sends.
"""
import re
import json
import unicodedata
from datetime import date, timedelta
from .microlab_manual import CAMPUS, LOGIN

RESET = CAMPUS + '/login/forgot_password.php'
COURSE = CAMPUS + '/course/view.php?id=7'
MARKETING_YES = 'acepto novedades microlab'
MARKETING_NO = 'no quiero novedades microlab'

def normalize(text):
    t = ''.join(c for c in unicodedata.normalize('NFKD', str(text or '').casefold()) if not unicodedata.combining(c))
    return ' '.join(t.strip().split())

def exact(text):
    return normalize(text).strip('¿?¡!.,;: ')

def matches(pattern, text):
    return bool(re.search(pattern, text))

def acknowledgement(text):
    return exact(text) in {'ok','okay','oki','okey','vale','si','no','ya','listo','gracias','muchas gracias',
                           'perfecto','entendido','bien','de acuerdo','excelente','genial','👍','🙏','👌','✅'}

def explicit_status(text):
    t = exact(text)
    return t in {'mi acceso','mi pago','estado de mi pago','estado de mi pedido','estado de mi matricula','estado de mi acceso'} or matches(
        r'\b(?:pago|pedido|matricula|inscripcion|abono|comprobante|acceso)\b.{0,45}\b(?:valid|verific|confirm|aprob|pendient|rechaz|activ|estado|list[oa]|recibid)\w*\b|\b(?:valid|verific|confirm|aprob|rechaz|recib|activ|estado)\w*\b.{0,45}\b(?:pago|pedido|matricula|inscripcion|abono|comprobante|acceso)\b',t)

def marketing_withdrawal(text):
    return exact(text) in {MARKETING_NO,'no quiero promociones','no quiero recibir novedades','no me interesa','no me escribas','no quiero recibir mensajes'}

def intent(text, *, known=False, recent=False, business_line=False):
    t=exact(text)
    # Only exact commands override uncertain context. Generic personal messages never trigger a state reply.
    if not t or acknowledgement(t):return 'silent'
    if t==MARKETING_YES:return 'marketing_yes'
    if marketing_withdrawal(t):return 'marketing_no' if t==MARKETING_NO or recent else 'silent'
    if t in {'confirmo acceso 42','confirmo pro 42','confirmo acceso s/42','reenviar qr','reenviar medios de pago','acceso','acceso completo','microlab','microlab pro'} or t.startswith('datos:') or t.startswith('operacion:'):return 'transaction'
    branded=matches(r'\b(?:microlab|micro lab|coriva|moodle)\b',t)
    scope=branded or recent or business_line
    if t in {'hablar con asesor','hablar con humano','hablar con una persona','atencion humana','asesor humano'}:return 'human'
    if matches(r'\b(?:olvide|olvidado|olvide mi|restablecer|recuperar|cambiar|perdi|no recuerdo)\b.{0,45}\b(?:contrasena|clave|credenciales|accesos)\b|\b(?:contrasena|clave)\b.{0,25}\b(?:olvidada|perdida)\b',t):
        return 'password' if scope or known else 'silent'
    if matches(r'\b(?:no (?:puedo|logro|me deja) (?:entrar|ingresar|iniciar sesion|acceder)|no aparece el curso|no veo el curso|acceso denegado|error al iniciar sesion|correo de confirmacion|no (?:llego|recibo) (?:el )?correo|no puedo descargar|no funciona el enlace)\b',t):
        return 'support' if scope or known else 'silent'
    if t in {'cuenta lista','ya me registre','ya cree mi cuenta','ya inicie sesion'}:return 'registration'
    if t in {'mi acceso','mi pago'}:return 'status'
    if t=='estado' and recent and known:return 'status'
    if explicit_status(t) and (scope or known):return 'status'
    if (recent or known) and matches(r'\b(?:ya lo validaron|ya lo verificaron|ya lo aprobaron|ya esta validado|ya esta confirmado)\b',t):return 'status'
    if t=='pro' and scope:return 'transaction'
    if t in {'acepto','si acepto','acepto la politica de privacidad','cancelar'}:return 'transaction' if recent or known else 'silent'
    if matches(r'\b(?:ya pague|realice el pago|hice el pago|envie el comprobante)\b',t):return 'reported' if scope else 'silent'
    if t in {'medios de pago','datos de pago','cuenta interbank','yape','plin','transferencia'}:return 'transaction' if scope else 'silent'
    if matches(r'\b(?:quiero|deseo|me interesa|quisiera)\b.{0,45}\b(?:matricularme|inscribirme|adquirir|comprar|acceder|entrar|acceso|pro)\b',t):
        return 'transaction' if scope or t in {'quiero acceso','quiero comprar','quiero matricularme','quiero inscribirme','quiero acceder'} else 'silent'
    if matches(r'\b(?:usd|dolar|dolares|internacional|otro pais)\b',t) and scope:return 'transaction'
    if matches(r'\b(?:promocion|promociones|descuento|descuentos|oferta|ofertas|novedades)\b',t) and scope:return 'promotion'
    if matches(r'\b(?:iniciar sesion|como ingreso|como entro|como accedo|link del curso|enlace del curso|donde ingreso|donde esta el curso|link de acceso|enlace de acceso)\b',t) and (scope or known):return 'login'
    if matches(r'\b(?:me cobraron dos veces|pago duplicado|estafa|reclamo|reembolso|devolucion|cambiar (?:el |mi )?correo|cuenta ajena|no estoy matriculado|no figuro matriculado|quiero hablar con|hablar con un asesor)\b',t) and (scope or known):return 'human'
    if matches(r'\b(?:precio|cuanto cuesta|cuanto vale|costo|incluye|beneficios|informacion|gratis|free|gratuito|contenido|materiales|modulos|temario|certificado|sesiones)\b',t) and scope:return 'information'
    if t in {'hola','buenos dias','buenas tardes','buenas noches','buenas'}:
        return 'greeting' if recent or business_line else 'silent'
    if scope and matches(r'\b(?:soporte|ayuda|consulta|problema|duda|error|asesor)\b',t):return 'support'
    return 'knowledge' if branded else 'silent'

def prior_business_message(text):
    """Require a previous explicit business inbound, never merely an old bot status."""
    t=exact(text)
    return bool(matches(r'\b(?:microlab|moodle|coriva)\b',t) or intent(t) in {'transaction','registration','marketing_yes','status'} and t not in {'acepto','cancelar','estado'})

def repeat_block(new, previous, age, *, explicit_resend=False):
    if explicit_resend or not previous or age is None or age < timedelta(0): return False
    return age < timedelta(minutes=15) and normalize(new)==normalize(previous)

def approved_promotion(body, today=None):
    """Strict, approved scoped JSON. No alternate prices or free text with unverified links."""
    try: v=json.loads(body)
    except (ValueError,TypeError):return None
    if not isinstance(v,dict) or v.get('type')!='microlab_promotion_v1':return None
    try: start=date.fromisoformat(v['starts_on']);end=date.fromisoformat(v['ends_on'])
    except (ValueError,KeyError,TypeError):return None
    now=today or date.today()
    if not start<=now<=end or v.get('price_pen')!=42:return None
    title=str(v.get('title','')).strip(); benefit=str(v.get('benefit','')).strip(); terms=str(v.get('terms','')).strip()
    if not all(0<len(x)<=n and x.isprintable() for x,n in [(title,80),(benefit,200),(terms,220)]):return None
    t=normalize(' '.join([title,benefit,terms]))
    if matches(r'https?://|www\.|@|\b(?:garantiz\w*|contrasena|depositar|transferir|yape|plin|cci|cuenta bancaria)\b|s/|\$|\d',t):return None
    return f'{title}: {benefit}. Condiciones: {terms}. Vigente hasta {end.strftime("%d/%m/%Y")}. Precio del acceso: S/42, pago único.'

def approved_faq(body, text):
    """Curated project-approved answer, with explicit question aliases."""
    try: v=json.loads(body)
    except (ValueError,TypeError):return None
    if not isinstance(v,dict) or v.get('type')!='microlab_faq_v1':return None
    phrases=v.get('questions'); answer=v.get('answer')
    if not isinstance(phrases,list) or not 1<=len(phrases)<=12 or not isinstance(answer,str) or not 1<=len(answer)<=500:return None
    if not all(isinstance(x,str) and 5<=len(x)<=150 for x in phrases):return None
    # Exact normalized aliases. Commercial and identity/settlement assertions must go through the state machine.
    if exact(text) not in {exact(x) for x in phrases}:return None
    if matches(r'https?://|www\.|@|\$|s/|\d|\b(?:pago|abon\w*|aprob\w*|matricul\w*|contrasena|garantiz\w*|transfer\w*|yape|plin|cci|descuento|promocion)\b',normalize(answer)):return None
    return answer.strip() or None

def followup(stage, age, marketing, *, opted_out=False, human=False, promo=None):
    """Draft suggestions only. No scheduling or sending. Aged payments never trigger a second charge."""
    if opted_out or human or age is None or age < timedelta(hours=2):return None
    if stage=='awaiting_registration':
        return {'kind':'transactional','text':'Hola, ¿pudiste crear y confirmar tu cuenta de Moodle? Si necesitas ayuda con el registro, avísanos por este chat.'}
    if stage=='registration_reported':
        return {'kind':'operator','text':'Revisar cuenta, primer ingreso y matrícula en Moodle. No enviar otra solicitud de pago.'}
    if stage=='pending_verification':
        return {'kind':'operator','text':'Conciliar el abono reportado antes de activar cualquier acceso. No solicitar un nuevo pago.'}
    if stage in {'enrolled','failed','rejected','legacy_paid','cancelled','unknown'}:return None
    if not marketing or age < timedelta(hours=24) or age > timedelta(days=30):return None
    if stage=='awaiting_payment':
        msg='Hola, ¿te quedó alguna duda sobre tu pedido de MicroLab? Si ya realizaste el pago, avísanos para revisar el abono. No necesitas pagar de nuevo.'
    elif stage in {'collecting','consent','quoted','interested'}:
        msg='Hola, ¿sigues interesado en aprender IA aplicada con MicroLab? Si quieres, podemos aclarar tus dudas. Si prefieres no recibir novedades, responde NO QUIERO NOVEDADES MICROLAB.'
        if promo:msg+=' '+promo
    else:return None
    return {'kind':'marketing','text':msg}
