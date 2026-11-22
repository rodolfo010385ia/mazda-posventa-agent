# Instrucciones para Antigravity — Modelo persona–vehículo e historial permanente

Actúa como agente de desarrollo del repositorio `mazda-posventa-agent`. Implementa de forma incremental la decisión documentada en `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md`.

## 0. Condiciones de seguridad y Git

- Trabaja exclusivamente en `feat/n8n-request-persistence`.
- No trabajes en `main`, no hagas merge, no crees PR, no hagas push ni commits salvo autorización explícita posterior.
- Antes de editar: ejecuta `git status --short --branch`, `git branch --show-current`, `git log -1 --oneline`, `git fetch origin` y compara la rama local/remota.
- Si hay cambios locales, archivos sin seguimiento, divergencia inesperada o una rama remota que no coincide con la base esperada, DETENTE y reporta; no sobrescribas ni hagas reset.
- Si la rama remota se acaba de crear con los documentos de arquitectura, integra esos documentos de forma segura en la rama local sin perder cambios del usuario. No hagas reset --hard.
- Base histórica conocida: `917f45c07c70bb25dd461bb8d0425b0d0f828b86`. Verifica el estado real antes de asumirla.
- No ejecutes SQL ni migraciones en Supabase remoto. No hagas INSERT/UPDATE/DELETE remotos.
- No actives workflows n8n. No cambies workflows existentes de solo lectura u orquestación salvo que sea imprescindible y se autorice.
- No incluyas credenciales, JWT, service_role, API keys, tokens ni datos personales reales en archivos, exportaciones, capturas o logs.

## 1. Leer antes de implementar

Revisa:
- `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md`
- `docs/DECISIONES_TECNICAS.md`
- `docs/ROADMAP.md`
- `supabase/migrations/20261119000100_initial_schema.sql`
- Migraciones posteriores `002`–`004`.
- `n8n/schemas/assistant-request.schema.json` y `assistant-response.schema.json`.
- Contratos y workflow de persistencia que ya existan en la rama.
- Pruebas Python y fixtures relacionados con clientes, vehículos y solicitudes.

No supongas que la documentación está sincronizada con la base remota: contrasta migraciones versionadas y documenta diferencias. No modifiques migraciones históricas.

## 2. Modelo de datos requerido

La identidad del vehículo debe ser permanente e independiente de sus personas relacionadas.

### A. Tabla asociativa temporal

Prepara una nueva migración aditiva que cree `public.vehicle_customer_relationships` con:

- `id uuid primary key default gen_random_uuid()`
- `vehicle_id uuid not null references public.vehicles(id)`
- `customer_id uuid not null references public.customers(id)`
- `relationship_type text not null`, con valores controlados y documentados: `owner`, `regular_driver`, `family_member`, `contact`, `legacy_association`
- `valid_from timestamptz not null default now()`
- `valid_until timestamptz null`
- `is_primary_contact boolean not null default false`
- `created_at timestamptz not null default now()`
- CHECK: `valid_until is null or valid_until > valid_from`
- Índices útiles por vehículo, persona y vigencia.

Permitir varias personas relacionadas al mismo vehículo simultáneamente y una persona relacionada con varios vehículos. No crear una tabla `customer_groups`.

No agregues una restricción que obligue a que cada vehículo tenga exactamente un propietario vigente sin justificarla y documentarla. No uses `is_primary_contact` como prueba de propiedad.

### B. Compatibilidad del esquema actual

- No eliminar `vehicles.customer_id`; conservarlo por compatibilidad como asociación legacy/contacto original, no como propietario exclusivo.
- Si se hace backfill desde `vehicles.customer_id`, insertar `relationship_type = 'legacy_association'`; nunca asumir `owner`.
- Mantener `service_requests.customer_id` como persona que realiza/representa la solicitud.
- Agregar a `service_requests` `vehicle_brought_by_customer_id uuid null references public.customers(id)`, en una migración aditiva, para registrar quién lleva físicamente el vehículo.
- No crear un campo duplicado `requested_by_customer_id` si `service_requests.customer_id` ya representa a quien solicita. Documenta el significado en esquema, contratos y código.
- Si los contratos de entrada necesitan expresar ambas personas, usar nombres inequívocos y mantener compatibilidad; el campo de quien lleva el vehículo es opcional.
- No modificar ni reasignar solicitudes/citas históricas.

