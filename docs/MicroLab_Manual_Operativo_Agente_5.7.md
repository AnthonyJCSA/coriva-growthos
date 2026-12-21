# CORIVA GrowthOS 5.7 RC1 — Política operativa del agente MicroLab
Vigencia de la revisión: 21/12/2026. Basada en GrowthOS 5.6 matrícula manual.
Curso Moodle: 7. Precio vigente del acceso: S/42, pago único.

## Propósito y límites
Agente de atención, venta asistida, postventa, soporte inicial y preparación de seguimientos. No es un nuevo modelo entrenado mediante fine-tuning: combina detección conservadora de intención, estado del CRM, catálogo, respuestas deterministas y conocimiento estructurado aprobado. No ejecuta API de Moodle, no valida la realidad de un abono por OCR ni asigna matrículas. No envía campañas o seguimientos comerciales automáticos. No solicita contraseñas, códigos de autenticación ni datos de tarjetas. No responde por el mero hecho de existir un pedido.

### Línea personal compartida vs línea comercial
- `MICROLAB_BUSINESS_LINE=false` (valor por defecto): silencio ante saludos aislados y mensajes sin señal comercial; debe existir una petición explícita de MicroLab, un comando reconocido o un contexto comercial reciente. Un número con un pedido antiguo no queda etiquetado como conversación comercial para siempre.
- `MICROLAB_BUSINESS_LINE=true`: únicamente para número dedicado al negocio; permite responder a saludos e información genérica, sin activar respuestas a conversaciones no comerciales identificadas.
- Un saludo, una conversación familiar, "ok" o "gracias" no inicia ningún nuevo cobro. Los mensajes ambiguos se conservan para lectura humana; no se inventan respuestas.
- No adjuntar imágenes a un pedido MicroLab si no hay pedido abierto y contexto comercial reciente o caption de comprobante. Toda imagen se considera evidencia por revisar, no pago verificado.
- A modo piloto solo responde el contacto permitido; el operador puede configurar una sesión como humana y pausar globalmente el agente.

## Máquina de estados
| Estado real | Atención permitida | Prohibición |
|---|---|---|
| Interesado | Responder oferta y condiciones aprobadas | Inventar precio o pedir datos innecesarios |
| collecting | Pedir solo nombres, apellidos y correo con plantilla DATOS | Solicitar contraseña |
| consent | Pedir autorización de gestión de datos | Convertirla en consentimiento publicitario |
| quoted | Confirmar cotización vigente y enviada | Emitir pagos sin confirmación |
| awaiting_payment | Mostrar medios verificados si se piden explícitamente y hay cotización válida | Repetir QR por cada mensaje |
| pending_verification | Informar solo cuando pregunten; conciliación por operador | Dar por pagado un comprobante |
| awaiting_registration | Enviar registro oficial tras abono comprobado; guiar cuenta y correo | Crear cuenta por cliente; volver a cobrar |
| registration_reported | Aviso a operador para comprobar primer ingreso y matrícula | Afirmar matrícula por aviso del alumno |
| enrolled | Ayudar con login, curso y contraseña; orientar sobre materiales | Reiniciar embudo o cobrar otra vez |
| failed / pago histórico no vinculado / discrepancia | Derivar revisión humana | Reprocesar o convalidar un pago sin evidencia |

El registro comercial no es una cuenta Moodle. No se restablecen contraseñas desde GrowthOS; las gestiona Moodle. El operador verifica correo, primer inicio de sesión y rol Estudiante del curso 7 antes de registrar entrega.

## Canales de soporte oficiales
- Registro (después de aprobar el abono): https://corivape.com/educacioncontinua/login/signup.php
- Login: https://corivape.com/educacioncontinua/login/index.php
- Recuperación: https://corivape.com/educacioncontinua/login/forgot_password.php
- Curso: https://corivape.com/educacioncontinua/course/view.php?id=7

Si la contraseña se olvidó, compartir solo recuperación oficial e indicar revisión del buzón de correo/spam. Si no llega correo, no aparece curso/material o hay discrepancia, activar atención humana. El cliente nunca debe enviar credenciales. Para reclamos, devoluciones, doble cobro, identidad dudosa o datos no respaldados, atención humana. Un operador decide si se reanuda bot en Comunicaciones. El agente no garantiza un plazo de respuesta.

## Memoria, no repetición y seguridad
El agente consulta el mismo proyecto, lead, chat y pedido. El estado financiero pertenece al backend y no a las afirmaciones de un modelo. Se bloquea una respuesta idéntica reciente (15 minutos) en el mismo chat; el reenvío explícito de QR y la renovación explícita de cotización son excepciones. La notificación de registro/entrega del worker verifica si el mismo mensaje ya fue entregado en el chat. No se afirma que se envió un WhatsApp antes de confirmación de transporte. La ruta original de conversación y las reglas de pausa, privacidad y opt-out se conservan. Los eventos de supresión y handover tienen registro de auditoría. No se altera el historial ni se eliminan pedidos.

