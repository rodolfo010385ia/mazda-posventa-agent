# Auditoría Integral de Rama y Preparación de Pull Request (`TAREA 8.7.23`)

- **Fecha de auditoría:** 2026-11-23
- **Repositorio:** `mazda-posventa-agent`
- **Rama de trabajo:** `feat/n8n-request-persistence`
- **HEAD analizado:** `e54e607c9a6ee05a741bf80334277f8fe486a999`
- **Referencia de `main` analizada:** `main` y `origin/main` locales en `917f45c07c70bb25dd461bb8d0425b0d0f828b8` *(sin `git fetch` remoto autorizado en esta auditoría)*
- **Base común (`git merge-base main HEAD`):** `917f45c07c70bb25dd461bb8d0425b0d0f828b8`
- **Divergencia:** `28` commits exclusivos en `feat/n8n-request-persistence`, `0` commits exclusivos en `main` (`AHEAD=28`, `BEHIND=0`).

---

## 1. Resumen de diferencias Git (`main...HEAD`)

- **Totales:** `68` archivos cambiados (`55` agregados, `13` modificados, `0` eliminados; `+13510 / -114` líneas).
- **Áreas principales:**
  - Migraciones aditivas `005`–`010` (`supabase/migrations/`) y suite `pgTAP` (`supabase/tests/database/`).
  - Panel Asesor v1 (`frontend/`), servidor/proxy local (`scripts/dev_panel_server.py`) y mitigación `B-03` (cabeceras HTTP + sesión en memoria JS + `sessionEpoch` + pruebas `tests/qa/test_frontend_session.mjs`).
  - Workflows n8n sanitizados (`n8n/workflows/`), mock SMTP QA (`tests/qa/smtp_qa_mock.py`, `python/test_smtp_qa_mock.py`) y contratos/prompts/reglas (`python/`, `n8n/schemas/`, `n8n/prompts/`).
  - Documentación técnica, evidencias QA y bitácora (`docs/`).
- **Archivos sensibles / temporales:** `0` archivos `.env` reales rastreados (`.gitignore` excluye `.env`, `.env.*`, `*.pem`, `*.key`, `.n8n/`, `supabase/.temp/`). Solo están versionadas las plantillas `.env.qa.example` y `.env.local-advisor.example`.

---

## 2. Resultados funcionales y límites de arquitectura

| Componente | Estado | Límites verificados |
|---|---|---|
| **Orquestador + Reglas (`Orchestrator DEV`, `python/`)** | Implementado y probado en simulación (`13/13` manual + `test_assistant_core.py`) | Gemini no decide permisos, aprobaciones ni destinatarios. |
| **Persistencia (`create_service_request` `007`, `Persistence DEV`)** | Implementado y probado localmente (`pgTAP` + `8/8` + `exec 102`) | Idempotente por `idempotency_key`; relación temporal persona–vehículo (`005`/`006`). |
| **Aprobación Humana (`process_advisor_decision` `009`, Workflow `02`)** | Implementado y probado en E2E controlado (`8.6.10`: `11/11 PASS`) y `pgTAP` | Slack no es autoridad; confirmación exige `approved` + validación backend. Workflows actualmente `active: false`. |
| **Panel Asesor v1 + Proxy (`frontend/`, `dev_panel_server.py`)** | Implementado y probado en Chrome + `test_dev_panel_server.py` + `test_frontend_session.mjs` | JWT individual en memoria JS (`idle timeout` 15 min, `F5` vuelve a login), RLS activa, `0` `service_role`. |
| **Notificaciones (`notification_events` `010`, Workflow `03`, Mock SMTP QA)** | Implementado y probado en local (`pgTAP`, concurrencia 2 sesiones, Mailpit, Mock SMTP) | Desacoplado: fallos de notificación nunca revierten `confirmed`. Scheduler automático pendiente. |

---

## 3. Auditoría de Supabase (`001`–`010`)

- **Secuencia de migraciones:** `20261119000100` a `20261123001000` (`10` archivos consecutivos). Validada en instalación limpia local mediante `npx supabase db reset --local` y `npx supabase test db --local`.
- **Seguridad y permisos:**
  - `RLS` habilitada y aislamiento por `current_advisor_dealer_id()` probado en `rls_advisor_isolation.test.sql` y `notification_events_rpc.test.sql`.
  - RPCs `create_service_request` (`007`), `process_advisor_decision` (`009`), `enqueue_confirmation_notification`, `claim_notification_for_processing` y `record_notification_result` (`010`) son `SECURITY DEFINER` con `SET search_path = ''` y `GRANT EXECUTE` restringido (`service_role` o `authenticated` según contrato; nunca `anon`).
- **Riesgo de despliegue:** las migraciones `005`–`010` están aplicadas y probadas **únicamente en Supabase local**; en Supabase remoto solo constan `001`–`004`.

---

## 4. Auditoría de workflows n8n

