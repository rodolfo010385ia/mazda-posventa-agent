
# Estado del proyecto

> Bitácora operativa compartida para el usuario, ChatGPT y Google Antigravity. Actualizar al cerrar cada tarea relevante. Distinguir siempre entre actividades planeadas, implementadas y comprobadas.

## Identificación

- Proyecto: Asistente IA para Posventa Mazda (prototipo académico).
- Repositorio: https://github.com/rodolfo010385ia/mazda-posventa-agent
- Entorno del usuario: macOS Intel (x86_64).
- IDE/agente de desarrollo: Google Antigravity.
- Tutoría y revisión: ChatGPT.
- Última actualización: 2026-11-20.
- Rama de trabajo actual: `chore/qa-env-bootstrap`.

## Fase actual

**Fase 1 — Diseño funcional y arquitectura.**

Estado: en progreso.

Se cuenta con diseño funcional, modelo de datos, migraciones `001`–`004` aplicadas en Supabase remoto, seed sintético, aislamiento de lectura verificado mediante dos sesiones reales de Supabase Auth, pruebas locales pgTAP y una suite automatizada de QA remoto de solo lectura.

Resultados comprobados:

- Migraciones `001`–`004` sincronizadas entre el repositorio y Supabase remoto.
- Suite pgTAP local: 48/48 aserciones aprobadas.
- Suite QA remota: 15 PASS, 0 FAIL y 3 BLOCKED.
- Aislamiento de lectura validado para dos asesores de concesionarias sintéticas diferentes.
- Pruebas remotas de escritura no ejecutadas por la política de seguridad `QA_READ_ONLY=true`.

Todavía no se han implementado ni probado los workflows funcionales de n8n, las APIs de negocio, el chatbot ni el proceso completo de reservas.

## Arquitectura propuesta

| Componente | Decisión / estado |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| IA | Gemini mediante Google AI Studio, plan gratuito |
| API 1 | Consulta simulada de disponibilidad de citas |
| API 2 | Consulta del catálogo de mantenimiento preventivo |
| Aprobación humana | Vista web interna del asesor |
| Autenticación | Supabase Auth |
| Notificaciones | Correo electrónico; Slack como posible canal auxiliar |
| Persistencia | Supabase |
| Auxiliares | Python; Apps Script solo si se justifica |
| Versionamiento | Git + GitHub, ramas por funcionalidad y Pull Requests |

## Alcance y restricciones vigentes

- Prototipo académico, sin integración oficial con Mazda ni con sistemas productivos.
- Utilizar únicamente datos sintéticos.
- No emitir diagnósticos mecánicos definitivos.
- Escalar síntomas críticos a una persona.
- Mantenimiento preventivo: permitir confirmación automática únicamente cuando los datos sean válidos y exista disponibilidad confirmada.
- Mantenimiento correctivo: utilizar estados internos controlados y mostrar etiquetas en español al cliente y al asesor.
- Si no hay refacciones, mantener la solicitud abierta en `parts_unavailable`.
- Si posteriormente hay refacciones, pasar a `pending_approval` y exigir autorización expresa antes de confirmar.
- Los síntomas críticos de seguridad generan una alerta prioritaria y requieren revisión humana.
- No subir secretos ni credenciales al repositorio.
- Los precios y condiciones del catálogo deben incluir fuente y fecha de consulta; estarán sujetos a confirmación del distribuidor.
- Las cifras económicas del caso de negocio son referencias o supuestos por validar, no resultados medidos por el prototipo.
- Gemini puede proponer una intención, pero n8n debe validar las intenciones permitidas y controlar las operaciones. El modelo no debe seleccionar libremente endpoints ni ejecutar acciones arbitrarias.

## Hechos comprobados en GitHub

- [x] El repositorio remoto está disponible en la URL indicada.
- [x] Existe la rama `main`.
- [x] README documenta arquitectura, alcance y estructura.
- [x] Existe `.gitignore` con exclusiones para secretos y archivos locales.
- [x] Existe `docs/ROADMAP.md`.
- [x] Existe `docs/DECISIONES_TECNICAS.md`.
- [x] PR #1 de gobierno documental fue integrado a `main` mediante merge commit `b081bcd`.
- [x] Se creó la rama `docs/phase-1-functional-design`.
- [x] Se incorporó el diseño funcional inicial.
- [x] PR #2 de documentación de seguridad y pruebas de Supabase fue integrada a `main`.
- [x] Se creó la rama `chore/qa-env-bootstrap` para automatizar y documentar la validación de aislamiento.
- [x] Se implementó una suite automatizada de QA remoto de solo lectura.
- [ ] Integrar PR #3 después de resolver y validar la sincronización local con `main`.

