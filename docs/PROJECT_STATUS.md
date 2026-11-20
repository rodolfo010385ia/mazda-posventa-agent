# Estado del proyecto

> Este archivo es la bitácora operativa compartida para ChatGPT, Google Antigravity y el usuario. Actualizarlo al cerrar cada tarea relevante. No confundir trabajo planeado con trabajo ejecutado o probado.

## Identificación
- Proyecto: Asistente IA para Posventa Mazda (prototipo académico).
- Repositorio: https://github.com/rodolfo010385ia/mazda-posventa-agent
- Entorno del usuario: macOS Intel (x86_64).
- IDE/agente de desarrollo: Google Antigravity.
- Tutoría y revisión: ChatGPT.
- Última actualización: 2026-11-20 (revisión de estado Supabase y QA).
- Rama de trabajo documental: `docs/phase-1-functional-design`.

## Fase actual
**Fase 1 — Diseño funcional y arquitectura.**

Estado: en progreso. Se cuenta con diseño funcional (`docs/01-diseno-funcional.md`), modelo de datos (`docs/02-modelo-datos-supabase.md`), migraciones `001`–`004` aplicadas en Supabase remoto, seed sintético y pruebas de aislamiento de lectura con dos sesiones reales de Supabase Auth (`SYN-064` y `SYN-065`). La suite pgTAP local pasó 48/48 aserciones. La validación QA remota de solo lectura pasó 15 pruebas, no registró fallos y dejó 3 pruebas de escritura bloqueadas intencionalmente. Aún no se han implementado ni probado workflows n8n, APIs de negocio, chatbot, operaciones transaccionales ni reservas.

## Arquitectura propuesta
| Componente | Decisión / estado |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| IA | Gemini vía Google AI Studio, plan gratuito |
| API 1 | Disponibilidad de citas simulada |
| API 2 | Consulta de catálogo de mantenimiento preventivo |
| Aprobación humana | Vista web interna del asesor; Supabase Auth para autenticación; Slack como posible notificación auxiliar |
| Persistencia | Supabase |
| Auxiliares | Python; Apps Script solo si se justifica |
| Versionamiento | Git + GitHub, ramas por feature y Pull Requests |

## Alcance y restricciones vigentes
- Prototipo académico, sin integración oficial con Mazda ni con sistemas productivos.
- Usar únicamente datos sintéticos.
- No emitir diagnósticos mecánicos definitivos.
- Escalar síntomas críticos a una persona.
- Mantenimiento preventivo: permitir confirmación automática cuando los datos sean válidos y exista disponibilidad.
- Mantenimiento correctivo: usar estados internos controlados; mostrar sus etiquetas en español al cliente y al asesor. Si no hay refacciones, usar `parts_unavailable` y mantener la solicitud abierta; si posteriormente hay refacciones, pasar a `pending_approval` y exigir autorización expresa antes de confirmar.
- Síntomas críticos de seguridad: generar alerta prioritaria y derivar a revisión humana independientemente del tipo de mantenimiento.
- No subir secretos ni credenciales al repositorio.
- Los precios y condiciones del catálogo deben llevar fuente y fecha de consulta; sujetos a confirmación del distribuidor.
- Las cifras económicas del caso de negocio son referencias/supuestos por validar, no resultados medidos por el prototipo.

## Hechos comprobados en GitHub
- [x] El repositorio remoto está disponible en la URL indicada.
- [x] Existe la rama `main`.
- [x] README documenta arquitectura, alcance y estructura.
- [x] Existe `.gitignore` con exclusiones para secretos y archivos locales.
- [x] Existe `docs/ROADMAP.md` y `docs/DECISIONES_TECNICAS.md`.
- [x] PR #1 de gobierno documental fue integrado a `main` mediante merge commit `b081bcd`.
- [x] El usuario verificó localmente la rama `main`, sincronizada con `origin/main`, y árbol limpio.
- [x] Se creó la rama `docs/phase-1-functional-design` a partir de `main`.
- [x] Se agregó `docs/01-diseno-funcional.md` como borrador inicial en la rama de trabajo.

