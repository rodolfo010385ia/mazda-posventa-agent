# Diseño y Operación del Mock SMTP Local Aislado para QA (`TAREA 8.7.12`)

> Prototipo académico `mazda-posventa-agent`. Servicio auxiliar exclusivamente para pruebas locales de `NTF-07` (rechazo SMTP explícito `4xx/5xx`) y `NTF-08` (aceptación seguida de desconexión o timeout ambiguo). **No reemplaza a Mailpit/Inbucket ni modifica credenciales compartidas ni el Workflow `03` original (`PVCgj6vdNUmyMg17`).**

---

## 1. Arquitectura seleccionada

- **Implementación:** servidor SMTP mínimo en Python stdlib ([`tests/qa/smtp_qa_mock.py`](../../tests/qa/smtp_qa_mock.py)) sin dependencias externas ni capacidad de relay saliente, compatible con macOS Intel (`x86_64`, Python `3.15.2`).
- **Suite unitaria:** [`python/test_smtp_qa_mock.py`](../../python/test_smtp_qa_mock.py) (`6` casos `unittest` ejecutados con `smtplib` real sobre `127.0.0.1`).
- **Motivo de elección:** permite controlar con exactitud la respuesta posterior a `DATA` (`<CR><LF>.<CR><LF>`) —tanto códigos `450`/`451`/`550`/`554` como almacenamiento previo seguido de cierre abrupto o silencio (`timeout`)— sin alterar el contenedor `supabase_inbucket_mazda-posventa-agent` (Mailpit `v1.31.3`) ni crear imágenes Docker innecesarias.

---

## 2. Puertos, red y aislamiento

| Componente | Dirección / Puerto | Red / Alcance | Estado |
|---|---|---|---|
| **Mock SMTP QA** (`smtp_qa_mock.py`) | `127.0.0.1:11025` (o puerto efímero `0` en pruebas) | Solo loopback local (reachable desde `n8n` vía `host.docker.internal:11025` si se enlaza explícitamente en QA) | Apagado por defecto |
| **Mailpit / Inbucket original** | `supabase_inbucket_mazda-posventa-agent:1025` (UI/API `127.0.0.1:54324`) | Red Docker `supabase_network_mazda-posventa-agent` | Intacto |
| **Salida a Internet** | Ninguna (`0` sockets salientes, sin relay DNS/MX) | Aislamiento estricto local | Bloqueada por diseño |

- **Cero PII en logs:** cada evento registrado almacena únicamente `timestamp`, `mode`, `peer_ip`, `bytes_received`, `payload_sha256_16`, `accepted_by_provider` y `smtp_reply`/`outcome` (nunca direcciones de correo, asuntos ni cuerpos).
- **Cero credenciales compartidas:** no usa ni modifica `SMTP account` (`umrWJXjZmwrht6t5`, compartida con `Escuela Horizonte`) ni `Mazda Posventa Local Mailpit SMTP` (`mzMailpitSmtp001`).

---

## 3. Modos de simulación implementados

| Modo | Comportamiento tras recibir `DATA` completo (`\r\n.\r\n`) | Objetivo QA |
|---|---|---|
| `reject_450` | Responde `450 4.2.1 Temporary QA rejection after DATA` (`accepted_by_provider = false`) | `NTF-07` (`4xx` transitorio → `SMTP_DELIVERY_ERROR` → `retry_pending`) |
| `reject_451` | Responde `451 4.3.0 Requested action aborted: local QA error` (`accepted_by_provider = false`) | `NTF-07` (`4xx` transitorio) |
| `reject_550` | Responde `550 5.1.1 Permanent QA mailbox rejection` (`accepted_by_provider = false`) | `NTF-07` (`5xx` explícito) |
| `reject_554` | Responde `554 5.7.1 Permanent QA policy rejection` (`accepted_by_provider = false`) | `NTF-07` (`5xx` política) |
| `ambiguous_disconnect` | Registra/almacena el mensaje (`accepted_by_provider = true`) y cierra el socket sin enviar `250 OK` | `NTF-08` (desconexión ambigua tras posible aceptación) |
| `ambiguous_timeout` | Registra/almacena el mensaje (`accepted_by_provider = true`) y retiene el socket abierto `--hang-seconds` sin `250 OK` | `NTF-08` (timeout ambiguo → `AMBIGUOUS_PROVIDER_RESPONSE` → `failed`) |
| `accept_250` | Registra y responde `250 2.0.0 OK QA mock accepted` | Línea base local |

