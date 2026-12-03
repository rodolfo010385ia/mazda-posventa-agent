# Relevo de Claude — cierre del 2026-12-01/02

Para: Codex, Antigravity y cualquier colaborador. Lee primero la sección 1: hay cambios que rompen scripts y pruebas viejas.

- **Repositorio:** `main` en `b04078e` (PR #19) más este PR de cierre (`fix/cierre-pendientes-relevo`).
- **Ambientes:** solo se tocó **DEV**. `TEST` y `PROD` no se tocaron.
- **Datos:** 100 % sintéticos, salvo una reserva de prueba que el usuario creó con su correo (sección 5).

## 1. Acciones obligatorias antes de seguir trabajando

1. **Actualiza tu copia:** `git pull` de `main` en la carpeta de Documents. Hoy se integraron los PR #11 a #19.
2. **La API de borradores cambió su contrato.** `POST /api/v1/requests/draft` exige la lista completa de `api/booking_requirements.py`:
   - nombre (no genérico: «Cliente», «Cliente web», «Por confirmar») y apellido;
   - teléfono de 10–15 dígitos y correo válido;
   - modelo, **año** (ya no hay 2024 por defecto), **kilometraje** y **VIN de 17 caracteres**;
   - distribuidor, servicio (código o tipo) y aviso de privacidad;
   - descripción, si el servicio es `SRV-CORR-OTRO`.

   Si falta algo responde `422 MISSING_REQUIRED_FIELDS` con la lista en español. Cualquier script o prueba que cree borradores con datos parciales fallará. Usa correos `@example.invalid` (el SMTP los omite) y VIN sintéticos únicos, por ejemplo `SYNPY` + 12 caracteres.
3. **No corras versiones viejas de `pytest tests/api`.** La prueba `test_03_register_telegram_webhook…` anterior tomaba el token real de `secrets/deploy.dev.env` y llamaba `setWebhook` con `https://example.invalid`. Cada corrida dejaba al bot DEV sin webhook: era la causa de los «webhook vacío» del 30-nov y del 1-dic. Ya está corregida y el script rechaza dominios reservados. Si el bot deja de responder, revisa `getWebhookInfo` y registra con `.venv/bin/python scripts/register_telegram_webhook.py` (configuración DEV).
4. **No importes workflows de n8n desde otra carpeta.** El Adapter (`EH7RKv0Dpm5sCN78`) y el IA_agentTools (`QbN7I1c8NVP63122`) vivos en DEV son iguales a `main`. Para cambiarlos:
   - parte de `n8n/workflows/*-sanitized.json` de `main`;
   - conserva las credenciales y el `staticData` vivos (sesiones Telegram/web);
   - usa `import:workflow` + `publish:workflow` y reinicia `n8n-dev`.
5. **Migraciones DEV aplicadas** (registradas en `supabase_migrations.schema_migrations`): `20261127002450`, `025`–`031`. Las nuevas de este ciclo:
   - `027`–`029`: consola de auditoría.
   - `030`: `is_safety_critical` en el borrador.
   - `031`: sin año inventado.

   Cada una tiene su reversa en `supabase/maintenance/rollback_0NN_*.sql`.

## 2. Qué cambió (PR integrados)

| PR | Cambio | Impacto para otros agentes |
|---|---|---|
| #11, #14 | Consola de auditoría (`auditoria.html`, solo admin): entradas y salidas de API, correo, Slack, n8n y Gemini; errores del navegador; hallazgos por reglas. Worker en `--loop` (colector n8n cada 60 s, reglas cada 5 min, purga diaria). | La consola en `:4175` apunta a `:8000`. El colector requiere `N8N_API_KEY` de solo lectura en `secrets/deploy.dev.env`. |
| #12 | CSP sin estilos en línea en `chat.html` y `report-uri`. | Con esa CSP, Leaflet ahora se sirve desde `frontend/vendor/leaflet/` (sección 6). |
| #13 | Validación servicio ↔ agencia (`SERVICE_NOT_ENABLED` con alternativas); el Adapter ya no responde «escalado» sin folio. | — |
| #15 | Registro de la publicación del PR #13 en DEV. | — |
| #16 | Guardia de síntomas críticos con variantes de redacción («perdió los frenos», «pedal hasta el fondo», …). | — |
| #17 | Nodo determinista `Verificar Servicio Solicitado` antes del agente; calendario en español; máximo 2 consultas de horarios; **orquestador de respaldo retirado** (estaba inactivo y desactualizado). | `dev/mazda-posventa/orchestrator` ya no se usa. |
| #18 | Contacto de soporte ficticio: `55 0000 0000 · WhatsApp 55 0000 0001 · soporte.posventa@prototipo-mazda.invalid`. | No uses el contacto anterior con dominio real. |
| #19 | Telegram: el servicio pedido se recuerda, se acepta un teléfono de 10 dígitos y el apellido y el horario se conservan entre turnos. Caso crítico → solicitud correctiva `SRV-CORR-DIAG` con `is_safety_critical=true`. Datos obligatorios homologados. | Ver la sección 1. |

**Decisiones del usuario registradas en `docs/DECISIONES_TECNICAS.md`:**
- La app solo agenda mantenimiento; no es un medio para emergencias reales.
- «Escalar» un caso crítico o correctivo significa que un asesor lo valora como una cita, con los datos mínimos.
- Pedir ACEPTO, teléfono y modelo en Telegram antes de atender es lo esperado.

## 3. Estado de DEV comprobado al cierre

- **API y worker:** `api-dev` y `worker-dev` construidos desde la rama de #19 (= `b04078e`). Respaldos de imagen: `infra-*-dev:pre-homologacion`, `:pre-telegram-criticos`, `:pre-contacto`, `:pre-4f27055` y anteriores.
- **n8n DEV:** Adapter e IA_agentTools publicados e iguales a `main`. Respaldos privados dentro del contenedor: `/tmp/mazda-before-*.json`.
- **Telegram DEV:** webhook registrado y comprobado que sobrevive a `pytest tests/api`. Prueba real del usuario: alineación en SYN-065 → «no habilitado» con SYN-064, SYN-066 y SYN-001, sin Gemini.
- **Consola de auditoría:** 0 hallazgos abiertos. 3 revisados y 7 descartados, cada uno con su nota de evidencia.
- **Matriz de casos del agente:** 8/8 conforme (`docs/evidencias/matriz-agente/2026-12-02-matriz-casos-agente.md`).
- **Única API:** `:8000`. Las APIs temporales `:8001` y `:8002` están detenidas.

## 4. Cómo verificar (todo en DEV)

```bash
.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q
```
```bash
.venv/bin/python -m pytest tests/api -q
```
```bash
node --test tests/qa/*.mjs
```

Resultados esperados:
- **Python:** todo OK.
- **`pytest tests/api`:** 102/102. Escribe datos sintéticos en Supabase DEV.
- **Node:** 34/35. Falla `run_qa_isolation.mjs` porque falta `.env.qa.local`.
- **pgTAP** (cada archivo dentro de su `BEGIN … ROLLBACK`):

  | Suite | Resultado |
  |---|---|
  | `approval_confirmation_v2` | 110 |
  | `draft_safety_critical` | 7 |
  | `draft_required_fields` | 3 |
  | `audit_events_console` | 18 |
  | `audit_n8n_collector` | 12 |
  | `audit_findings_rules` | 12 |

La garantía de homologación es `python/test_homologacion_datos_obligatorios.py`. Falla si la API, el Adapter o el formulario dejan de pedir un dato de la lista; se comprobó con mutaciones.

## 5. Datos creados en DEV durante las pruebas

- **`REQ-DRF-583E75CA`:** reserva preventiva de prueba del usuario (SYN-065, 2-dic 10:00). El apartado ya venció solo.
- **Sesiones `sess_verif_*` y `sess_matriz_*`:** en el `staticData` del Adapter. No crean solicitudes.
- **Integración de `tests/api`:** las pruebas crean borradores sintéticos con correos `@example.invalid`.

## 6. Pendientes concretos

| Pendiente | Responsable | Detalle |
|---|---|---|
| Prueba en vivo: caso crítico completo por Telegram | Usuario | Crea apartado, aviso a Slack y correo. Cubierto solo por pruebas automáticas. |
| Prueba en vivo: apellido y horario en mensajes separados | Resuelto (02-12) | Hecha en vivo con la prueba de H1/H2: `REQ-DRF-41F18AA4` → `CONF-SYN065-51B29F34`. |
| Mapa de distribuidores en local | Resuelto | Leaflet 1.9.4 ahora se sirve desde `frontend/vendor/leaflet/`; la CSP solo abre imágenes de OpenStreetMap y `data:`. El selector nunca fue de Google Maps. Reinicia tu servidor del portal para tomar la CSP nueva. |
| El agente omitió un sábado con horarios | Agente | Ajuste de prompt (ver la evidencia de la matriz). |
| Credenciales de mínimo privilegio en n8n | Agente | Revisión documentada; H1 (Funnel) y H2 (llave del orquestador) aplicados en DEV el 02-12. H4–H6 descartados por decisión del usuario (02-12). |
| Proxy del Panel en `:4174` | Quien lo inició | No tiene las rutas `/api/v1/client-errors` ni `/api/v1/csp-report` hasta reiniciarse. |
| Sesión leída antes de guardarse | Conocido | n8n responde al canal antes de guardar la sesión. Dos mensajes sin pausa (pruebas automáticas) leen la sesión anterior. Un cliente real no lo provoca. |
| Promoción a TEST | Usuario decide | Migraciones `2450`, `025`–`031`, `AUDIT_PAYLOAD_MODE` (`masked` recomendado fuera de DEV), clave n8n TEST, workflows y API. Solo con autorización explícita y plan de reversa. |
| Agente de monitoreo (Fase 4), KPI y línea base, matriz E2E integral, reporte académico | Usuario decide | ROADMAP. |
| Rutas locales absolutas en documentos | Resuelto (02-12) | Los enlaces locales absolutos pasaron a rutas relativas y el host del Funnel a `<funnel-host>` en `docs/` y `evidence/`. `infra/docker-compose.n8n-env.yml` conserva el host porque es configuración de TEST/PROD. |
