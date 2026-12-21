# MicroLab REST — revisión HF2

## Evidencia

- Moodle 4.5 y el curso 7 devolvieron HTTP 200 con `ready=true` y `productionready=true` en una prueba manual de Windows.
- GrowthOS recibió HTTP 403 de tipo HTML en el conector dentro de Docker. Eso no demuestra qué componente de la infraestructura emitió el rechazo.
- La configuración de Moodle fue verificada. No regenerar tokens ni modificar permisos solamente debido al 403.

## Validación local

Desde la raíz del repositorio, ejecutar `py -3.11 scripts/verify_moodle_configuration.py` y pegar, sin mostrarlo, el token restringido que funcionó manualmente. El comprobador compara el token contra el valor efectivo de **api y worker** y no hace ninguna solicitud al campus. No imprime credenciales ni huellas, ni cambia los contenedores.

Si hay discrepancia, reconfigurar el token mediante el configurador de campus 5.5 existente, mantener las respuestas pausadas y volver a verificar la configuración local. Un token cuyo formato sea válido no implica que esté autorizado.

## Comportamiento del conector

Se conserva POST, formulario codificado, ruta REST oficial, HTTPS con verificación de certificados, servicio restringido, sin redirecciones ni reintentos ante denegaciones. El parche distingue formato de token inválido, rechazo HTTP sin JSON y errores JSON de Moodle. No intenta sortear un rechazo de acceso.

Con la configuración local verificada, realizar una sola prueba de salud por el panel; si sigue el 403, correlacionar la hora UTC de inicio y la referencia local con los registros del administrador del servidor y de la CDN. La referencia local no es un identificador emitido por el servidor.

No habilitar la venta pública ni la matrícula automática hasta obtener salud y una matrícula de ensayo válidas. La verificación bancaria sigue siendo obligatoria.

## Pruebas offline

Desde la raíz del repositorio, con las dependencias de backend:

```powershell
$env:PYTHONPATH = "$PWD/backend"
py -3.11 -m unittest discover -s backend/tests -p test_moodle55_diagnostics.py -v
py -3.11 -m unittest discover -s scripts/tests -p test_verify_moodle_configuration.py -v
```

Los casos de HTTP usan exclusivamente MockTransport; no contactan al campus.