## Entorno Supabase
- Proyecto de desarrollo/pruebas: `mazda-posventa` (`kvhhrtvvtsiczdikdyqw`), región `us-east-2` (Ohio, EE. UU.).
- La CLI local está instalada (`supabase` 3.2.0) y el proyecto remoto está vinculado; las migraciones `001`–`004` figuran aplicadas en remoto. La figura 09 acredita la sincronización histórica de 001–003; la lista de migraciones remotas confirmó posteriormente 001–004.
- Se ejecutó `npx supabase db push --include-seed --remote`; el seed `02-concesionarias-horarios-sinteticos.sql` terminó sin errores y el usuario confirmó que hay registros visibles en `dealers`, `dealer_business_hours` y `availability_slots`.
- Aunque Supabase muestra el entorno remoto como `production`, este proyecto se reserva para desarrollo y pruebas académicas con datos sintéticos. Se creará un proyecto Supabase separado para la versión estable que se compartirá con los docentes.
- Se crearon dos usuarios Auth sintéticos con perfil activo `advisor`: `asesor.demo@example.com` (`SYN-064`) y `asesor.demo2@example.com` (`SYN-065`), ambos verificados con sesiones reales desde el HTML local (`error_logs` bloqueado con `403` / `42501` en ambos).
- Migración `20261119000200_advisor_read_policies.sql` aplicada; RLS limita las lecturas al perfil/dealer del asesor. Se probaron claims simuladas en SQL Editor: 1 perfil, solo `SYN-064`, 7 horarios y 200 espacios.
- Prueba anónima sobre `dealers`: 0 filas visibles por RLS. La migración 004 establece SELECT para `authenticated` en las 10 tablas autorizadas, mantiene `error_logs` sin SELECT y revoca INSERT/UPDATE/DELETE de las 11 tablas para `anon` y `authenticated`.
- Las migraciones `20261119000100`, `20261119000200`, `20261119000300` y `20261120000400` están aplicadas en Supabase remoto; `npx supabase migration list --remote` confirmó que las cuatro están sincronizadas.
- La migración `20261120000400_minimum_table_privileges.sql` también se probó localmente junto con la suite pgTAP (48/48).
- La suite `npx supabase test db` pasó 48/48 aserciones en local.
- QA remota de solo lectura: 15 PASS, 0 FAIL y 3 BLOCKED. Los bloqueos corresponden a pruebas de INSERT/UPDATE/DELETE no ejecutadas por `QA_READ_ONLY=true`; no deben presentarse como denegaciones de escritura comprobadas vía API remota. Reportes: `evidence/qa/qa-isolation-report.md` y `.json`.
- Los asesores reales de prueba accedieron a sus propios perfiles y datos de concesionaria; consultas cruzadas entre SYN-064 y SYN-065 no devolvieron registros. `error_logs` fue rechazado con HTTP 403 / SQLSTATE `42501` en ambas sesiones.
- Las tablas operativas consultadas por la suite QA (catálogo, solicitudes, clientes, vehículos, citas y eventos) no contenían registros; por ello, las respuestas vacías no demuestran por sí solas aislamiento de filas existentes en esas tablas. La suite pgTAP local crea datos sintéticos transaccionales para probar parte de esas políticas.
- No conectar datos reales.

## Pendiente de validar en el equipo local
- [x] Sincronizar en el Mac los últimos commits de `docs/phase-1-functional-design` (confirmado por el usuario: rama al día y árbol limpio).
- [ ] Revisar el contenido del diseño funcional.
- [ ] Confirmar si el catálogo inicial se limitará a Mazda Zapata Querétaro.
- [ ] Validar manualmente los intervalos, actividades y precios publicados en la fuente Mazda.
- [ ] Revisar que no existan secretos ni datos personales en el historial antes de cada PR.
- [ ] Verificar conteos exactos del seed en las tres tablas y comprobar horarios/slots.

