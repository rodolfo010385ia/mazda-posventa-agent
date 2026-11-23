# Modelo de Persistencia y Contratos — Relaciones Persona–Vehículo e Historial Permanente

> Prototipo académico con datos 100% sintéticos. Documenta la implementación incremental en la rama `feat/n8n-request-persistence` de la decisión [`docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md`](../DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md).

## 1. Migración aditiva (`supabase/migrations/20261122000500_vehicle_customer_relationships.sql`)

- **Tabla `public.vehicle_customer_relationships`**:
  - `id` (`uuid` PK), `vehicle_id` (`uuid` FK a `public.vehicles`), `customer_id` (`uuid` FK a `public.customers`), `relationship_type` (`owner`, `regular_driver`, `family_member`, `contact`, `legacy_association`), `valid_from` (`timestamptz`), `valid_until` (`timestamptz` nullable con `CHECK (valid_until is null or valid_until > valid_from)`), `is_primary_contact` (`boolean`, solo operativo), `created_at`.
  - Índices por `(vehicle_id, valid_until)`, `(customer_id, valid_until)` e índice parcial activo `(vehicle_id, customer_id) where valid_until is null`.
- **Compatibilidad con `vehicles` y `service_requests`**:
  - `vehicles.customer_id` se conserva sin cambios como asociación legacy/contacto original.
  - `service_requests.customer_id` conserva el significado de persona que realiza o representa la solicitud.
  - Se agrega `service_requests.vehicle_brought_by_customer_id` (`uuid` nullable FK a `public.customers`) para registrar quién lleva físicamente el vehículo (puede ser distinto del solicitante, igual o `null`).
  - Backfill conservador e idempotente desde `vehicles.customer_id` insertando `relationship_type = 'legacy_association'` (nunca `owner`).
- **Seguridad (RLS y privilegios mínimos)**:
  - RLS habilitado en `vehicle_customer_relationships`.
  - `REVOKE ALL` a `public`, `anon` y `authenticated`; `GRANT SELECT` únicamente a `authenticated`.
  - Política `vehicle_customer_relationships_select_through_own_dealer_requests` (endurecida en `20261122000600_vehicle_relationships_hardening.sql`): restringida a relaciones cuyo `vehicle_id` y `customer_id` participen como solicitante o portador en `service_requests` de `public.current_advisor_dealer_id()`, evitando exponer relaciones históricas o de otros clientes entre concesionarias distintas.
  - Política aditiva `customers_select_through_own_dealer_brought_by` para que el asesor de la concesionaria vea también a quien lleva físicamente el vehículo en solicitudes de su propia concesionaria.

## 1b. Endurecimiento de integridad temporal (`supabase/migrations/20261122000600_vehicle_relationships_hardening.sql`)

- **Definición de relación activa:** registro en `public.vehicle_customer_relationships` con `valid_until IS NULL`.
- **Decisión pendiente para el futuro RPC transaccional:** el RPC de escritura (`SECURITY DEFINER`, `SET search_path = ''`) deberá validar que `valid_from` no se programe en el futuro (`valid_from <= now()`) ni se cierre con `valid_until > now()` mientras la condición de relación activa siga siendo `valid_until IS NULL`.
- **M-01 (sin duplicados activos):** índice único parcial `uq_vcr_active_vehicle_customer_type` sobre `(vehicle_id, customer_id, relationship_type) WHERE valid_until IS NULL`. Permite crear una nueva relación equivalente después de cerrar la anterior (`valid_until IS NOT NULL`).
- **M-02 (a lo sumo un contacto principal activo por vehículo):** índice único parcial `uq_vcr_one_primary_contact_per_vehicle` sobre `(vehicle_id) WHERE is_primary_contact = true AND valid_until IS NULL`. No exige que todo vehículo tenga contacto principal y permite el relevo al cerrar la relación previa.

## 2. Contratos JSON (`n8n/schemas/`)

- [`assistant-request.schema.json`](../../n8n/schemas/assistant-request.schema.json):
  - `customer`: persona que realiza o representa la solicitud (`service_requests.customer_id`).
  - `vehicle_brought_by` (opcional, compatible con payloads anteriores): permite indicar `same_as_customer`, `customer_id` o datos mínimos (`first_name`, `last_name`, `email`, `phone`) de quien lleva físicamente el vehículo.
  - `vehicle.vehicle_id` (opcional, UUID): permite referenciar la identidad permanente de un vehículo existente.
- [`assistant-response.schema.json`](../../n8n/schemas/assistant-response.schema.json):
  - `data` documenta que puede devolver identificadores operativos sanitizados (`vehicle_id`, `customer_id`, `vehicle_brought_by_customer_id`) sin exponer PII de clientes anteriores.

## 3. Reglas deterministas de negocio (`python/vehicle_relationships.py` y `python/assistant_rules.py`)

1. Una persona puede relacionarse con múltiples vehículos y un vehículo con múltiples personas vigentes.
2. Cualquier persona registrada puede solicitar servicio sin autorización familiar.
3. En una venta o cambio de propietario se cierran las relaciones anteriores (`valid_until`), se crea la nueva relación `owner` y **nunca** se modifica `vehicles.id` ni se reasignan `service_requests`, citas o eventos históricos.
4. El historial técnico se consulta por `vehicle_id` bajo aislamiento de concesionaria y **sin transferir** teléfonos, correos, notas privadas ni conversaciones de clientes anteriores.
5. El teléfono normalizado E.164 (`normalize_phone_e164`) es obligatorio y único en `public.customers.phone` (`uq_customers_phone_e164`); en solicitudes sin `customer_id` verificado, un teléfono ya registrado devuelve `409 PHONE_ALREADY_REGISTERED` sin revelar PII y sin coincidencia por nombre/apellido.
6. Los reintentos con el mismo `idempotency_key` se evalúan **antes** del conflicto telefónico y devuelven la solicitud existente sin duplicar `customers`, `vehicles` ni `service_requests` (o `409 IDEMPOTENCY_CONFLICT` si el payload cambia).

## 4. RPC transaccional y auditoría (`supabase/migrations/20261122000700_create_service_request_rpc.sql`)

- **`public.normalize_phone_e164(text)`:** función `IMMUTABLE` determinista que normaliza a `^\+[1-9][0-9]{7,14}$` (incluyendo nacionales México de 10 dígitos a `+52` y prefijos `00`).
- **Pre-validación histórica:** antes de `NOT NULL` y `uq_customers_phone_e164` sobre `public.customers.phone`, aborta si existen teléfonos nulos, inválidos o duplicados sin fusionar ni corregir automáticamente.
- **`public.create_service_request(p_payload jsonb)`:** `SECURITY DEFINER`, `SET search_path = ''`, ejecutable solo por `service_role`. Valida `valid_from <= now()`, privacidad, idempotencia (`request_payload_hash` + `pg_advisory_xact_lock`), unicidad de teléfono y rollback atómico ante errores.
- **`public.update_customer_phone(...)` y `public.customer_phone_audit`:** actualización controlada de teléfono con rechazo `409 PHONE_ALREADY_REGISTERED` y bitácora de auditoría.