## Entorno Supabase

- Proyecto de desarrollo y pruebas: `mazda-posventa`.
- Project ref: `kvhhrtvvtsiczdikdyqw`.
- Región: `us-east-2` (Ohio, EE. UU.).
- CLI local: Supabase CLI 3.2.0.
- El proyecto remoto está vinculado mediante Supabase CLI.
- Aunque la CLI muestra la etiqueta `production`, este proyecto se reserva para desarrollo y pruebas académicas con datos sintéticos. No representa un entorno productivo de Mazda.
- Se prevé crear un proyecto Supabase separado para la versión estable que se compartirá con los docentes.
- Se cargó un dataset sintético de 96 concesionarias, tres por cada una de las 32 entidades federativas.
- El seed incluye horarios semanales y espacios simulados de una hora para los siguientes 14 días.
- Horarios sintéticos: lunes a viernes 09:00–18:00, sábado 09:00–14:00 y domingo cerrado.
- Se crearon dos usuarios sintéticos de Supabase Auth con perfil activo `advisor`: `asesor.demo@example.com` (SYN-064) y `asesor.demo2@example.com` (SYN-065).
- No conectar datos reales de clientes, vehículos ni concesionarias.

### Migraciones aplicadas

| Migración | Propósito | Estado |
|---|---|---|
| `20261119000100_initial_schema.sql` | Crear las 11 tablas iniciales, relaciones, restricciones, índices y RLS | Aplicada remotamente |
| `20261119000200_advisor_read_policies.sql` | Definir políticas de lectura aisladas por concesionaria | Aplicada remotamente |
| `20261119000300_authenticated_read_grants.sql` | Conceder permisos SELECT necesarios a usuarios autenticados | Aplicada remotamente |
| `20261120000400_minimum_table_privileges.sql` | Revocar privilegios amplios y establecer permisos mínimos | Aplicada remotamente |

La lista de migraciones de Supabase confirmó la sincronía de las migraciones `001` a `004`.

### Modelo de permisos y aislamiento

- El esquema contiene 11 tablas: `dealers`, `advisor_profiles`, `customers`, `vehicles`, `maintenance_catalog`, `service_requests`, `dealer_business_hours`, `availability_slots`, `appointments`, `approval_events` y `error_logs`.
- RLS está habilitado en las 11 tablas.
- La función `current_advisor_dealer_id()` permite identificar la concesionaria asociada al asesor autenticado.
- Las políticas de lectura limitan los registros visibles a la concesionaria correspondiente.
- `authenticated` tiene permiso SELECT en las 10 tablas autorizadas.
- `error_logs` permanece sin permiso SELECT para `authenticated`.
- `anon` conserva SELECT únicamente sobre `dealers`, como excepción controlada para comprobar el filtrado RLS.
- Las operaciones INSERT, UPDATE y DELETE están revocadas para `anon` y `authenticated` en las 11 tablas.
- Las operaciones de escritura del negocio deberán ejecutarse mediante backend controlado, con validaciones y autorización.

### Pruebas comprobadas

**Pruebas locales pgTAP**

- Se ejecutó `npx supabase db reset` en el entorno local.
- Se aplicaron las migraciones `001`–`004` y el seed sintético.
- Se ejecutó `npx supabase test db`.
- Resultado: 48/48 aserciones aprobadas.
- Las pruebas de denegación de escritura se ejecutaron dentro de transacciones con `ROLLBACK`.
- Los errores `42501` comprueban denegación por privilegios SQL; no deben confundirse con una prueba de políticas RLS de escritura.

**Pruebas remotas con sesiones reales**

- Se utilizaron dos sesiones independientes de Supabase Auth.
- Asesor `SYN-064`: acceso limitado a su propia concesionaria.
- Asesor `SYN-065`: acceso limitado a su propia concesionaria.
- Se comprobó el aislamiento cruzado entre ambas concesionarias.
- Se comprobó el rechazo de acceso a `error_logs` con HTTP 403 / SQLSTATE `42501`.
- Evidencia guardada en `evidence/supabase/fig-10-auth-real-session-isolation.png`.

**Suite automatizada QA remota**

