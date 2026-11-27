# CORIVA GrowthOS — Autopilot

**Plataforma local de automatización comercial e inteligencia artificial de CORIVA PERÚ S.A.C.**

GrowthOS concentra prospectos, CRM, agentes de IA, campañas, formularios, embudos comerciales y un puente opcional de WhatsApp Web. Está diseñado para trabajar **primero en local**, con aprobación humana antes de publicar campañas o enviar comunicaciones. La integración con servicios externos depende de la configuración y los permisos de cada proveedor.

> **Ubicación recomendada:** `C:\Proyectos\CORIVA_GrowthOS_2.0_Autopilot`  
> **Versión real:** consultar `http://localhost:8078/api/health`; el nombre de la carpeta es histórico y no indica la versión que ejecuta el backend.

## 1. Requisitos

- Windows 11 con **Docker Desktop** encendido y motor Linux/WSL2.
- PowerShell y conexión a Internet para descargar imágenes Docker la primera vez.
- Archivo `.env` configurado en la raíz. **Nunca compartirlo ni subirlo a Git**.
- Python 3.11+ **solo para scripts locales y pruebas**; **no** es necesario un `.venv` para ejecutar el sistema por Docker.

## 2. Iniciar GrowthOS

Abre **PowerShell** en VS Code:

```powershell
cd C:\Proyectos\CORIVA_GrowthOS_2.0_Autopilot

docker compose config --services
# Si ya existe .env, conserva sus claves; no lo reemplaces por .env.example.
# Solo si es una instalación NUEVA, configura antes el entorno:
# powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1

docker compose up -d --build db api worker web

docker compose ps
Invoke-RestMethod http://localhost:8078/api/health
```

**Abrir:**

| Servicio | URL |
|---|---|
| Aplicación web | http://localhost:3078 |
| API / Swagger | http://localhost:8078/api/docs |
| Salud API | http://localhost:8078/api/health |

El panel solicita la `APP_API_KEY` almacenada en el `.env` local. No la pegues en chats, capturas o commits.

Para iniciar luego **sin reconstruir** las imágenes:

```powershell
docker compose up -d db api worker web
```

Para detener sin borrar datos:

```powershell
docker compose down
```

**Nunca uses `docker compose down -v` si deseas conservar información.**

## 3. Arquitectura y carpetas

```text
CORIVA_GrowthOS_2.0_Autopilot/
├── backend/            FastAPI, lógica comercial, agentes y worker
├── frontend/           Interfaz estática servida mediante Nginx
├── whatsapp-bridge/    Puente opcional WhatsApp Web
├── n8n/                Archivos de automatización, si se usan
├── nginx/              Configuración del servidor web
├── scripts/            Configuración, pruebas y diagnóstico
├── secrets/            Archivos privados locales; NO subir a Git
├── docker-compose.yml  Servicios y volúmenes
├── .env                Credenciales activas; NO subir a Git
├── .env.example        Plantilla: debe contener SOLO valores inocuos
└── README.md           Guía única del proyecto
```

Servicios base: `db` (PostgreSQL), `api` (FastAPI), `worker` (trabajos) y `web` (Nginx). Datos persistentes: volúmenes Docker `pg_data` y `media_data`.

## 4. Servicios opcionales

**WhatsApp Web** (solo después de configurarlo y aceptar el riesgo de un conector no oficial):

```powershell
docker compose --profile whatsapp-web up -d wa-web
docker compose --profile whatsapp-web ps
docker compose --profile whatsapp-web logs --tail=80 wa-web api
```

Desde el panel, abre **WhatsApp**, vincula el teléfono mediante QR y comprueba la recepción de mensajes antes de habilitar cualquier automatización. La sesión se guarda en el volumen `wa_web_session`. Un puente WhatsApp Web no oficial puede desconectarse o incumplir las condiciones de la plataforma; para uso empresarial crítico, evaluar la API oficial.

**n8n**, si se requiere:

```powershell
docker compose --profile automation up -d n8n
# Panel local: http://localhost:5679
```

**Ollama:** si ya se ejecuta en Windows, usa en `.env` `AI_PROVIDER=ollama`, `OLLAMA_URL=http://host.docker.internal:11434` y un `OLLAMA_MODEL` instalado. Alternativamente, existe el perfil `models` en Docker, que no es necesario cuando Ollama ya corre en el host. OpenAI necesita su propia `OPENAI_API_KEY` y genera costos según uso.

**Video Factory:** producto independiente. No se inicia ni queda integrado automáticamente por arrancar GrowthOS; hay que validar el contrato de su API.

## 5. Depuración rápida

Ejecutar desde la raíz del proyecto:

```powershell
docker compose ps
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\diagnostico.ps1
docker compose logs --tail=100 api worker web db
```

Si la web abre pero la API no responde: revisa `api`, la salud de `db`, `APP_API_KEY` y los logs. Si WhatsApp no conecta: revisa `wa-web`, el estado del QR, la sesión existente y el perfil `whatsapp-web`. Si Ollama no responde: prueba el servidor local y la URL desde el contenedor; no descargues modelos sin necesidad.

Pruebas locales opcionales (recrean `.venv`, **no afectan** el Docker productivo):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-local.ps1
```

## 6. Respaldo y seguridad

- **Conservar:** `.env`, `secrets/`, base de datos, `media_data`, `wa_web_session` y configuraciones de integraciones.
- **No borrar volúmenes** para limpiar espacio. Antes de cualquier actualización importante, generar y comprobar un respaldo de PostgreSQL y de archivos/sesiones necesarios.
- No activar campañas, envíos automáticos, WhatsApp o formularios públicos sin autorización, consentimiento y validación de seguridad.
- No publicar en Internet los puertos locales ni Nginx sin autenticación, TLS y revisión de permisos.
- La funcionalidad disponible se confirma con el código actual y `/api/health`, **no** con carpetas históricas 3.x.

## 7. Repositorio Git ordenado

Mantener **un solo repositorio privado** para GrowthOS. No subir `.env`, `secrets/`, sesiones, datos, respaldos, dependencias o ZIP antiguos. Verificar `.gitignore`, especialmente `.env.example`, antes de agregar archivos.

```powershell
git status --short
git add -n .
git ls-files .env
# Si ya estaba versionado: git rm --cached .env  (no elimina el archivo local)
```

**Importante:** `.gitignore` no elimina secretos del historial Git. Si alguna credencial se publicó, hay que revocarla/rotarla y limpiar el historial antes de compartir el repositorio.

## 8. Checklist antes de trabajar

- [ ] Docker Desktop iniciado; `docker compose ps` muestra los servicios principales.
- [ ] `http://localhost:3078` abre el panel y `8078/api/health` responde.
- [ ] CRM y campañas existentes siguen visibles.
- [ ] WhatsApp y Ollama verificados **solo si se usan**.
- [ ] Hay copia de seguridad de datos antes de actualizar o cambiar versiones.

---

**CORIVA PERÚ S.A.C.** · Uso interno · Esta guía sustituye la documentación dispersa de versiones antiguas; no afirma que las integraciones externas estén productivas hasta comprobarlas.