## Desarrollo funcional — aún no implementado ni probado
- [x] Diseño lógico de tablas y relaciones documentado en `docs/02-modelo-datos-supabase.md`; nombres sin sufijo `_demo`.
- [x] Dataset SQL sintético de 96 concesionarias (3 por entidad federativa), horarios semanales y espacios móviles de 14 días en `supabase/seed/02-concesionarias-horarios-sinteticos.sql` (ejecutado en Supabase; usuario confirmó visualmente registros en `dealers`, `dealer_business_hours` y `availability_slots`).
- [x] Migración inicial `supabase/migrations/20261119000100_initial_schema.sql` aplicada en Supabase; usuario confirmó que las 11 tablas aparecen en `public`. RLS está activado sin políticas públicas, por lo que el acceso de API permanece denegado por defecto hasta definir políticas.
- [ ] Contrato JSON definitivo para las dos APIs y los canales.
- [ ] Implementar el modelo de estados con códigos internos y etiquetas visibles en español; validar transiciones y auditoría.
- [ ] Catálogo de mantenimiento cargado y validado.
- [ ] API de disponibilidad simulada.
- [ ] API de consulta de mantenimiento.
- [ ] Portal web funcional.
- [ ] Bot de Telegram funcional.
- [ ] Workflow n8n funcional.
- [ ] Integración Gemini probada.
- [ ] Vista interna del asesor para revisión de refacciones, observaciones y autorización.
- [x] Supabase Auth configurado con dos asesores sintéticos de prueba (`SYN-064` y `SYN-065`) para validar aislamiento; integración en la vista web operativa pendiente.
- [x] Políticas RLS iniciales y permisos de lectura documentados; pruebas controladas con claims simuladas aprobadas.
- [x] Aplicar y verificar remotamente las migraciones 001–003.
- [x] Probar aislamiento de lectura con sesiones reales independientes de dos asesores (`SYN-064` y `SYN-065`) desde HTML local.
- [x] Ejecutar suite pgTAP local: 48/48 aserciones aprobadas; incluye inspección de privilegios y denegaciones por privilegio SQL (`42501`) dentro de transacción/rollback.
- [x] Aplicar y verificar remotamente las migraciones 001–004; la lista remota confirmó su sincronización.
- [ ] Probar denegación de escrituras mediante API remota en una prueba controlada y aislada; la suite QA actual omitió intencionalmente esas operaciones (`QA_READ_ONLY=true`) y el HTML de sesiones reales mantiene INSERT/UPDATE/DELETE deshabilitados.
- [ ] Auditoría de acciones del asesor implementada.
- [ ] Aprobación humana probada de extremo a extremo.
- [x] Casos y resultados iniciales de seguridad RLS documentados en `docs/testing/rls-test-cases.md` y `docs/testing/rls-test-results.md`.
- [x] Capturar y guardar evidencias reales 01–10 en `evidence/supabase/`.
- [ ] Matriz funcional V1/V2 del agente n8n/Gemini y evidencias.

## Siguiente tarea
Definir una prueba segura y controlada de denegación de escrituras vía API remota, sin modificar datos persistentes; completar los contratos JSON e implementar las operaciones transaccionales de negocio/reservas.

## Registro de actividad

> **Nota sobre registros históricos:** las entradas fechadas en esta sección conservan el estado tal como se comprobó en el momento de cada hito. Para el estado vigente actual, consultar las secciones superiores (**Entorno Supabase** y **Desarrollo funcional**).

### 2026-11-19 — Migración inicial de esquema Supabase
- Se creó `supabase/migrations/20261119000100_initial_schema.sql` con las 11 tablas del modelo, relaciones, restricciones de datos, índices y RLS activado.
- No se agregaron políticas de lectura/escritura para `anon` o `authenticated`; el acceso queda denegado por defecto hasta definir y probar permisos por rol.
- Se corrigió el seed para que los domingos guarden horas nulas y cumplan la restricción de horario cerrado.
- La migración fue aplicada en Supabase Cloud y `npx supabase migration list --remote` confirmó `20261119000100` tanto local como remotamente.
- El usuario confirmó que las 11 tablas están visibles en el esquema `public`.

