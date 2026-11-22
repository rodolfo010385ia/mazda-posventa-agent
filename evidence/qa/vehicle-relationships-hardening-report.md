# Reporte de Endurecimiento — Modelo Temporal Persona–Vehículo (`feat/n8n-request-persistence`)

- **Rama y SHA base:** `feat/n8n-request-persistence` (`8d4a940`, cambios locales sin `commit` ni `push`).
- **Migración nueva:** [`20261122000600_vehicle_relationships_hardening.sql`](../../supabase/migrations/20261122000600_vehicle_relationships_hardening.sql) (sin modificar migraciones históricas `001`–`005` ni ejecutar cambios remotos).

---

## 1. Resultado por hallazgo

| ID | Severidad original | Estado | Implementación y evidencia |
|---|---|---|---|
| **M-01** | MEDIUM | **RESUELTO** | Definida relación activa como `valid_until IS NULL`. Creado índice único parcial `uq_vcr_active_vehicle_customer_type` sobre `(vehicle_id, customer_id, relationship_type) WHERE valid_until IS NULL` en SQL y regla espejo en `VehiclePersistenceStore.add_relationship()`. Probado en `pgTAP` (`23505` al duplicar, permitido tras cerrar) y `unittest` (`test_12`). |
| **M-02** | MEDIUM | **RESUELTO** | Creado índice único parcial `uq_vcr_one_primary_contact_per_vehicle` sobre `(vehicle_id) WHERE is_primary_contact = true AND valid_until IS NULL` en PostgreSQL (sin exigir que todos los vehículos tengan contacto principal) y validación/cierre en Python (`add_relationship` + `close_relationship`). Probado en `pgTAP` (`23505` al intentar 2 activos, relevo tras cierre) y `unittest` (`test_13`). |
| **L-01** | LOW | **RESUELTO** | Endurecida la política RLS `vehicle_customer_relationships_select_through_own_dealer_requests` para exigir que `sr.dealer_id = current_advisor_dealer_id()` **y** `(sr.customer_id = vehicle_customer_relationships.customer_id OR sr.vehicle_brought_by_customer_id = vehicle_customer_relationships.customer_id)`, evitando exponer relaciones históricas o de otros clientes entre concesionarias distintas sin borrar historial ni duplicar vehículos. Probado en `pgTAP` (`vehicle_relationships_hardening.test.sql` y `vehicle_customer_relationships.test.sql`). |
| **L-02** | LOW | **RESUELTO** | Unificadas las reglas de UUID, correo y teléfono entre [`assistant-request.schema.json`](../../n8n/schemas/assistant-request.schema.json) (`pattern` UUID en `vehicle.vehicle_id` y `vehicle_brought_by.customer_id`, más `anyOf` en `vehicle_brought_by`) y [`assistant_rules.py`](../../python/assistant_rules.py) (`UUID_RE`, `EMAIL_RE`, `PHONE_RE` en `customer`, `vehicle_brought_by` y `vehicle.vehicle_id`), manteniendo compatibilidad con `TC-01`–`TC-10`. Probado en `unittest` (`test_14`). |

---

## 2. Restricciones implementadas

- **PostgreSQL (`20261122000600_vehicle_relationships_hardening.sql`):**
  - `uq_vcr_active_vehicle_customer_type` (`UNIQUE` parcial `WHERE valid_until IS NULL`).
  - `uq_vcr_one_primary_contact_per_vehicle` (`UNIQUE` parcial `WHERE is_primary_contact = true AND valid_until IS NULL`).
  - Política RLS `vehicle_customer_relationships_select_through_own_dealer_requests` acotada a solicitudes de la concesionaria del asesor donde participó ese `customer_id`.
- **Contratos JSON y Python:**
  - `UUID_RE`, `EMAIL_RE` y `PHONE_RE` compartidos en `validate_assistant_request()` en paridad con `assistant-request.schema.json`.
  - `VehiclePersistenceStore.add_relationship()` y `close_relationship()` replicando `M-01` y `M-02`.

---

## 3. Pruebas ejecutadas y resultados exactos

1. **Suite Python (`unittest`):**
   - Comando: `python3 -m unittest discover -s python -p "test_*.py" -v`
   - Resultado: **`Ran 26 tests in 0.019s — OK`** (`13/13` de `test_assistant_core.py` + `13/13` de `test_vehicle_relationships.py`, cubriendo los 11 requisitos obligatorios de endurecimiento y compatibilidad).
2. **Suite local Supabase (migraciones `001`–`006` + `pgTAP`):**
   - Comando: `npx --no-install supabase db reset --local && npx --no-install supabase test db --local`
   - Resultado: **`All tests successful. Files=3, Tests=73, Result: PASS`** (`rls_advisor_isolation.test.sql`: `48`, `vehicle_customer_relationships.test.sql`: `16`, `vehicle_relationships_hardening.test.sql`: `9`).
3. **Pruebas remotas (Supabase remoto / n8n en producción):**
   - Estado: **`BLOCKED`** (no ejecutadas por restricción expresa; requieren autorización explícita).

---

## 4. Riesgos que permanecen abiertos

1. **Sincronización remota pendiente:** las migraciones `004`, `005` y `006` aún deben aplicarse y verificarse de forma controlada en Supabase remoto cuando se autorice.
2. **Escritura transaccional desde n8n:** aún falta implementar el RPC SQL transaccional (`SECURITY DEFINER`, `SET search_path = ''`) y el workflow de persistencia en n8n que consuma estas tablas.

---

## 5. Estado final de Git

- **Rama actual:** `feat/n8n-request-persistence` (`8d4a940`, sin `commit`, `push`, `PR` ni cambios en `main`).
- **Archivos modificados/creados:** migración `006`, `vehicle_relationships_hardening.test.sql`, actualización de `vehicle_customer_relationships.test.sql`, `assistant-request.schema.json`, `assistant_rules.py`, `vehicle_relationships.py`, `test_vehicle_relationships.py`, `n8n-request-persistence-model.md`, `PROJECT_STATUS.md` y este reporte.

---

## 6. Dictamen final

**`APPROVED`** (para integración de la base local en `feat/n8n-request-persistence`, manteniendo bloqueadas las migraciones y escrituras remotas hasta autorización explícita).
