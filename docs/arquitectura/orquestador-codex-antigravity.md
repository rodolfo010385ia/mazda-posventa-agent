# Orquestador Autónomo Codex ↔ Antigravity (`scripts/codex_agy_orchestrator.py`)

Implementación de la **Opción 2** para iterar auditorías independientes y correcciones de migraciones SQL/pruebas entre **Codex CLI (`codex exec`)** y **Antigravity CLI (`agy --print`)** sin copiar ni pegar mensajes manualmente.

---

## 1. Arquitectura y flujo de control

```text
[Codex: codex exec --sandbox read-only --output-schema]
      │
      ├── status == "APPROVED" (0 P0/P1) ──▶ Código 0 (listo para revisión humana)
      ├── status == "BLOCKED" o hallazgo P0 ──▶ Código 2 (detiene y escala al usuario)
      └── status == "NEEDS_FIX"
               │
               ▼
[Antigravity: agy --print --output-format json --json-schema]
      │
      ├── status == "BLOCKED" ──▶ Código 2
      └── status == "READY_FOR_REVIEW"
               │
               ▼ (si --verify-cmd está definido)
[Verificador determinista en zsh: pgTAP + concurrencia]
      │
      ├── rc != 0 ──▶ Código 2 (bloqueado con log real)
      └── rc == 0 ──▶ Vuelve a Codex con evidencia real verificada
```

### Contratos estrictos
- Dictamen de Codex: `scripts/schemas/codex-review.schema.json`
- Reporte de Antigravity: `scripts/schemas/agy-fix.schema.json`
- Bitácora por corrida (fuera de Git, por defecto `/tmp/codex-agy-orchestrator/<timestamp>/`): `run_state.json`, prompts/salidas por ronda, logs de verificador y `FINAL_REPORT.md`.

### Reglas de seguridad
1. Bloquea ejecución si el worktree está en `main` o `master`.
2. Codex corre exclusivamente con `--sandbox read-only`.
3. Toda decisión de parada (`APPROVED`, `BLOCKED`, `P0`, `--verify-cmd`, `--max-rounds`) se evalúa en Python fuera de los LLMs.

---

## 2. Prerrequisitos en macOS Intel

1. Instalar **OpenAI Codex CLI** (aún no presente en este equipo si `which codex` falla):
   ```sh
   npm install -g @openai/codex
   codex login
   ```
2. Verificar que `agy` esté accesible en tu terminal local (`~/.local/bin/agy`).
3. Ejecutar el preflight:
   ```sh
   python3 scripts/codex_agy_orchestrator.py \
     --workdir /tmp/mazda-posventa-approval-v27 \
     --goal "Auditar y cerrar migración 016 V2.7" \
     --preflight-only
   ```

---

## 3. Ejecución recomendada para auditar y converger V2.7

Ejecutar desde una terminal local normal (fuera del sandbox restringido del IDE, para que tanto `codex` como `agy` y Docker funcionen con red y credenciales locales):

```sh
python3 scripts/codex_agy_orchestrator.py \
  --workdir /tmp/mazda-posventa-approval-v27 \
  --add-dir /tmp/mazda-approval-v2-supabase \
  --start-with codex \
  --max-rounds 6 \
  --timeout-seconds 900 \
  --codex-effort high \
  --agy-mode auto \
  --agy-skip-permissions \
  --agy-effort high \
  --verify-cmd "set -o pipefail && cp /tmp/mazda-posventa-approval-v27/supabase/migrations/202611*.sql /tmp/mazda-approval-v2-supabase/supabase/migrations/ && cp /tmp/mazda-posventa-approval-v27/supabase/tests/database/*.test.sql /tmp/mazda-approval-v2-supabase/supabase/tests/database/ && /Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/node_modules/.bin/supabase --workdir /tmp/mazda-approval-v2-supabase db reset --local && /Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/node_modules/.bin/supabase --workdir /tmp/mazda-approval-v2-supabase test db --local && /Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/.venv/bin/python /tmp/mazda-posventa-approval-v27/supabase/tests/concurrency/test_concurrency_v27.py" \
  --goal "Auditar migración 016 y contrato V2.7 en fix/approval-confirmation-v27; corregir cualquier hallazgo P1/P2 mediante migración forward-only (017+) y revalidar pgTAP + concurrencia en mazda-approval-v2-isolated sin tocar main ni /private/tmp/mazda-posventa-approval-v2."
```

### Códigos de salida
- `0`: `APPROVED` (Codex aprobó sin hallazgos `P0`/`P1`).
- `2`: `BLOCKED` (hallazgo `P0`, bloqueo declarado por algún agente o fallo en `--verify-cmd`).
- `3`: `ERROR` (binario faltante, timeout, salida JSON inválida o rama protegida).
- `4`: `MAX_ROUNDS_REACHED` (límite de rondas alcanzado sin convergencia).