### 2026-11-19 — Carga del dataset sintético en Supabase
- Se ejecutó `npx supabase db push --include-seed --remote` y se confirmó el seed `supabase/seed/02-concesionarias-horarios-sinteticos.sql` sin errores.
- El usuario confirmó visualmente registros en `dealers`, `dealer_business_hours` y `availability_slots`; queda pendiente verificar los conteos exactos.
- Se acordó que `mazda-posventa` será exclusivamente el entorno de desarrollo/pruebas académicas. Al alcanzar una versión estable se creará un proyecto Supabase separado para producción/revisión docente.
- La etiqueta `production` que muestra la CLI corresponde al entorno que reporta Supabase para ese proyecto; no cambia la decisión de mantenerlo como base de pruebas ni implica que exista ya la futura base de producción.

### 2026-11-19 — Ajuste de modelo y catálogo territorial sintético
- Se acordó eliminar el sufijo `_demo` de todos los nombres de tablas; las tablas de clientes, vehículos y citas quedan como `customers`, `vehicles` y `appointments`.
- Se agregó `dealer_business_hours` para representar horarios semanales recurrentes por concesionaria.
- Se generó un script SQL con 96 concesionarias ficticias, tres por cada una de las 32 entidades federativas, con ciudades y zonas horarias asignadas.
- El script define lunes-viernes 09:00–18:00, sábado 09:00–14:00 y domingo cerrado; genera bloques de una hora con capacidad uno para los próximos 14 días, para servicios preventivos y correctivos.
- Todo el conjunto está identificado como sintético y no representa concesionarios, sucursales ni disponibilidad reales. El script aún no se ha ejecutado en Supabase.

### 2026-11-19 — Inicio de Fase 1: diseño funcional
- Se incorporaron como referencia las capturas del proceso de agendamiento de Mazda: tipo de servicio, año/modelo, placa, VIN, intervalo/paquete y monto; además de nombre, apellido, correo, teléfono, estado, distribuidor, medio de contacto, consentimiento de privacidad y términos, opción de promociones y solicitud de factura.
- Se acordaron tres capacidades funcionales para el prototipo: consulta de mantenimiento preventivo, prediagnóstico/clasificación de síntomas y gestión de citas.
- Se incorporaron dos APIs propias/simuladas al diseño: (1) disponibilidad de citas y (2) consulta del catálogo de mantenimiento preventivo por modelo, año y kilometraje/tiempo.
- Se tomó como fuente de referencia la página pública de Mazda Zapata Querétaro: https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento
- No se confirmó una API pública oficial de Mazda; el diseño propone un catálogo propio en Supabase alimentado con información pública verificada, con fuente y fecha de actualización.
- Se creó `docs/01-diseno-funcional.md` como borrador. Se documentaron límites de prototipo, datos de entrada, arquitectura propuesta, contratos conceptuales, controles y decisiones pendientes.
- Se acordó una política diferenciada de autorización: las citas preventivas podrán confirmarse automáticamente si los datos son válidos y existe disponibilidad; las solicitudes correctivas requieren verificación de refacciones y autorización expresa del asesor.
- Se definió el modelo inicial de estados: códigos internos en inglés y etiquetas visibles en español para cliente y asesor. Si las refacciones no están disponibles, la solicitud pasa a `parts_unavailable` y permanece abierta; si posteriormente están disponibles, pasa a `pending_approval` y solo después de la autorización del asesor puede llegar a `confirmed`.
- Se diseñó la vista interna del asesor: bandeja de solicitudes, detalle con datos y trazabilidad, acciones condicionadas por estado, observaciones obligatorias para marcar refacciones no disponibles o rechazar, y auditoría de identidad/fecha/acción.
- Se acordó utilizar Supabase Auth con usuario y contraseña para autenticar al asesor. Los roles/permisos y las políticas RLS se definirán en el diseño técnico. La clave `service_role` permanecerá exclusivamente en el servidor/n8n.
- Se estableció que la autorización debe ser explícita y que n8n debe revalidar la disponibilidad del horario antes de confirmar.
- Los síntomas críticos de seguridad generan una alerta prioritaria y requieren revisión humana, independientemente del tipo de mantenimiento.
- No se ha implementado ni probado ningún componente funcional de la Fase 1.

