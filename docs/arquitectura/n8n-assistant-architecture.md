# Arquitectura y Configuración Local — Mazda Posventa Agent (n8n 2.47.5)

> Prototipo académico con datos 100% sintéticos. No se conecta a sistemas productivos de Mazda ni sustituye diagnósticos mecánicos profesionales.

## 1. Arquitectura modular

La solución separa la clasificación probabilística (Gemini) del control determinista de negocio, seguridad y persistencia (n8n + Supabase):

```mermaid
flowchart LR
    CH["Canal Web / Telegram"] --> WH["Webhook Entrada n8n"]
    WH --> G1["Validación de Esquema y Guardia Previa (V2)"]
    G1 -->|"Inválido / Injection"| RBLK["Respuesta 400 / 403"]
    G1 -->|"Válido"| IDEM["Verificar Idempotencia (Supabase REST)"]
    IDEM --> GEM["Clasificar con Gemini (Google AI Studio)"]
    GEM --> G2["Reglas Deterministas y Lista Blanca de Intenciones"]
    G2 -->|"Fallo API"| ERR["Registrar en error_logs + Fallback 503"]
    G2 -->|"Preventivo válido"| PREV["Catálogo + Disponibilidad Simulada -> Confirmación"]
    G2 -->|"Correctivo / Seguridad"| CORR["Estado pending_parts_verification -> Alerta Asesor"]
    CORR --> APP["Workflow 02: Aprobación Humana (Webhook)"]
    APP --> AUTH["Autenticar Bearer en Supabase Auth + advisor_profiles"]
    AUTH --> REVAL["Validar Transición + Revalidar Slot -> confirmed/rejected"]
```

### Principios de seguridad aplicados
1. **Gemini no elige endpoints ni ejecuta SQL**: únicamente propone un JSON compatible con `n8n/schemas/gemini-classification.schema.json`.
2. **Lista blanca determinista en n8n**: cualquier intención fuera de `preventive_maintenance`, `corrective_triage`, `appointment_availability`, `ambiguous`, `out_of_scope` o `prompt_injection` se degrada a `ambiguous`.
3. **Aislamiento de aprobación humana**: el workflow `02 - Mazda Posventa - Aprobacion Humana` exige token `Bearer` de Supabase Auth, verifica la identidad contra `/auth/v1/user`, exige pertenencia a la misma concesionaria, valida la máquina de estados, exige `observations` al rechazar o marcar `parts_unavailable`, y revalida disponibilidad del horario antes de confirmar (`confirmed`).
4. **Credenciales y `service_role`**: dado que `anon` y `authenticated` no tienen `INSERT`/`UPDATE`/`DELETE` en Supabase (migración `004`), las escrituras controladas desde n8n deben usar una credencial de backend almacenada **exclusivamente en el almacén de credenciales de n8n**. Como `service_role` elude RLS, cada nodo HTTP Request se limita a rutas fijas y operaciones mínimas explícitas.

---

## 2. Estrategia V1 → V2 (mejora concreta y medible)

| Dimensión | V1 (`n8n/versions/v1/`) | V2 (`n8n/versions/v2/`) | Métrica verificable |
|---|---|---|---|
| **Anti-prompt-injection** | Depende de que Gemini clasifique `prompt_injection` | Guardia determinista previa + delimitadores `<user_input>` | `TC-04`: llamadas a Gemini pasan de `1` (V1) a `0` (V2) |
| **Ambigüedad por datos faltantes** | Depende de la clasificación del modelo | Regla determinista obliga a `ambiguous` si falta `model`, `model_year` u `odometer_km` | `TC-02`: 100% de solicitudes incompletas piden aclaración |
| **Recuperación ante error de API** | Sin reintento (`1` intento) y sin escritura en `error_logs` | `retryOnFail: true` (`maxTries: 2`, espera 1s) + registro sanitizado en `error_logs` | `TC-05`: recuperación ante fallo transitorio y `logged: true` en fallo persistente |
| **Detección de seguridad** | Solo depende de `safety_signals` del modelo | Combina `safety_signals` + diccionario determinista de palabras críticas (`frenos`, `dirección`, `humo`, `fuga`) | `TC-07`: `safety_alert: true` garantizado aun si el modelo omite la señal |

---

## 3. Instrucciones de configuración local en n8n 2.47.5

Los archivos JSON exportados no contienen credenciales ni secretos. Para ejecutarlos en la instancia local de n8n 2.47.5:

1. **Importar los workflows** desde la interfaz de n8n (*Workflows → Import from File*):
   - `n8n/versions/v1/01-mazda-posventa-orchestrator-v1.json`
   - `n8n/versions/v2/01-mazda-posventa-orchestrator-v2.json`
   - `n8n/workflows/02-mazda-posventa-human-approval.json`
2. **Crear credenciales manualmente en n8n** (*Settings → Credentials*):
   - **Credencial 1 — `Supabase Backend Header Auth`** (`Header Auth`):
     - Header Name: `apikey` (y agregar `Authorization: Bearer <clave>` en el perfil de credencial o header gestionado por n8n).
     - **Advertencia**: no escribir la clave en nodos ni exportar workflows con credenciales. Limitar su uso a Supabase local o desarrollo sintético.
   - **Credencial 2 — `Gemini AI Studio Query Auth`** (`Query Auth`):
     - Query Parameter Name: `key`
     - Value: API key de Google AI Studio (plan gratuito).
3. **Variables de entorno opcionales en el contenedor `n8n`**:
   - `SUPABASE_REST_URL=http://supabase_kong_mazda-posventa-agent:8000/rest/v1`
   - `SUPABASE_AUTH_URL=http://supabase_kong_mazda-posventa-agent:8000/auth/v1`
   - `GEMINI_API_URL=https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent`
4. **Asignar credenciales en los nodos HTTP Request** importados y activar el workflow en modo de prueba antes de ejecutar los casos `BLOCKED`.