---

## 4. Instrucciones de inicio, apagado y limpieza

### Inicio manual (ejemplo en puerto `11025`)
```bash
python3 tests/qa/smtp_qa_mock.py --host 127.0.0.1 --port 11025 --mode reject_550
```

### Apagado
- Detener con `Ctrl+C` (o `SIGTERM` / `stop()` en pruebas automatizadas). No deja procesos ni contenedores persistentes.

---

## 5. Estrategia recomendada para integración posterior con n8n

Se evaluaron las `3` alternativas para ejecutar `NTF-07` y `NTF-08` sin alterar `PVCgj6vdNUmyMg17`:

1. **Alternativa 1 (Recomendada — menor riesgo):** crear un workflow QA independiente (o copia DEV temporal inactiva `active: false` con credencial SMTP exclusiva `Mazda Posventa QA SMTP Mock` apuntando a `host.docker.internal:11025`) que ejecute los mismos nodos de `Claim` → `Send Email` → `Classify Delivery Result` → `Record Result` contra el mock, manteniendo intacto `PVCgj6vdNUmyMg17` y su credencial de Mailpit.
2. **Alternativa 2:** copia DEV completa de `PVCgj6vdNUmyMg17` modificando solo la credencial del nodo `Send Email`.
3. **Alternativa 3:** edición temporal sobre `PVCgj6vdNUmyMg17` (descartada por riesgo de alterar el workflow aprobado).

---

## 6. Resultados de integración real con n8n (`TAREA 8.7.13`)

- **Topología verificada:** `smtp_qa_mock.py` escuchando en `127.0.0.1:11025` (`lsof`: `TCP 127.0.0.1:11025 (LISTEN)`), alcanzado desde el contenedor `n8n` (`2.47.5`) vía `host.docker.internal:11025` (`192.168.65.254:11025 open`).
- **Workflow QA independiente:** `Mazda Posventa - SMTP Mock QA DEV` (`ID: YuVjxuZLtAF6CD1r`, `9` nodos, `active: false`), exportado sanitizado en [`n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json`](../../n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json) con credencial exclusiva `Mazda Posventa QA SMTP Mock`.
- **Diferencias respecto al Workflow `03` (`PVCgj6vdNUmyMg17`):** flujo lineal de `9` nodos (sin `Loop Over Batch` ni `IF Reconcile Mode`) enfocado en reclamar `1` notificación, enviar vía `Mazda Posventa QA SMTP Mock` y registrar en `record_notification_result`.
- **Comportamiento real observado en Nodemailer/n8n `2.47.5`:**
  - `NTF-07` (`450`, `451`, `550`, `554` en `exec 198`, `200`, `201`, `202`): Nodemailer expuso `"Message failed: <código> ..."`, el mock registró `accepted_by_provider = false`, `Classify QA Result` clasificó `SMTP_DELIVERY_ERROR` y Supabase persistió `retry_pending` (`appointments` y `service_requests` intactos en `confirmed`).
  - `NTF-08` (`ambiguous_disconnect` `exec 203` y `ambiguous_timeout` 30 s `exec 205`): el mock recibió `420` bytes y registró `accepted_by_provider = true`; Nodemailer reportó `"Connection closed unexpectedly"` (el timeout por defecto de Nodemailer supera `30 s`, por lo que el cierre a los `30.33 s` se manifestó como desconexión inesperada); `Classify QA Result` clasificó `AMBIGUOUS_PROVIDER_RESPONSE` y `record_notification_result` forzó `failed` (`next_retry_at IS NULL`); la reejecución `exec 204` no reclamó ni duplicó el registro.

## 7. Limitaciones y riesgos residuales

- **Comportamiento de `n8n` `emailSend` ante timeouts:** `emailSend` v2.1 no expone un `socketTimeout` corto configurable por parámetro; ante esperas de `30 s` seguidas de cierre, Nodemailer reporta `"Connection closed unexpectedly"`.
- **Rechazo `5xx` en `Classify Delivery Result`:** actualmente `4xx` y `5xx` explícitos se clasifican como `SMTP_DELIVERY_ERROR` (`retry_pending` hasta `max_attempts = 3`); en Etapa 2/3 podrá decidirse si `550`/`554` permanentes deben pasar directo a `failed`.