### 2026-11-18 — Cierre de Fase 0 y gobierno documental
- Se verificó la rama `docs/project-governance` y su sincronización con su rama remota (0 adelante / 0 atrás).
- Se validó `git status` limpio en el equipo local (macOS Intel x86_64).
- Se integró PR #1 a `main`; merge commit: `b081bcd`.
- Se conservaron los commits de gobierno documental: `AGENTS.md`, `docs/PROJECT_STATUS.md` y `.github/PULL_REQUEST_TEMPLATE.md`.
- Se estableció español como idioma oficial de documentación y comunicación del proyecto.

## Bloqueos y decisiones pendientes
- Definir mecanismo de autorización humana para mantenimiento correctivo (Slack u otra alternativa accesible).
- Definir criterios técnicos y validaciones para la confirmación automática de mantenimiento preventivo.
- Implementar y probar las transiciones de estados, incluyendo `parts_unavailable` → `pending_approval` → `confirmed`, con etiquetas visibles en español.
- Configurar Supabase Auth para acceso del asesor; definir roles, permisos, políticas RLS, campos de observación y retención de auditoría.
- Definir estados, responsables y transiciones del proceso de verificación de refacciones en mantenimiento correctivo.
- Validar el catálogo y los precios vigentes del distribuidor de referencia.
- Definir campos obligatorios por intención, contrato JSON definitivo y esquema/políticas de Supabase.
- Definir actualización/caducidad de precios y manejo de respuestas sin datos o ambiguas.


### 2026-11-19 — Diseño del modelo de datos Supabase (registro histórico)
- Se documentó el modelo lógico inicial en `docs/02-modelo-datos-supabase.md`.
- Se definieron entidades para distribuidores, perfiles de asesores vinculados a Supabase Auth, clientes y vehículos sintéticos, catálogo preventivo, solicitudes, horarios simulados, citas, eventos de autorización y errores.
- Se definieron relaciones, campos principales, estados y eventos válidos, restricciones, índices recomendados y controles de idempotencia/concurrencia.
- Se estableció como objetivo RLS con denegación por defecto, acceso de asesor limitado a su distribuidor y operaciones de cambio de estado/reserva exclusivamente por backend transaccional.
- Se aclaró que el documento es diseño, no implementación: no se ha creado proyecto/tablas en Supabase ni se han desplegado políticas RLS.


### 2026-11-19 — Seguridad inicial y pruebas RLS
- Se aplicó la migración `20261119000200_advisor_read_policies.sql`, registrada en Supabase junto con la migración inicial.
- Se confirmó el usuario sintético `asesor.demo@example.com`, perfil activo `advisor`, vinculado a la concesionaria ficticia `SYN-064`.
- Se verificó mediante SQL Editor que la consulta anónima a `dealers` devuelve cero filas.
- Se simularon rol `authenticated` y claims JWT del asesor en SQL Editor: 1 perfil, una concesionaria visible (`SYN-064`), cero otras concesionarias, 7 horarios y 200 espacios.
- Se verificó permiso SELECT para `authenticated` en diez tablas; `error_logs` permanece sin SELECT. Se verificó ausencia de INSERT, UPDATE y DELETE en seis tablas críticas.
- Las pruebas del asesor son simulaciones de claims dentro de SQL Editor; la validación con sesión real de Supabase Auth desde la aplicación sigue pendiente.
- Se documentaron controles y resultados en `docs/03-seguridad-supabase.md`, `docs/testing/rls-test-cases.md` y `docs/testing/rls-test-results.md`.
- Se agregó `evidence/supabase/README.md` como inventario de capturas pendientes; no se han fabricado ni adjuntado capturas.
- Se agregó `supabase/migrations/20261119000300_authenticated_read_grants.sql` para versionar los GRANT SELECT ejecutados inicialmente desde SQL Editor. La migración aún no se ha aplicado remotamente.

