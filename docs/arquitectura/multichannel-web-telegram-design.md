# Arquitectura Multicanal Web + Telegram (`TAREA 8.7.30`)

> Prototipo académico `mazda-posventa-agent`. Datos `100 %` sintéticos. No representa una integración oficial con Mazda ni está publicado en Internet.

---

## 1. Diagrama TO-BE actualizado (Web y Telegram iniciales; WhatsApp futuro)

```mermaid
flowchart LR
    WEB["Chatbot Web Cliente\n(frontend/chat.html)"] -->|"POST /api/v1/chat\n(proxy :4173)"| ADP["Adaptador Multicanal DEV\n(EH7RKv0Dpm5sCN78)"]
    TG["Telegram Bot\n(Telegram Trigger / Webhook DEV)"] -->|"Update JSON"| ADP
    WA["WhatsApp\n(Evolución futura — NO integrado)"] -.->|"Fuera de alcance actual"| ADP
    ADP -->|"Normaliza contrato + idempotencia"| ORCH["Orquestador Central DEV\n(0Vb7ADxHr6UglI59)"]
    ORCH -->|"Guardias + Clasificación"| PERS["Persistencia DEV\n(ebP8p6MfX7NmVlef -> RPC 007)"]
    PERS -->|"service_requests\n(pending_parts_verification / pending_approval)"| SB[("Supabase Local\nRLS + PostgreSQL")]
    SB -->|"Bandeja aislada por agencia"| ADV["Panel Asesor\n(frontend/index.html)"]
    ADV -->|"POST /api/v1/approval (Bearer JWT)"| W02["Workflow 02: Aprobación Humana\n(SHoMcRAQzd7H16ZX -> RPC 009)"]
    ADP -->|"Responde al canal de origen"| WEB
    ADP -->|"Responde al chat_id de origen"| TG
```

---

## 2. Contrato normalizado común

El nodo `Normalizar Contrato Multicanal` de `EH7RKv0Dpm5sCN78` unifica mensajes Web y Telegram `Update` en el siguiente contrato:

- `channel`: `"web"` | `"telegram"`
- `channel_user_id`: identificador del usuario en el canal (`session_id` en Web, `from.id` en Telegram; **nunca** se usa como identidad verificada en Supabase ni se asocia por coincidencia de nombre)
- `session_id`: identificador de conversación (`web_sess_*` o `tg_<chat.id>`)
- `message_id`: identificador único del mensaje
- `message_text`: texto recibido (maneja vacíos y comandos `/start`, `/ayuda` o desconocidos)
- `received_at`: fecha/hora ISO-8601
- `correlation_id`: identificador de trazabilidad (`^[a-zA-Z0-9_-]{8,64}$`)
- `idempotency_key`: clave determinista `<channel>:<session_id>:<message_id>` para impedir procesamiento duplicado

---

## 3. Configuración segura del bot de pruebas en Telegram (para el propietario)

En la instancia local actual de n8n (`list_credentials`) **no** existe credencial `telegramApi`, por lo que la comunicación en vivo con la API en la nube de Telegram permanece **`BLOCKED`**. Para habilitar el bot de pruebas sin exponer secretos en Git:

1. Abrir `@BotFather` en Telegram, ejecutar `/newbot` y copiar el **Bot Token** en un gestor seguro local (nunca en el repositorio, código JS ni archivos `.json`).
2. En n8n local (*Settings → Credentials → Add Credential → Telegram API*), crear una credencial nombrada `Mazda Posventa Telegram QA Bot` y pegar el token ahí.
3. En `EH7RKv0Dpm5sCN78` (o copia dedicada con `Telegram Trigger` + nodo `Telegram: Send Message`), asignar la credencial al trigger y al nodo de respuesta apuntando a `={{ $json.chat_id }}`.
4. Si se usa `Telegram Trigger` (polling) en local, no requiere exponer `127.0.0.1:5678` a Internet; al exportar el workflow a Git, mantener `active: false` y sin bloque `"credentials"`.

### 3.1 Instalación reproducible y registro automático del Webhook de Telegram

Para que al instalar el sistema en otro entorno no se pierda el paso de registro en Telegram:

1. **Opción automática nativa en Docker (`WEBHOOK_URL`):** al crear o reiniciar el contenedor `n8n` (respaldando siempre el volumen `n8n_data`), definir `WEBHOOK_URL=https://<tu-dominio-https>/` y `N8N_HOST=<tu-dominio-https>`. Con eso, `Telegram Trigger` registra y elimina el webhook automáticamente al activar/desactivar el workflow.
2. **Opción sin recrear el contenedor `n8n` (script reproducible):** si `n8n` ya corre sin `WEBHOOK_URL` detrás de un túnel HTTPS (ej. `tailscale funnel`), ejecutar [`scripts/register_telegram_webhook.py`](../../scripts/register_telegram_webhook.py) pasando `TELEGRAM_BOT_TOKEN` y `N8N_PUBLIC_WEBHOOK_BASE` por variables de entorno (nunca guardadas en Git):
   ```bash
   TELEGRAM_BOT_TOKEN="<tu_token>" N8N_PUBLIC_WEBHOOK_BASE="https://<tu-dominio-https>" python3 scripts/register_telegram_webhook.py
   ```
   Esto apunta Telegram hacia `/webhook/v1/mazda-posventa/telegram-adapter` en `EH7RKv0Dpm5sCN78`.

---

## 4. Resultados de pruebas ejecutadas (`2026-11-23T17:33Z`–`18:14Z`)

| Canal / Tipo | Caso | Resultado observado |
|---|---|---|
| **Web (`chat.html` + `/api/v1/chat`)** | Saludo `/ayuda` | `200`, `channel: "web"`, `clarification_required` |
| **Web (`chat.html` Chrome + API)** | Solicitud sintética + persistencia | `200`, folios `REQ-SYN-66BE248F60` y `REQ-SYN-B066C3EF95` (`pending_parts_verification`, `0` errores CSP) |
| **Web** | Mensaje duplicado (`idempotency_key`) | `200`, `idempotent_replay: true`, mismo folio, `1` fila en BD |
| **Web** | Mensaje vacío (`""`) | `400`, `validation_error` |
| **Web (`chat.html` Chrome + API)** | *Prompt injection* (`SELECT *`) | `403`, `security_blocked`, `request_number: null` |
| **Telegram Adapter DEV** | `/start` y comando `/desconocido` | `200 clarification_required` y `400 unknown_command` en `chat_id: "9901001"` |
| **Telegram Adapter DEV** | Solicitud crítica (`pedal esponjoso al frenar`) | `200`, `channel: "telegram"`, `chat_id: "9901001"`, folio `REQ-SYN-094067944E`, `safety_alert: true`, `pending_parts_verification` |
| **Telegram Adapter DEV** | Duplicado (`message_id: 103`) | `200`, `idempotent_replay: true`, `1` sola fila en BD |
| **Telegram Adapter DEV** | Mensaje vacío y *prompt injection* | `400 validation_error` y `403 security_blocked` en `chat_id: "9901001"` |
| **Telegram Adapter DEV** | Aislamiento otro usuario (`chat_id: 9902002`) | `200`, sin acceso a folio ni datos de `9901001` |
| **Cruzada (Panel Asesor)** | Visibilidad y control en `http://127.0.0.1:4173/` | `REQ-SYN-66BE248F60` (`web`), `REQ-SYN-B066C3EF95` (`web`) y `REQ-SYN-094067944E` (`telegram`, marcada `CRÍTICA` y restringida a `admin`) visibles en `SYN-064` (`CAP-27`) |
| **Telegram API en vivo (`@MazdaPostventaQaBot`)** | Prueba real desde app Telegram vía Tailscale Funnel → `EH7RKv0Dpm5sCN78` | **PASS** (`CAP-27B`: [`evidence/qa/cap-27b-telegram-bot-live-e2e.jpg`](../../evidence/qa/cap-27b-telegram-bot-live-e2e.jpg)): `ambiguous` (`hola`), escalamiento crítico de frenos (`siento el pedal esponjoso al frenar`) y bloqueo `403` de *prompt injection* (`SELECT * FROM advisor_profiles`) |
