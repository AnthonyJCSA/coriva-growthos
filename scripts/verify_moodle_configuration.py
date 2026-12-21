"""Read-only local comparison of the manually verified Moodle token in both services.

No Moodle request, no settings changes, no credential or digest output.
Run from the GrowthOS root with Python 3.11+.
"""
import getpass
import hashlib
import hmac
import json
import re
import subprocess
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REMOTE = """
import hashlib, json, os, re
from app.moodle55_diagnostics import VERSION
token = os.getenv('MICROLAB_MOODLE_TOKEN', '').strip()
state = 'missing' if not token else ('configured' if re.fullmatch(r'[a-fA-F0-9]{32,128}', token) else 'invalid')
print(json.dumps({
    'digest': hashlib.sha256(token.encode('utf-8')).hexdigest(),
    'state': state,
    'diagnostics': VERSION if re.fullmatch(r'5[.]5[.]0-rc1-hf[0-9]+', VERSION) else 'unknown'
}))
"""


def read_service(name):
    if name not in ('api', 'worker'):
        raise ValueError('invalid service')
    result = subprocess.run(
        ['docker', 'compose', 'exec', '-T', name, 'python', '-c', REMOTE],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='strict', timeout=20, check=True,
    )
    value = json.loads(result.stdout)
    if (
        not isinstance(value, dict)
        or not isinstance(value.get('digest'), str)
        or not re.fullmatch(r'[a-f0-9]{64}', value['digest'])
        or value.get('state') not in ('missing', 'invalid', 'configured')
        or not isinstance(value.get('diagnostics'), str)
        or not re.fullmatch(r'(?:5[.]5[.]0-rc1-hf[0-9]+|unknown)', value['diagnostics'])
    ):
        raise ValueError('unexpected response')
    return value


def compare_services(reference, reader=read_service, emit=print):
    all_match = True
    for name in ('api', 'worker'):
        try:
            value = reader(name)
            match = value['state'] == 'configured' and hmac.compare_digest(reference, value['digest'])
            emit(f'{name.upper()}: formato={value["state"]}; coincide={match}; diagnostico={value["diagnostics"]}')
            all_match = all_match and match
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
            # Never show subprocess output or exception details: they could contain secrets.
            emit(f'{name.upper()}: no se pudo comprobar; revisa contenedor y version instalada')
            all_match = False
    return all_match


def main():
    if not sys.stdin.isatty():
        print('Ejecuta este script en una consola interactiva.')
        return 2
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            token = getpass.getpass('Token restringido que funciono manualmente (no se muestra): ').strip()
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt, OSError):
        print('Entrada de token cancelada o consola no compatible.')
        return 2
    if not re.fullmatch(r'[a-fA-F0-9]{32,128}', token):
        print('El token de referencia no tiene el formato del configurador MicroLab.')
        return 2
    reference = hashlib.sha256(token.encode('utf-8')).hexdigest()
    del token
    success = compare_services(reference)
    print('CONFIGURACION LOCAL CORRECTA' if success else 'CONFIGURACION LOCAL NO VERIFICADA')
    print('No se realizaron solicitudes al campus ni cambios de configuracion.')
    return 0 if success else 1


if __name__ == '__main__':
    sys.exit(main())