### 2026-11-19 — Preparación de pruebas de aislamiento entre dos asesores (`SYN-064` vs `SYN-065`)
- Se auditó el esquema, las 3 migraciones existentes (`001`, `002`, `003`), `supabase/config.toml` y el seed sintético (`SYN-064` y `SYN-065` confirmadas con `is_active = true`).
- Se creó la migración `supabase/migrations/20261120000400_minimum_table_privileges.sql` para revocar `ALL` de `PUBLIC`, `anon` y `authenticated` en las 11 tablas, conceder `SELECT` a `authenticated` en las 10 tablas autorizadas (manteniendo `error_logs` sin `SELECT`) y conservar `GRANT SELECT` a `anon` únicamente sobre `public.dealers` como excepción controlada para mantener `SEC-RLS-001` como prueba real de filtrado RLS (`0` filas visibles). Pendiente de aplicar localmente/remotamente y validar con `npx supabase test db`.
- Se creó la suite pgTAP local `supabase/tests/database/rls_advisor_isolation.test.sql` (48 aserciones dentro de `BEGIN ... ROLLBACK;`): prueba de filtrado RLS para `anon` en `dealers` (`0` filas) y bloqueo por privilegio SQL (`42501`) en `advisor_profiles` y `service_requests`, aislamiento simétrico `SYN-064` vs `SYN-065` en las 10 tablas con lectura y bloqueo de `error_logs`, inspección de `pg_policies` y de privilegios SQL de escritura (`has_table_privilege`) sobre las 11 tablas, más 11 `throws_ok()` con operaciones seleccionadas en un subconjunto de tablas (los errores `42501` demuestran falta de privilegios SQL, no evaluación de políticas RLS de escritura), con selección determinista del espacio `preventive` 2026-12-01 09:00–10:00; pendiente de ejecutar con `npx supabase test db` en un entorno con Docker activo.
- Se creó el script manual `supabase/scripts/link_advisor_syn065.sql` para vincular un segundo usuario real de Supabase Auth a `SYN-065` validando existencia y evitando duplicados.
- Se creó la aplicación HTML local `tests/manual-auth-isolation/index.html` (y su guía `tests/manual-auth-isolation/README.md`) con validación estricta de claves públicas (`sb_publishable_*` / JWT `anon`), renderizado DOM seguro sin `innerHTML` y dos clientes `@supabase/supabase-js` independientes en memoria. Verifica lecturas con sesiones reales sobre `advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests` y bloqueo de `error_logs`; la ejecución de `INSERT`, `UPDATE` y `DELETE` está deshabilitada para eliminar riesgo de persistencia en Supabase remoto y se cubre únicamente en `pgTAP` local con `ROLLBACK`.
- Se documentó el procedimiento y la matriz diferenciada en `docs/testing/rls-advisor-isolation.md`, `docs/testing/README.md` y `evidence/supabase/README.md`.
- Se ejecutó la prueba manual con sesiones reales de Supabase Auth en `tests/manual-auth-isolation/index.html` para `asesor.demo@example.com` (`SYN-064`) y `asesor.demo2@example.com` (`SYN-065`): aislamiento completo aprobado en las 6 tablas consultadas (`advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests` y rechazo `403` / `42501` en `error_logs`), con evidencia guardada en `evidence/supabase/fig-10-auth-real-session-isolation.png` (`SEC-AUTH-001`, `SEC-RLS-005`).
- Pendiente de ejecutar/validar: correr `npx supabase test db` localmente (`SEC-PGTAP-001` y `SEC-PERM-003`) tras aplicar la migración `20261120000400_minimum_table_privileges.sql`, y sincronizar migraciones pendientes (`003` y `004`) si corresponde.


