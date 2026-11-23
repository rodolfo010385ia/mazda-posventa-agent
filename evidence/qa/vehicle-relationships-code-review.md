# Revisión Técnica Independiente — Modelo Temporal Persona–Vehículo e Historial Permanente

- **Rama revisada:** `feat/n8n-request-persistence` (base `8d4a940`, sin `commit` ni `push`).
- **Alcance:** inspección estática y verificación contra resultados observados locales (`unittest` 23/23 PASS, `pgTAP` 64/64 PASS, `git diff --check` limpio). No se modificaron archivos de implementación, workflows ni el entorno Supabase remoto.

---

## 1. Resultado por apartado

| Apartado | Resultado | Resumen de verificación |
|---|---|---|
| **A. Identidad e historial del vehículo** | **PASS** | `vehicles.id` permanece inmutable como identidad del automóvil; `service_requests.vehicle_id` conserva el historial; la venta cierra relaciones previas (`valid_until`) y crea la nueva sin borrar ni reasignar solicitudes históricas; el backfill desde `vehicles.customer_id` usa `legacy_association` y nunca `owner`. |
| **B. Relaciones temporales** | **PASS con observaciones** | `valid_until is null or valid_until > valid_from` validado en SQL (`23514`) y Python; múltiples personas por vehículo y múltiples vehículos por persona permitidos; sin bloqueo por autorización familiar. **Observaciones:** no existe índice único parcial para evitar duplicados de relación activa ni para garantizar un único `is_primary_contact = true` activo por vehículo. |
| **C. Solicitudes de servicio** | **PASS** | Se distinguen `service_requests.customer_id` (solicitante), `service_requests.vehicle_brought_by_customer_id` (quien lleva el vehículo, nullable y opcional) y `service_requests.vehicle_id` (automóvil). No se modificó la semántica de columnas existentes. |
| **D. Seguridad y RLS** | **PASS con observación** | RLS habilitado y privilegios mínimos (`REVOKE ALL` a `public, anon, authenticated`; solo `SELECT` a `authenticated`) verificados con `pgTAP` (`42501` en `INSERT` de `authenticated` y `SELECT` de `anon`). Aislamiento de PII por concesionaria preservado en `customers` (`customers_select_through_own_dealer_brought_by`). Se documenta el rol backend necesario para escrituras transaccionales. |
| **E. Contratos y compatibilidad** | **PASS con observación menor** | Payloads anteriores (`TC-01` a `TC-10`) siguen siendo válidos; `vehicle_brought_by` y `vehicle.vehicle_id` son opcionales; `get_vehicle_technical_history` excluye PII previa. Existe una brecha menor de paridad entre JSON Schema y `assistant_rules.py` en validación de formato UUID/teléfono/correo dentro de `vehicle_brought_by`. |

---

## 2. Hallazgos clasificados

