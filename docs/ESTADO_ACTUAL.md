# Estado de avance — 20 de noviembre de 2026

> [!NOTE]
> **Registro histórico.** Este documento conserva el estado del proyecto al **20 de noviembre de 2026** y no se actualiza con avances posteriores. El estado vigente (incluyendo los artefactos n8n de la rama `feat/n8n-assistant-core`, el `Orchestrator DEV` y sus pruebas) está documentado en [`docs/PROJECT_STATUS.md`](PROJECT_STATUS.md).

Este documento registra únicamente avances comprobados del prototipo académico. No equivale a una validación de integración productiva ni sustituye las evidencias del reporte.

## Resumen

- Repositorio GitHub creado y trabajo organizado mediante ramas y pull requests.
- Base de datos Supabase de desarrollo configurada con datos sintéticos, migraciones y controles de acceso.
- n8n local existente reutilizado; no se creó una segunda instancia.
- Comunicación HTTP desde el contenedor n8n hacia la API REST de Supabase comprobada.
- El workflow funcional del asistente todavía no está implementado.

## Control de versiones

- Repositorio: https://github.com/rodolfo010385ia/mazda-posventa-agent
- Rama de trabajo: `feat/n8n-assistant-core`
- PR #1, PR #2 y PR #3 integradas a `main`.
- El trabajo nuevo de orquestación debe continuar en ramas de funcionalidad y pasar por pull request.
- No trabajar directamente sobre `main`.

## Supabase — entorno de desarrollo

Proyecto Supabase: `mazda-posventa` (región `us-east-2`).

### Esquema y seguridad

- 11 tablas creadas para distribuidores, perfiles de asesores, clientes, vehículos, catálogo, solicitudes, horarios, disponibilidad, citas, aprobaciones y errores.
- Migraciones 001–004 aplicadas y sincronizadas en el proyecto remoto.
- Políticas RLS y permisos de lectura limitados por concesionaria para usuarios autenticados.
- `error_logs` no expone lectura a usuarios autenticados.
- No se concedieron permisos de escritura a los roles `anon` ni `authenticated` en las tablas protegidas.
- Los datos cargados son sintéticos; no se conectan sistemas productivos de Mazda.

### Pruebas registradas

- Pruebas locales pgTAP: 48/48 assertions aprobadas.
- QA remoto de solo lectura: 15 PASS, 0 FAIL y 3 BLOCKED.
- Se comprobó aislamiento de perfiles y distribuidores de prueba, y respuesta 403/42501 para lectura de `error_logs`.
- Las tablas operativas remotas estaban vacías durante parte de la validación; una consulta sin filas no demuestra por sí sola aislamiento de registros existentes.
- Las pruebas bloqueadas no ejecutaron escrituras remotas. No se debe describir el QA remoto como una prueba CRUD completa.

## n8n — entorno local

- Se reutiliza el contenedor Docker existente llamado `n8n`.
- Imagen: `docker.n8n.io/n8nio/n8n`.
- Versión comprobada: `2.47.5`.
- Puerto publicado localmente: `5678`.
- Persistencia del directorio `/home/node/.n8n` mediante volumen Docker `n8n_data`.
- El contenedor está conectado a su red bridge original y a la red Docker de Supabase `supabase_network_mazda-posventa-agent`.
- Desde n8n se resolvió el host Docker `db` y se obtuvo la IP interna del contenedor PostgreSQL.
- Prueba HTTP desde el contenedor n8n hacia `http://supabase_kong_mazda-posventa-agent:8000/rest/v1/`: respuesta HTTP 200 y documento Swagger de PostgREST.
- El acceso de usuario a la interfaz de n8n se realiza mediante HTTPS sobre Tailscale.

### Alcance exacto de lo validado

La respuesta HTTP 200 demuestra conectividad con el gateway/API REST. Todavía no valida autenticación con una clave, consultas a tablas, permisos efectivos desde n8n ni operaciones de escritura.

## Workflow

- Se comprobó que la interfaz de n8n permite iniciar sesión y crear workflows.
- Se propuso el nombre `01 - Mazda Posventa - Conexion Supabase`.
- A la fecha de este registro no hay evidencia de que ese workflow haya sido guardado ni exportado. Por tanto, no se incluye todavía un JSON de workflow en el repositorio.

## Próximos pasos

1. Confirmar y guardar el workflow inicial en n8n.
2. Crear una credencial de mínimo privilegio en n8n; no escribir claves en nodos, archivos ni Git.
3. Ejecutar una consulta REST de solo lectura sobre una tabla de prueba autorizada.
4. Exportar el workflow sin credenciales y versionarlo en `n8n/workflows/`.
5. Implementar validación de entrada, clasificación con Gemini, manejo de errores y aprobación humana antes de acciones sensibles.
6. Mantener evidencia numerada y datos sintéticos para el reporte académico.

## Seguridad y operación

- No subir archivos `.env`, tokens, contraseñas, service-role keys ni exportaciones de workflows con credenciales.
- No exponer PostgreSQL directamente al modelo Gemini.
- No habilitar escrituras desde n8n hasta definir credenciales, políticas y casos de uso de mínimo privilegio.
- No recrear ni reemplazar el contenedor n8n existente sin un plan de respaldo y preservación del volumen `n8n_data`.