- Script: `tests/qa/run_qa_isolation.mjs`.
- Configuración local: `.env.qa.local`, excluida del repositorio.
- Variable de seguridad: `QA_READ_ONLY=true`.
- Resultado: 15 PASS, 0 FAIL y 3 BLOCKED.
- Reportes: `evidence/qa/qa-isolation-report.md` y `evidence/qa/qa-isolation-report.json`.
- Se comprobó que `anon` ve cero filas en `dealers` y recibe rechazo `401 / 42501` en las 10 tablas protegidas.
- Se comprobó que los asesores consultan únicamente su propia concesionaria.
- Se comprobó el rechazo de acceso a `error_logs`.
- Las pruebas de escritura remota `QA-ANON-003`, `QA-064-006` y `QA-065-006` quedaron BLOCKED porque la suite opera en modo de solo lectura.
- Varias tablas operativas no contienen registros de prueba; una respuesta vacía no demuestra por sí sola el aislamiento de registros existentes.
- No se ejecutaron escrituras, migraciones, seeds ni resets en Supabase remoto durante la suite QA.

## Evidencias de Supabase y QA

- Las capturas de pruebas de Supabase se encuentran en `evidence/supabase/`.
- La evidencia de aislamiento con sesiones reales se encuentra en `evidence/supabase/fig-10-auth-real-session-isolation.png`.
- Los reportes de QA se encuentran en `evidence/qa/`.
- No fabricar capturas ni presentar pruebas planeadas como pruebas ejecutadas.
- Mantener diferenciadas las evidencias locales, remotas y las realizadas mediante sesiones reales.

## Desarrollo funcional

### Elementos implementados o documentados

- [x] Diseño lógico de tablas y relaciones documentado en `docs/02-modelo-datos-supabase.md`.
- [x] Diseño funcional inicial documentado en `docs/01-diseno-funcional.md`.
- [x] Dataset SQL sintético de 96 concesionarias.
- [x] Migración inicial con las 11 tablas.
- [x] Migraciones de políticas RLS y privilegios mínimos.
- [x] Supabase Auth configurado con dos asesores sintéticos.
- [x] Pruebas de aislamiento con sesiones reales.
- [x] Suite pgTAP local: 48/48.
- [x] Suite automatizada QA remota: 15 PASS, 0 FAIL, 3 BLOCKED.
- [x] Documentación de seguridad y casos de prueba RLS.
- [x] Evidencias iniciales de Supabase y QA.

### Elementos pendientes

- [ ] Revisar y cerrar el diseño funcional.
- [ ] Confirmar si el catálogo inicial se limitará a Mazda Zapata Querétaro.
- [ ] Validar manualmente intervalos, actividades y precios publicados en la fuente Mazda.
- [ ] Definir contrato JSON definitivo para las dos APIs y los canales.
- [ ] Definir campos obligatorios por intención y validaciones de entrada.
- [ ] Implementar el modelo de estados y validar sus transiciones.
- [ ] Cargar y validar el catálogo de mantenimiento preventivo.
- [ ] Implementar API de disponibilidad simulada.
- [ ] Implementar API de consulta de mantenimiento.
- [ ] Implementar portal web funcional.
- [ ] Implementar bot de Telegram.
- [ ] Implementar workflows n8n.
- [ ] Integrar y probar Gemini.
- [ ] Implementar vista interna del asesor.
- [ ] Implementar verificación de refacciones y autorización humana.
- [ ] Implementar auditoría de acciones del asesor.
- [ ] Probar aprobación humana de extremo a extremo.
- [ ] Definir mecanismo seguro para pruebas remotas de escritura, sin afectar datos de QA.
- [ ] Preparar matriz funcional V1/V2 y sus evidencias.
- [ ] Implementar pruebas de los escenarios normales, ambiguos, fuera de alcance, prompt injection, error de API y entrada malformada.
- [ ] Implementar manejo de errores, reintentos, fallback y registro de eventos.
- [ ] Medir indicadores del prototipo y documentar resultados reales.

## Siguiente tarea

Resolver la sincronización local de `chore/qa-env-bootstrap` con `origin/main`, validar el contenido de `docs/PROJECT_STATUS.md` y continuar con la suite QA.

Después de integrar los cambios de documentación, continuar con el diseño de contratos JSON y las operaciones transaccionales de negocio y reservas.

No integrar PR #3 hasta que el conflicto local esté resuelto, los cambios estén revisados y el usuario autorice la integración.

## Registro de actividad

> Las entradas históricas conservan el estado reportado en el momento de cada actividad. Si alguna afirmación histórica difiere del estado actual, prevalece la información de las secciones superiores.

### 2026-11-20 — QA automatizada de aislamiento Supabase