### 2026-11-20 — Cierre de pruebas de aislamiento Supabase (fase local/remota diferenciada)
- Se confirmó que las migraciones 001, 002 y 003 están aplicadas en Supabase remoto; la evidencia de sincronización se conserva en `evidence/supabase/fig-09-migration-003-applied.png`.
- Se creó el segundo usuario sintético de Supabase Auth `asesor.demo2@example.com` y se vinculó a la concesionaria ficticia `SYN-065`; el primer asesor permanece vinculado a `SYN-064`.
- Se ejecutó la aplicación HTML local con dos clientes independientes de Supabase Auth. Ambos asesores solo consultaron su propia concesionaria, un perfil, 7 horarios y 200 espacios; `error_logs` fue rechazado en ambas sesiones con HTTP 403 / código `42501`. La evidencia es `evidence/supabase/fig-10-auth-real-session-isolation.png`.
- Se ejecutó `npx supabase db reset` local, que aplicó las migraciones 001–004 y el seed sintético; después `npx supabase test db` terminó con 48/48 pruebas aprobadas.
- La migración 004 revoca privilegios amplios y deja permisos mínimos en las 11 tablas. Su aplicación en Supabase remoto sigue pendiente y no se afirma como desplegada.
- Las pruebas de escritura de pgTAP son locales, dentro de transacciones con rollback, y demuestran denegación por privilegios SQL (`42501`); no sustituyen una prueba vía API remota. El HTML manual mantiene las escrituras deshabilitadas.
- Se corrigió `supabase/scripts/link_advisor_syn065.sql` para conservar el UUID placeholder y evitar que la plantilla del repositorio guarde un identificador de una cuenta de prueba.
- Se actualizaron los documentos de seguridad, resultados, procedimiento de aislamiento e inventario de evidencias para reflejar el estado real y separar resultados remotos, sesiones reales y suite local.


### 2026-11-20 — Actualización de estado tras migración 004 y QA remota
- Se confirmó que `npx supabase db push --remote` aplicó `20261120000400_minimum_table_privileges.sql`; `npx supabase migration list --remote` mostró las migraciones 001–004 sincronizadas.
- La inspección remota de `has_table_privilege` confirmó SELECT de `anon` únicamente en `dealers`, SELECT de `authenticated` en las 10 tablas autorizadas, ausencia de SELECT en `error_logs` y ausencia de INSERT/UPDATE/DELETE para `anon` y `authenticated` en las 11 tablas.
- La suite automatizada `tests/qa/run_qa_isolation.mjs` se ejecutó contra Supabase remoto en modo solo lectura: 15 PASS, 0 FAIL y 3 BLOCKED. Las pruebas bloqueadas corresponden a operaciones de escritura omitidas por `QA_READ_ONLY=true`; no son fallos ni pruebas remotas exitosas de denegación.
- Las dos sesiones reales de asesor autenticado confirmaron el acceso al perfil y a la concesionaria propia, y las consultas cruzadas entre SYN-064 y SYN-065 no devolvieron filas. `error_logs` fue rechazado con HTTP 403 / SQLSTATE `42501`.
- Las tablas operativas consultadas por la suite remota no contenían registros. Por tanto, no se afirma que QA remota haya demostrado aislamiento de registros existentes en esas tablas. La suite pgTAP local 48/48 incluye registros sintéticos de prueba y validaciones transaccionales con rollback.
- No se ejecutaron escrituras, migraciones, seeds ni resets contra Supabase remoto durante la suite QA. No se versionaron secretos; `.env.qa.local` permanece excluido por `.gitignore`.