### C. Seguridad

- Mantener RLS y mínimo privilegio. Inspeccionar las políticas y grants existentes antes de proponer los de la nueva tabla.
- La relación no crea autorizaciones: no bloquear solicitudes por ser familiar, conductor o contacto.
- No conceder escritura directa a `anon` ni `authenticated`.
- Si la persistencia se realiza mediante RPC, mantener validación de entrada, control de idempotencia, transacción, permisos explícitos y `search_path` fijo cuando aplique.
- No usar `service_role` en frontend, repositorio ni logs. La credencial privilegiada, si se requiere, solo puede existir en n8n local y fuera de exportaciones.

## 3. Lógica de negocio

Implementa y documenta estas reglas:

1. Una persona puede relacionarse con varios vehículos.
2. Un vehículo puede tener varias personas relacionadas al mismo tiempo.
3. Cualquier persona registrada puede solicitar servicio para el vehículo sin flujo de autorización familiar.
4. La solicitud conserva quién la hizo mediante `service_requests.customer_id`.
5. La persona que lleva el vehículo se registra en `vehicle_brought_by_customer_id` cuando se conoce; puede ser distinta o nula.
6. El historial de servicio siempre se consulta por `vehicle_id`, no por la relación vigente con una persona.
7. En una venta, cerrar las relaciones que dejaron de aplicar y crear las nuevas; nunca cambiar el `vehicle_id` ni reasignar registros históricos.
8. Los datos personales, conversaciones y notas privadas del cliente anterior no se transfieren automáticamente al nuevo contacto.
9. Teléfono E.164 ayuda a buscar clientes, pero no es PK, no es único global y no prueba identidad/propiedad.
10. No fusionar clientes por teléfono/email/apellido/domicilio ni vehículos por placa/VIN no verificados.

## 4. Pruebas

Añade pruebas automatizadas deterministas para:
- Una persona con dos vehículos.
- Dos o más personas con un mismo vehículo.
- Solicitante distinto de quien lleva el vehículo.
- Solicitante igual a quien lleva el vehículo.
- Persona que lleva el vehículo aún desconocida.
- Venta y cambio de relaciones conservando el mismo `vehicle_id`.
- Historial histórico intacto después de la venta.
- No transferencia de datos personales del anterior cliente.
- Aislamiento RLS por concesionaria y privilegios mínimos.
- Idempotencia y reintentos sin duplicados.
- Compatibilidad de payloads anteriores o rechazo controlado y documentado si el contrato debe versionarse.

Incluye fixtures sintéticos. No afirmes que una prueba pasó si solo existe validación estática.

## 5. Documentación a actualizar

- `docs/DECISIONES_TECNICAS.md`: agregar la decisión confirmada y su estado real de implementación.
- `docs/ROADMAP.md`: agregar tarea de relación temporal persona–vehículo y separar diseño, migración local, pruebas y futura validación remota.
- Documento de persistencia y contratos afectados.
- `README.md` si corresponde, enlazando la decisión.
- Añadir reporte de pruebas con PASS/FAIL/BLOCKED y distinguir estático, local y remoto.

## 6. Entregables esperados

Al terminar, no hagas commit ni push. Devuelve:

1. Rama y SHA base.
2. `git status --short`.
3. Archivos creados/modificados.
4. Resumen de migración propuesta y compatibilidad.
5. Contratos y workflows afectados.
6. Pruebas ejecutadas con comandos y resultados exactos.
7. Pruebas pendientes/BLOCKED.
8. Riesgos o decisiones que requieren confirmación.
9. Confirmación explícita de que no se ejecutaron migraciones remotas, escrituras remotas ni activaciones n8n.

Si descubres que el flujo actual de persistencia no permite aplicar el modelo sin alterar contratos o semántica ya utilizada, detente antes de introducir un cambio incompatible y presenta una propuesta concreta.