## Seguimientos y marketing
Se generan borradores visibles en Matrículas asistidas > Seguimiento y soporte, no envíos ni campañas automáticas. Se usa estado real y actividad reciente. El panel comprueba proyecto, rutas, modo humano, modo piloto, opt-out y ausencia de consentimiento antes de incluir un borrador promocional.
- Interesado, datos, consentimiento o cotización pendiente: un borrador de reactivación si hay permiso explícito de novedades del proyecto y entre 24 horas y 30 días de inactividad.
- Pedido pendiente: si se cumplen los requisitos anteriores, sugerir aclarar dudas y revisar si ya pagó, nunca solicitar un segundo pago.
- Pago reportado sin validar: tarea de operador, no publicidad.
- Abono aprobado, registro pendiente: borrador de ayuda con registro, desde 2 horas sin actividad. Si ya avisó que completó cuenta, tarea de operador.
- Alumno matriculado: no reactivación de nueva compra basada en el pedido.
- Atención humana, baja, exclusión, proyecto incorrecto, piloto no autorizado: sin propuesta comercial.
- Consentimiento explícito: cliente escribe ACEPTO NOVEDADES MICROLAB. Revocación: NO QUIERO NOVEDADES MICROLAB, no me interesa, no me escribas, baja/STOP. No confundir autorización para registro con marketing.
- Operador revisa historial, finalidad, permiso y última comunicación antes de copiar/enviar cada borrador. No enviar borradores por lotes. Fuera de la ventana de 24 horas, comprobar canal y permiso aplicables; no automatizar WhatsApp Web. Mantener un seguimiento moderado, no insistir si no hay respuesta; no iniciar campañas a contactos personales o listas importadas.

### Conocimiento: promociones
En el proyecto MicroLab registrar un documento individual en Conocimiento con el siguiente formato JSON y aprobarlo solo después de comprobarlo. Esta versión admite beneficio vigente al precio de S/42. Un cambio de precio, cupón, regalo cuantificado o excepción requiere nueva política comercial y autorización humana. El ejemplo es de formato, **no es una promoción activa**. Dejarlo sin aprobar o sustituir por datos reales.

```json
{
  "type": "microlab_promotion_v1",
  "title": "Título real",
  "benefit": "Descripción verificable del beneficio",
  "terms": "Condiciones reales",
  "price_pen": 42,
  "starts_on": "2026-12-01",
  "ends_on": "2026-12-01"
}
```
La oferta debe estar vinculada al proyecto, aprobada, tener vigencia por fecha de Lima y respetar el importe autorizado. Se elige la más reciente válida; no se envían promociones expiradas ni referencias no comprobadas.

### Conocimiento: soporte y venta
Crear un documento por respuesta frecuente, vinculado y aprobado en MicroLab, en formato JSON. El reconocimiento se hace por coincidencia exacta normalizada de preguntas/alias. Incluir varias formulaciones reales. No poner enlaces externos, cifras de pago, promesas, descuentos o credenciales en estas respuestas. Los hechos transaccionales se obtienen únicamente del estado real. Ejemplo de estructura (revisar contenido antes de aprobar):

```json
{
  "type": "microlab_faq_v1",
  "questions": ["¿Qué materiales hay?", "Qué recursos incluye MicroLab"],
  "answer": "El campus contiene guías y ejercicios publicados por el equipo de MicroLab."
}
```
No se incrustan datos personales de clientes, comprobantes, números de cuenta ni secretos en la base de conocimiento. Los datos de pago siguen en la configuración privada de la versión 5.6.

## Prueba de aceptación local antes de producción
Pausar respuestas. Aplicar parche sobre 5.6; reconstruir api, worker y web. Mantener piloto y línea compartida por defecto. Probar con número de ensayo autorizado:
1. Mensajes familiares, ok, gracias: no sale mensaje aunque el último pedido esté aprobado.
2. Información MicroLab y precio: S/42; sin documentos inventados.
3. Compra completa: datos, consentimiento, cotización enviada, confirmación, QR; registrar comprobante; no se entrega acceso hasta la aprobación humana.
4. Abono aprobado: enviar registro una vez; comprobar correo y cuenta lista; no cobrar dos veces; verificar matrícula real y registrar en GrowthOS; aviso de acceso.
5. Alumno: pedir ingreso, contraseña olvidada, problema de material; verificar URL y derivación a humano.
6. Pedir dos veces el mismo estado; verificar supresión de duplicado; otro estado debe responder. Solicitud explícita de reenvío de QR autorizada solo si pago pendiente.
7. Opt-in de novedades, revocación y promociones caducadas; ver borrador elegible sin envío automatico. Probar que el chat de ensayo y el contacto personal no reciben seguimientos sin consentimiento.
8. Control de pausa y modo humano. Confirmar que operador puede revisar chat y reanudar voluntariamente.

## Limitaciones de esta versión
No es un nuevo entrenamiento de un modelo LLM. La clasificación conservadora decide silencio o derivación cuando no reconoce un mensaje. Los FAQ y promociones requieren estructura y aprobación individual; no interpreta promociones arbitrarias de texto libre. El panel de seguimiento es una lista de trabajo, no un planificador de campañas ni un control de envíos manuales externos. No garantiza conocer cualquier nueva pregunta. Validación integral con Docker, WhatsApp y Moodle real queda a cargo de la prueba piloto.