- Se implementó `tests/qa/run_qa_isolation.mjs` utilizando `fetch` nativo de Node.js.
- Se ejecutaron sesiones independientes para `anon`, asesor SYN-064 y asesor SYN-065.
- La configuración se carga desde `.env.qa.local` sin imprimir secretos.
- Resultado: 15 PASS, 0 FAIL y 3 BLOCKED.
- Las pruebas de escritura remota permanecieron bloqueadas por `QA_READ_ONLY=true`.
- Se generaron reportes Markdown y JSON en `evidence/qa/`.

### 2026-11-20 — Cierre de pruebas de aislamiento Supabase

- Se confirmó la aplicación remota de las migraciones `001` a `004`.
- Se creó el segundo usuario sintético de Supabase Auth y se vinculó a SYN-065.
- Se ejecutó la aplicación HTML local con dos sesiones independientes.
- Ambos asesores consultaron únicamente su concesionaria.
- `error_logs` fue rechazado con HTTP 403 / código `42501`.
- Se ejecutó la suite pgTAP local con 48/48 pruebas aprobadas.
- Se conservaron las evidencias en `evidence/supabase/`.

### 2026-11-19 — Seguridad inicial y pruebas RLS

- Se aplicó la migración `20261119000200_advisor_read_policies.sql`.
- Se verificó el usuario sintético `asesor.demo@example.com`, vinculado a SYN-064.
- Se verificó que la consulta anónima a `dealers` devuelve cero filas.
- Se probaron claims simuladas de asesor en SQL Editor.
- Se documentaron controles y resultados en `docs/03-seguridad-supabase.md`, `docs/testing/rls-test-cases.md` y `docs/testing/rls-test-results.md`.

### 2026-11-19 — Diseño del modelo de datos Supabase

- Se documentó el modelo lógico inicial en `docs/02-modelo-datos-supabase.md`.
- Se definieron entidades para concesionarias, asesores, clientes, vehículos, catálogo, solicitudes, horarios, citas, autorizaciones y errores.
- Se definieron relaciones, estados, restricciones, índices y controles de idempotencia y concurrencia.
- Se estableció como objetivo RLS con denegación por defecto y acceso del asesor limitado a su concesionaria.

### 2026-11-19 — Carga del dataset sintético

- Se ejecutó el seed `supabase/seed/02-concesionarias-horarios-sinteticos.sql`.
- Se generaron 96 concesionarias ficticias, tres por cada entidad federativa.
- Se definieron horarios semanales y espacios de una hora para los siguientes 14 días.
- Todo el conjunto es sintético y no representa concesionarios ni disponibilidad reales.

### 2026-11-19 — Inicio de Fase 1: diseño funcional

- Se incorporaron como referencia las capturas del proceso de agendamiento de Mazda.
- Se definieron tres capacidades funcionales: consulta de mantenimiento preventivo, prediagnóstico orientativo y gestión de citas.
- Se propusieron dos APIs propias/simuladas: disponibilidad de citas y catálogo de mantenimiento preventivo.
- Se tomó como referencia la página pública de Mazda Zapata Querétaro:
  https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento
- No se confirmó una API pública oficial de Mazda.
- Se acordó que el catálogo propio en Supabase tendrá fuente y fecha de actualización.
- Se definió que las solicitudes correctivas requieren verificación de refacciones y autorización expresa del asesor.
- Se estableció que los síntomas críticos requieren atención humana prioritaria.
- Se diseñó una vista interna del asesor con bandeja de solicitudes, detalle, acciones condicionadas por estado y auditoría.

### 2026-11-18 — Cierre de Fase 0 y gobierno documental

- Se verificó la rama `docs/project-governance`.
- Se validó el árbol de trabajo local limpio.
- Se integró PR #1 a `main`; merge commit `b081bcd`.
- Se conservaron los documentos de gobierno del proyecto.
- Se estableció el español como idioma oficial de documentación y comunicación.

## Bloqueos y decisiones pendientes

- Definir mecanismo definitivo de notificación y autorización humana.
- Definir criterios técnicos para confirmar automáticamente mantenimiento preventivo.
- Implementar y probar las transiciones de estados, incluyendo `parts_unavailable` → `pending_approval` → `confirmed`.
- Implementar auditoría de acciones y observaciones del asesor.
- Validar catálogo y precios vigentes del distribuidor de referencia.
- Definir contratos JSON definitivos y políticas de validación.
- Definir caducidad de precios y manejo de respuestas ambiguas o sin datos.
- Diseñar pruebas controladas de escritura remota antes de habilitarlas.
- Completar la sincronización de la rama de QA y revisar PR #3.
