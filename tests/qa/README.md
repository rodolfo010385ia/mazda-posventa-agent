# Configuración local del entorno QA

Este directorio contiene la documentación para preparar pruebas autenticadas de aislamiento RLS contra el proyecto Supabase académico.

## Archivos de configuración

- `.env.qa.example`: plantilla versionada, sin secretos.
- `.env.qa.local`: archivo local que debe crear el propietario. **No se versiona**.

La regla general `.env.*` de `.gitignore` excluye los archivos locales; se permite explícitamente versionar solo `.env.qa.example`.

## Preparación en macOS

Desde la raíz del repositorio:

```bash
cp .env.qa.example .env.qa.local
chmod 600 .env.qa.local
```

Edita `.env.qa.local` localmente y completa:

- URL del proyecto Supabase remoto de pruebas.
- Clave pública publishable (`sb_publishable_...`).
- Contraseñas de los dos usuarios de prueba Auth.

No uses una clave `service_role`, `sb_secret`, contraseña de base de datos ni credenciales administrativas. No pegues secretos en prompts, issues, commits o logs.

## Comprobaciones antes de introducir secretos

```bash
git check-ignore .env.qa.local
git status --short --ignored
```

El primer comando debe mostrar que `.env.qa.local` está ignorado. El segundo debe mostrarlo como ignorado, no como archivo preparado para commit.

Si `.env.qa.local` aparece como archivo rastreado por Git, detente y no introduzcas credenciales hasta resolverlo.

## Variables disponibles

| Variable | Propósito |
|---|---|
| `SUPABASE_URL` | URL del proyecto Supabase |
| `SUPABASE_PUBLISHABLE_KEY` | Clave pública para el cliente de pruebas |
| `QA_ADVISOR_064_EMAIL` / `PASSWORD` | Usuario de prueba SYN-064 |
| `QA_ADVISOR_065_EMAIL` / `PASSWORD` | Usuario de prueba SYN-065 |
| `QA_ENVIRONMENT` | Identifica el entorno de pruebas |
| `QA_EXPECTED_DEALER_064` / `064` | Concesionaria esperada por usuario |
| `QA_READ_ONLY` | Indicador de que las pruebas deben ser de solo lectura |

## Reglas para el agente QA

1. Cargar las variables desde el proceso de prueba, sin imprimir sus valores.
2. No enviar contraseñas, claves ni JWT a modelos de IA ni a servicios externos.
3. No incluir valores sensibles en capturas, reportes, errores ni artefactos.
4. Usar sesiones independientes para cada asesor y cerrar la sesión de prueba al terminar.
5. Ejecutar únicamente consultas de lectura y pruebas de autenticación/RLS.
6. No ejecutar migraciones, seeds, INSERT, UPDATE o DELETE.
7. No modificar permisos, políticas, usuarios ni datos remotos.
8. Si una prueba no puede ejecutarse de forma segura, marcarla como BLOCKED y explicar por qué.

**Nota de seguridad:** un archivo ignorado por Git no está cifrado. Cualquier proceso o agente con permisos de lectura sobre el equipo podría acceder a él. Utiliza cuentas de prueba, limita el acceso local y no permitas que el agente muestre el contenido del archivo en su respuesta.

## Ejecución de la suite automatizada QA

El script [`tests/qa/run_qa_isolation.mjs`](./run_qa_isolation.mjs) ejecuta de forma automatizada y en modo de solo lectura (`QA_READ_ONLY=true`) las pruebas A, B, C, D y E contra Supabase Auth y PostgREST usando sesiones independientes en memoria (sin Playwright ni dependencias externas adicionales, aprovechando `fetch` nativo de Node.js).

```bash
node tests/qa/run_qa_isolation.mjs
```

Dentro de `node --test tests/qa/*.mjs`, si falta `.env.qa.local` la suite se reporta como omitida (no como fallo). Si el archivo existe, corre contra el Supabase remoto y reescribe `evidence/qa/qa-isolation-report.*`; no versionar ese cambio si solo cambia la fecha.

Al finalizar, cierra ambas sesiones (`/auth/v1/logout`) y genera evidencias saneadas (sin URLs, claves, correos, contraseñas ni tokens) en:

- [`evidence/qa/qa-isolation-report.md`](../../evidence/qa/qa-isolation-report.md)
- [`evidence/qa/qa-isolation-report.json`](../../evidence/qa/qa-isolation-report.json)

Las pruebas de escritura remota (`INSERT`/`UPDATE`/`DELETE`) se reportan como `BLOCKED` mientras `QA_READ_ONLY=true` prohíba ejecutar escrituras contra el proyecto remoto.
