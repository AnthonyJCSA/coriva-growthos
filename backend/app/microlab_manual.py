"""Deterministic manual sales policy. Bank details come only from private deployment configuration."""
import re
import hashlib
import json

CAMPUS = 'https://corivape.com/educacioncontinua'
SIGNUP = CAMPUS + '/login/signup.php'
LOGIN = CAMPUS + '/login/index.php'
POLICY = 'manual-v1'
FIELDS = {
    'account': ('MICROLAB_INTERBANK_ACCOUNT', r'[0-9]{3}-[0-9]{10}'),
    'cci': ('MICROLAB_INTERBANK_CCI', r'[0-9]{3}-[0-9]{3}-[0-9]{12}-[0-9]{2}'),
    'beneficiary': ('MICROLAB_BANK_BENEFICIARY', None),
    'phone': ('MICROLAB_YAPE_PLIN_PHONE', r'9[0-9]{8}'),
    'mobile_beneficiary': ('MICROLAB_YAPE_PLIN_BENEFICIARY', None),
}

def bank_config(env):
    values = {}
    missing = []
    for key, (var, pattern) in FIELDS.items():
        val = env.get(var, '').strip()
        if not val or (pattern and not re.fullmatch(pattern, val)) or (not pattern and (len(val)>120 or not val.isprintable() or not any(c.isalpha() for c in val))):
            missing.append(var)
        else:
            values[key] = val
    # Explicit confirmation that both mobile payment methods have been checked.
    if env.get('MICROLAB_YAPE_PLIN_CONFIRMED', '') != 'true':
        missing.append('MICROLAB_YAPE_PLIN_CONFIRMED')
    return values, missing

def config_digest(env):
    bank, missing = bank_config(env)
    mode = env.get('MICROLAB_MODE','pilot')
    pilot = env.get('MICROLAB_PILOT_PHONE','') if mode == 'pilot' else ''
    if missing or mode not in ('pilot','live') or (mode=='pilot' and not re.fullmatch(r'[1-9][0-9]{7,14}',pilot)):
        return ''
    return hashlib.sha256(json.dumps([POLICY,bank,mode,pilot],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def payment_text(env, qr_beneficiary):
    bank, missing = bank_config(env)
    if missing:
        raise ValueError('payment_configuration_incomplete')
    return (
        'MicroLab · Acceso completo por S/42, pago único. Elige SOLO uno de estos medios de pago:\n\n'
        '1. QR adjunto — beneficiario: '+qr_beneficiary+'\n'
        '2. Interbank — Cuenta Corriente en soles: '+bank['account']+'\n'
        'CCI: '+bank['cci']+'\nTitular: '+bank['beneficiary']+'\n'
        '3. Yape o Plin: '+bank['phone']+'\nTitular: '+bank['mobile_beneficiary']+'\n\n'
        'Comprueba el destinatario y el importe S/42 antes de confirmar. Envía tu comprobante o escribe OPERACIÓN: seguido de la referencia bancaria. '
        'CORIVA verificará el abono real. Después de la aprobación recibirás los pasos de registro en Moodle. '
        'No compartas contraseñas, claves ni códigos de seguridad.'
    )

def signup_text():
    return ('¡Tu pago de S/42 fue verificado por CORIVA! Ahora sigue estos pasos:\n'
            '1. Crea tu cuenta en '+SIGNUP+' usando el mismo correo indicado al comprar.\n'
            '2. Abre el correo de confirmación de Moodle (revisa también spam) y confirma tu cuenta.\n'
            '3. Inicia sesión en '+LOGIN+' . Si ya tienes cuenta CORIVA, inicia sesión directamente.\n'
            '4. Cuando hayas ingresado, responde CUENTA LISTA. Nuestro equipo verificará y realizará tu matrícula manual en MicroLab. '
            'Todavía no tienes acceso confirmado al curso. No realices otro pago ni compartas tu contraseña.')

def enrolled_text():
    return ('¡Tu matrícula en MicroLab ha sido confirmada! Inicia sesión con tu cuenta en '+LOGIN+
            ' y abre el curso en '+CAMPUS+'/course/view.php?id=7 . '
            'Si olvidaste tu contraseña, usa la recuperación oficial de Moodle. No compartas contraseñas.')

def completion_valid(user_id, email, expected_email, course_id, confirmed, first_login, student):
    return (isinstance(user_id,str) and bool(re.fullmatch(r'[1-9][0-9]{0,17}',user_id))
            and int(user_id)>1 and bool(expected_email) and isinstance(email,str)
            and email.strip().casefold()==expected_email.strip().casefold()
            and type(course_id) is int and course_id==7
            and confirmed is True and first_login is True and student is True)