### [MEDIUM] M-01 — Posibles duplicados de relaciones activas por vehículo y persona
- **Archivo y ubicación:**
  - [20261122000500_vehicle_customer_relationships.sql](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/supabase/migrations/20261122000500_vehicle_customer_relationships.sql#L22-L24)
  - [vehicle_relationships.py](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/python/vehicle_relationships.py#L130-L157)
- **Evidencia concreta:** `idx_vcr_active_lookup` se definió como `create index` (no `unique index`) sobre `(vehicle_id, customer_id) where valid_until is null`, y `add_relationship()` en Python tampoco verifica si ya existe una relación activa equivalente (`valid_until is null`) antes de insertar.
- **Recomendación (sin aplicar):** definir si una misma persona puede tener más de una relación activa con el mismo vehículo; de no ser así (o si solo se permite una por `relationship_type`), crear un índice único parcial `uq_vcr_active_vehicle_customer_type` sobre `(vehicle_id, customer_id, relationship_type) where valid_until is null` y validar lo mismo en `add_relationship()`.

### [MEDIUM] M-02 — Regla de `is_primary_contact` único por vehículo no garantizada en BD ni en Python
- **Archivo y ubicación:**
  - [20261122000500_vehicle_customer_relationships.sql](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/supabase/migrations/20261122000500_vehicle_customer_relationships.sql#L13)
  - [vehicle_relationships.py](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/python/vehicle_relationships.py#L130-L157)
- **Evidencia concreta:** la columna `is_primary_contact boolean not null default false` no tiene restricción ni índice único parcial, por lo que pueden coexistir múltiples filas activas (`valid_until is null`) con `is_primary_contact = true` para un mismo `vehicle_id`. En `VehiclePersistenceStore.transfer_vehicle_ownership()` sí se limpia `is_primary_contact = false` al cerrar relaciones, pero `add_relationship()` no desmarca un contacto principal previo si se agrega otro activo.
- **Recomendación (sin aplicar):** si el negocio requiere a lo sumo un contacto principal operativo vigente por vehículo, agregar `create unique index if not exists uq_vcr_one_primary_contact_per_vehicle on public.vehicle_customer_relationships(vehicle_id) where is_primary_contact = true and valid_until is null;` y documentar la regla explícitamente.

### [LOW] L-01 — Visibilidad de `customer_id` históricos en `vehicle_customer_relationships` entre concesionarias distintas
- **Archivo y ubicación:**
  - [20261122000500_vehicle_customer_relationships.sql](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/supabase/migrations/20261122000500_vehicle_customer_relationships.sql#L76-L86)
- **Evidencia concreta:** la política `vehicle_customer_relationships_select_through_own_dealer_requests` autoriza consultar todas las filas de `vehicle_customer_relationships` cuyo `vehicle_id` tenga alguna solicitud en `current_advisor_dealer_id()`. Si un mismo vehículo tuvo servicio en la concesionaria A y luego en la concesionaria B, la concesionaria B no puede leer la PII en `customers` (protegida por `dealer_id` en `service_requests`), pero sí vería el `customer_id` UUID y fechas de vigencia de la relación histórica en `vehicle_customer_relationships`.
- **Recomendación (sin aplicar):** evaluar si en la fase de exposición al asesor la consulta de relaciones debe filtrarse por `valid_until is null` o mediante una vista/RPC que omita `customer_id` de relaciones cerradas asociadas a otra concesionaria.

### [LOW] L-02 — Brecha menor de paridad entre JSON Schema y `validate_assistant_request`
- **Archivo y ubicación:**
  - [assistant-request.schema.json](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/n8n/schemas/assistant-request.schema.json#L59-L70)
  - [assistant_rules.py](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/python/assistant_rules.py#L107-L143)
- **Evidencia concreta:** `assistant-request.schema.json` define `format: "uuid"` para `vehicle.vehicle_id` y `vehicle_brought_by.customer_id`, pero no restringe `{}` con `anyOf`; por su parte, `validate_assistant_request()` sí exige `same_as_customer=true`, `customer_id` o `first_name` en `vehicle_brought_by`, pero solo valida longitud mínima (`>= 8`) para `vehicle.vehicle_id` y no aplica regex UUID/email/teléfono en `vehicle_brought_by`.
- **Recomendación (sin aplicar):** alinear la validación de formato UUID/email/teléfono en `validate_assistant_request()` y agregar `anyOf` en `vehicle_brought_by` dentro de `assistant-request.schema.json`.

---

## 3. Rol necesario en backend n8n para escrituras transaccionales (apartado D.6)

Dado que `anon` y `authenticated` carecen de privilegios `INSERT`/`UPDATE`/`DELETE` en todas las tablas (incluida `vehicle_customer_relationships`), las escrituras futuras desde n8n requerirán:
- Un **RPC SQL transaccional (`SECURITY DEFINER`, `SET search_path = ''`)** con validación de entrada e idempotencia, invocable de forma controlada; y/o
- Una credencial **`service_role`** almacenada **únicamente** en el gestor de credenciales de n8n local (nunca en frontend, Git ni exportaciones JSON) y restringida al workflow de persistencia.

---

## 4. Riesgos pendientes

1. **Sin aplicación ni pruebas en Supabase remoto:** la migración `005` (`20261122000500_vehicle_customer_relationships.sql`) y la `004` siguen pendientes de validación/sincronización controlada en Supabase remoto.
2. **Persistencia n8n aún no conectada a escritura real:** el comportamiento está validado en memoria (`python/vehicle_relationships.py`) y en SQL local (`pgTAP`), pero aún falta el workflow o RPC transaccional que conecte n8n con Supabase en escritura.

---

## 5. Dictamen final

**`APPROVED WITH CONDITIONS`**

La implementación cumple los objetivos funcionales, de compatibilidad y de aislamiento RLS en entorno local (`23/23` Python, `64/64` pgTAP, `git diff --check` limpio). Se recomienda autorizar la integración de esta base local, atendiendo antes de la fase de escritura real en Supabase los hallazgos **M-01** (duplicados activos) y **M-02** (regla de `is_primary_contact` único por vehículo).
