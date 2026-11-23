# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `5ce2ad926fe4e6095e50175aae8216952ff44094` (`feat: add vehicle-customer relationship model`)
- **Estado de `HEAD`:** limpio respecto al commit anterior; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones aditivas locales `005` (`20261122000500_vehicle_customer_relationships.sql`) y `006` (`20261122000600_vehicle_relationships_hardening.sql`) con índices `M-01`/`M-02` y política RLS `L-01`.
- Contratos [`n8n/schemas/assistant-request.schema.json`](../n8n/schemas/assistant-request.schema.json) y [`assistant-response.schema.json`](../n8n/schemas/assistant-response.schema.json) actualizados con paridad de validación (`L-02`) y compatibilidad retroactiva.
- Lógica espejo y pruebas Python (`26/26 PASS` en `0.020s`) y pruebas locales `pgTAP` (`73/73 PASS` en `3` archivos).
- Reportes QA en `evidence/qa/vehicle-relationships-*.md` y documentación técnica en [`docs/arquitectura/n8n-request-persistence-model.md`](arquitectura/n8n-request-persistence-model.md).

## Siguiente tarea autorizable

**Commit local de la integración completa del Orquestador (`8.3.1` + `8.3.2` + `8.3.4` + `8.3.5` + `8.3.6`) en `feat/n8n-request-persistence`**

1. **Evidencia endurecida y prueba controlada completada (`TAREA 8.3.5` y `8.3.6`):** `0Vb7ADxHr6UglI59` (`23` nodos, `active: false`) exige 5 condiciones simultáneas (`appointment_id`, `slot_id`, `confirmation_code`, `appointment_status === "confirmed"`, `confirmed_at`) para `outcome: "confirmed"`; validado tanto con las 8 ejecuciones reales en Supabase local (`exec 139`, `141`, `143`, `145`, `147`, `149`, `151`, `152`) como con los 5 casos controlados de evidencia incompleta (`ALL_5_ASSERTIONS_PASSED`, sin escrituras ni notificaciones reales). Dictamen: **`APTO PARA COMMIT`**.
2. **Siguiente paso inmediato:** crear el commit local autorizado con los 5 archivos modificados en `feat/n8n-request-persistence` (sin `push` ni `PR`).
3. **Siguiente hito funcional:** integrar la reserva real de `appointments` / `availability_slots` y el flujo de aprobación humana (`02`).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