- Estado verificado con `search_workflows`: los `6` workflows del proyecto (`0Vb7ADxHr6UglI59`, `DpTKZWpjuEOapw1u`, `ebP8p6MfX7NmVlef`, `SHoMcRAQzd7H16ZX`, `PVCgj6vdNUmyMg17`, `YuVjxuZLtAF6CD1r`) permanecen **`active: false`**.
- **Inconsistencia detectada y corregida (`H-AUD-01`, Severidad ALTO → `RESOLVED` en `TAREA 8.7.24`):** `python/test_assistant_core.py::test_workflows_importables_y_sin_secretos` fallaba porque `mazda-posventa-notification-processing-dev-sanitized.json` y `mazda-posventa-smtp-mock-qa-dev-sanitized.json` incluían bloques `"credentials": { ... "id": "__LOCAL_CREDENTIAL__" }`. Se retiraron exclusivamente esos bloques `"credentials"` manteniendo intactos nodos (`16` y `9`), IDs, conexiones, parámetros y `active: false`.

---

## 5. Auditoría de seguridad del Panel Asesor (`SEC-01` a `SEC-12`)

- **Aprobados (`PASS`):** `SEC-01` (login), `SEC-02` (`F5` regresa a login), `SEC-03` (expiración en unitario), `SEC-04` (reautenticación manual Alt. B), `SEC-05` (logout), `SEC-06` (`403` tras logout), `SEC-07` (aislamiento RLS `SYN-064`/`SYN-065`), `SEC-11` (`0` `service_role` en navegador), `SEC-12` (`0` tokens en logs).
- **Bloqueados / No ejecutados (conservados fielmente):**
  - `SEC-08`: **BLOCKED** (requiere activar temporalmente `Workflow 02` `SHoMcRAQzd7H16ZX`).
  - `SEC-09`: **BLOCKED parcialmente** (bloqueo cliente y proxy `401` probados; falta corrida en vivo contra `Workflow 02` activo).
  - `SEC-10`: **NOT RUN** (protección CSRF de BFF; no aplica a la arquitectura actual sin BFF).

---

## 6. Pruebas de regresión ejecutadas en esta auditoría

| Suite | Resultado | Detalle |
|---|---|---|
| `node --test tests/qa/test_frontend_session.mjs` | **PASS (`9/9`)** | Incluye prueba #15 de carrera `sessionEpoch` (`270 ms`) |
| `python3 -m unittest discover -s python -p "test_*.py"` | **PASS (`43/43`)** | Tras corregir `H-AUD-01`, `test_workflows_importables_y_sin_secretos` y toda la suite Python pasan en verde (`2.675 s`) |
| `npx supabase test db --local` | **PASS (`6/6` archivos, `173/173` pruebas)** | Incluye RLS, relaciones vehículo–cliente, `007`, `009` y `010` |

---

## 7. Auditoría de secretos y documentación académica

- **Secretos:** `0` API keys reales, `0` JWT reales, `0` contraseñas reales y `0` `service_role` en el diff `main...HEAD`.
- **Documentación académica:** el repositorio contiene caso de negocio, arquitectura, flujo funcional, roles de agentes, aprobación humana, evidencias (`docs/evidencias/`), evolución V1→V2, riesgos/controles y análisis crítico; quedan pendientes métricas de uso en producción real (por tratarse de prototipo académico local con datos sintéticos).

---

## 8. Matriz de hallazgos y dictamen

| ID | Hallazgo | Severidad | Componente | Evidencia | Impacto | Recomendación |
|---|---|---|---|---|---|---|
| `H-AUD-01` | Bloques `"credentials"` placeholder en exports `8.7.10` y `8.7.13` | **ALTO (`RESOLVED`)** | `mazda-posventa-notification-processing-dev-sanitized.json`, `mazda-posventa-smtp-mock-qa-dev-sanitized.json` | `43/43 PASS` en `unittest discover` tras retirar `"credentials"` | Resuelto: suite Python en verde manteniendo importabilidad sin credenciales | Mantener convención de exports sin bloque `"credentials"` |
| `H-AUD-02` | `SEC-08` y parte en vivo de `SEC-09` bloqueados por `Workflow 02` inactivo | **MEDIO** *(autorización)* | `SHoMcRAQzd7H16ZX`, `docs/evidencias/security-e2e/README.md` | `Workflow 02` `active: false` | Decisión post-`B-03` validada en E2E previo (`8.6.10`) y unitarias, no reejecutada tras `8.7.19` | Aceptar explícitamente o ejecutar ventana QA con `Workflow 02` activo antes de merge |
| `H-AUD-03` | Migraciones `005`–`010` validadas solo en Supabase local | **MEDIO** *(autorización)* | `supabase/migrations/` | `PROJECT_STATUS.md`, `NEXT_TASK.md` | Entorno remoto sigue en `001`–`004` hasta autorización | Mantener alcance local documentado o autorizar despliegue remoto posterior |
| `H-AUD-04` | Espacios finales en `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md` | **BAJO** | `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md:L3-4` | `git diff --check main...HEAD` | Solo estilo Markdown | Limpiar al corregir `H-AUD-01` |

### Dictamen de preparación
**`READY WITH CONDITIONS` (condición técnica `H-AUD-01` resuelta; suites `43/43`, `9/9`, `11/11` y `173/173` en verde)**

**Condiciones de autorización restantes (no técnicas de código):**
1. Confirmar aceptación de `SEC-08`/`SEC-09` pendientes de ventana QA con `Workflow 02` activo (`H-AUD-02`) y migraciones `005`–`010` únicamente locales frente a `001`–`004` en remoto (`H-AUD-03`).
2. Limpiar opcionalmente los 2 espacios finales en `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md` (`H-AUD-04`, **BAJO**).
