"""Structured, redacted operational diagnostics for the existing restricted Moodle service."""
import datetime
import json
import time
import uuid
import httpx

VERSION = "5.5.0-rc1-hf1"
FUNCTIONS = {"local_microlabbridge_health": "health", "local_microlabbridge_enrol": "enrol"}
SAFE_CODES = {
    "invalidtoken": "invalid_token",
    "accessexception": "service_access_denied",
    "webservice_access_exception": "service_access_denied",
    "nopermissions": "service_access_denied",
    "servicerequireslogin": "service_access_denied",
    "servicerequirescapability": "service_access_denied",
    "identityconflict": "identity_review",
    "notready": "course_not_ready",
    "invalidparameter": "invalid_parameters",
}
MESSAGES = {
    "token_missing": "Token Moodle no configurado",
    "http_403": "Moodle/hosting rechazo HTTP 403; revisar permisos y registro de seguridad con el administrador",
    "http_401": "Moodle/hosting rechazo HTTP 401; revisar credencial autorizada",
    "http_404": "Moodle REST no encontrado (HTTP 404); verificar instalacion y ruta",
    "http_429": "Moodle/hosting limito solicitudes (HTTP 429); esperar y revisar limites",
    "http_redirect": "Moodle REST devolvio una redireccion; verificar URL configurada",
    "timeout": "Tiempo de espera agotado al consultar Moodle",
    "connection_error": "No se pudo establecer conexion HTTPS con Moodle; revisar red, DNS y certificado",
    "transport_error": "Fallo de transporte HTTPS hacia Moodle",
    "invalid_json": "Moodle no devolvio JSON valido; revisar respuesta y registros del servidor",
    "invalid_shape": "Moodle devolvio una respuesta inesperada",
    "invalid_token": "Moodle rechazo el token; revisar su vigencia y servicio asignado",
    "service_access_denied": "Moodle rechazo los permisos del servicio restringido",
    "identity_review": "El alumno requiere revision de identidad",
    "course_not_ready": "El curso 7 no esta preparado",
    "invalid_parameters": "Moodle rechazo los parametros; revisar contrato",
    "moodle_rejected": "Moodle rechazo la solicitud; revisar configuracion del servicio",
    "invalid_function": "Funcion no permitida por el conector",
}
class CampusRemoteError(RuntimeError):
    def __init__(self, code, reference):
        self.code = code
        self.reference = reference
        super().__init__(code)

def describe_error(exc):
    if not isinstance(exc, CampusRemoteError):
        return "No se pudo verificar el servicio REST restringido; consulta los logs de GrowthOS."
    message = MESSAGES.get(exc.code)
    if message is None:
        message = f"Moodle/hosting devolvio {exc.code.upper()}"
    return f"{message}. Ref. {exc.reference}"

def kind(content_type):
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime == "application/json" or mime.endswith("+json"):
        return "json"
    if mime in ("text/html", "application/xhtml+xml"):
        return "html"
    if mime == "text/plain":
        return "text"
    return "other" if mime else "absent"

async def call(campus, token, function, params, *, transport=None):
    # Never store or log URLs, query strings, raw headers, bodies, tokens or parameters.
    reference = uuid.uuid4().hex[:16]
    started = time.monotonic()
    record = {
        "event": "microlab_moodle_rest",
        "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "ref": reference, "operation": FUNCTIONS.get(function, "unknown"),
        "http": None, "response_type": None
    }
    def emit(code):
        record.update(result=code, elapsed_ms=round((time.monotonic() - started) * 1000))
        print(json.dumps(record, ensure_ascii=True, sort_keys=True), flush=True)

    def fail(code):
        emit(code)
        raise CampusRemoteError(code, reference) from None

    if function not in FUNCTIONS:
        fail("invalid_function")
    if not token:
        fail("token_missing")
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False, trust_env=False, transport=transport) as client:
            r = await client.post(campus + "/webservice/rest/server.php",
                data={**params, "wstoken": token, "wsfunction": function, "moodlewsrestformat": "json"})
    except httpx.TimeoutException:
        fail("timeout")
    except httpx.ConnectError:
        fail("connection_error")
    except httpx.RequestError:
        fail("transport_error")
    record["http"] = r.status_code
    record["response_type"] = kind(r.headers.get("content-type", ""))
    # Preserve HTTP result before JSON parsing. Do not follow redirects or retry rejected traffic.
    if 300 <= r.status_code < 400:
        fail("http_redirect")
    if not 200 <= r.status_code < 300:
        fail("http_" + str(r.status_code))
    try:
        result = r.json()
    except (ValueError, UnicodeError):
        fail("invalid_json")
    if not isinstance(result, dict):
        fail("invalid_shape")
    if result.get("exception") or result.get("errorcode"):
        code = result.get("errorcode")
        fail(SAFE_CODES.get(code, "moodle_rejected") if isinstance(code, str) else "moodle_rejected")
    emit("ok")
    return result
