# Decisión de arquitectura: personas, vehículos e historial permanente

**Estado:** Acordada para el prototipo.  
**Rama de trabajo:** `feat/n8n-request-persistence`.  
**Alcance:** modelo lógico y guía de implementación; no implica que la migración o integración estén implementadas.

## 1. Decisión principal

La identidad del automóvil debe ser independiente de las personas que lo poseen, utilizan, llevan al taller o solicitan servicios.

- `customers.id` identifica a una persona.
- `vehicles.id` identifica permanentemente a un automóvil dentro del prototipo.
- La relación persona–vehículo se registra en una entidad asociativa temporal: `vehicle_customer_relationships`.
- `service_requests.vehicle_id` es la referencia estable para conservar el historial técnico del automóvil.
- Una persona puede estar relacionada con varios vehículos y un vehículo puede tener varias personas relacionadas al mismo tiempo.
- No se utilizará `customer_groups` como entidad central para este caso.
- No se requiere autorización especial para que una persona relacionada solicite o gestione una cita para el vehículo.

## 2. Separación de conceptos

No asumir que quien registra, solicita o lleva un vehículo es necesariamente su propietario.

| Concepto | Representación |
|---|---|
| Persona que solicita la cita | `service_requests.customer_id` (conservar el significado actual: cliente/contacto que realiza la solicitud) |
| Vehículo al que corresponde el servicio | `service_requests.vehicle_id` |
| Persona que físicamente lleva el vehículo | Nuevo campo opcional `service_requests.vehicle_brought_by_customer_id` |
| Relación vigente de una persona con un vehículo | `vehicle_customer_relationships` |
| Historial técnico | Solicitudes, citas y eventos relacionados mediante el mismo `vehicle_id` |

Si quien solicita la cita y quien lleva el automóvil son la misma persona, ambos campos pueden contener el mismo `customer_id`. Si todavía no se conoce quién lo llevará, `vehicle_brought_by_customer_id` puede ser nulo y completarse después.

## 3. Tabla propuesta: vehicle_customer_relationships

Campos mínimos propuestos:

| Campo | Tipo conceptual | Regla |
|---|---|---|
| `id` | UUID | PK |
| `vehicle_id` | UUID | FK a `vehicles.id`, obligatorio |
| `customer_id` | UUID | FK a `customers.id`, obligatorio |
| `relationship_type` | TEXT/ENUM | Tipo de relación documentado |
| `valid_from` | TIMESTAMPTZ | Inicio de vigencia |
| `valid_until` | TIMESTAMPTZ nullable | Nulo mientras siga vigente |
| `is_primary_contact` | BOOLEAN | Indica contacto principal operativo; no prueba propiedad |
| `created_at` | TIMESTAMPTZ | Auditoría |

Tipos iniciales sugeridos: `owner`, `regular_driver`, `family_member`, `contact`, `legacy_association`. No crear roles o permisos de autorización: esta relación es informativa/operativa y no bloquea solicitudes.

Puede haber varias relaciones vigentes para un vehículo (por ejemplo, propietario, cónyuge y conductor habitual). El modelo no debe imponer que todas las personas relacionadas sean propietarias. Si el negocio exige un solo propietario vigente, esa regla deberá definirse y validarse explícitamente; no inferirla a partir de teléfono, apellido, domicilio o de `vehicles.customer_id`.

## 4. Venta o cambio de propietario

Al vender un automóvil:

1. No crear un vehículo nuevo si se trata del mismo automóvil.
2. Conservar el mismo `vehicles.id`.
3. Establecer `valid_until` en las relaciones anteriores que dejaron de aplicar.
4. Crear la relación del nuevo propietario con `valid_from` correspondiente.
5. Conservar las relaciones que sigan siendo válidas solo cuando se confirme que continúan (no mantenerlas automáticamente).
6. No actualizar, borrar ni reasignar las solicitudes, citas o servicios históricos.
7. Las solicitudes futuras registran a las personas actuales que las realizan o llevan el vehículo.

Ejemplo: el padre solicita el mantenimiento en 2024, la madre lleva el automóvil en 2025 y una nueva propietaria lo compra en 2026. Los tres eventos permanecen asociados al mismo `vehicle_id`; cada evento conserva quién participó en ese momento.

## 5. Historial y privacidad

- El historial técnico del vehículo permanece asociado al automóvil.
- El cambio de propietario no transfiere automáticamente datos personales del cliente anterior, conversaciones, teléfonos, correos ni notas privadas.
- La consulta del historial por un nuevo contacto debe limitarse a la información técnica que la política del prototipo permita mostrar.
- Mantener el aislamiento RLS por concesionaria existente. No ampliar permisos de lectura ni escritura por implementar esta relación.
- No usar datos reales de clientes o vehículos; el prototipo usa datos sintéticos.

## 6. Compatibilidad con el esquema actual

La migración inicial actual contiene:

- `customers`.
- `vehicles.customer_id NOT NULL REFERENCES customers(id)`.
- `service_requests.customer_id NOT NULL REFERENCES customers(id)`.
- `service_requests.vehicle_id NOT NULL REFERENCES vehicles(id)`.

Reglas de transición:

1. No eliminar ni renombrar columnas existentes en esta etapa.
2. Mantener `service_requests.customer_id` con su significado actual de persona que realiza/representa la solicitud; documentarlo en el código y contratos.
3. Mantener temporalmente `vehicles.customer_id` por compatibilidad. No interpretarlo como propietario legal ni como relación exclusiva vigente; es una asociación histórica/legacy del registro original.
4. Al poblar `vehicle_customer_relationships` desde `vehicles.customer_id`, usar `legacy_association`, nunca `owner`, salvo que exista evidencia explícita de propiedad.
5. Agregar `vehicle_brought_by_customer_id` como FK nullable a `customers.id` en una migración aditiva.
6. Crear índices para búsquedas por `vehicle_id`, `customer_id` y vigencia.
7. Revisar y adaptar políticas RLS y privilegios mínimos antes de exponer la tabla; no asumir que habilitar RLS por sí solo configura acceso seguro.
8. No ejecutar migraciones contra Supabase remoto en esta tarea.

## 7. Reglas de identificación

- El teléfono normalizado E.164 es obligatorio y único en `public.customers.phone` (`uq_customers_phone_e164`), pero sigue sin ser PK ni prueba suficiente de propiedad del vehículo.
- La coincidencia de `first_name` y `last_name` **no demuestra identidad**: en solicitudes públicas sin `customer_id` verificado, si el teléfono ya existe, se rechaza con `409 PHONE_ALREADY_REGISTERED` sin revelar datos del titular.
- No fusionar personas automáticamente por teléfono, correo, apellido o domicilio.
- No fusionar vehículos automáticamente por placa o VIN no verificados.
- El `vehicle_id` interno es la referencia estable del historial; los identificadores externos sirven para ayudar a reconocer el automóvil, sujetos a validación.

## 8. Pruebas obligatorias

1. Una persona relacionada con dos vehículos.
2. Dos o más personas relacionadas simultáneamente con el mismo vehículo.
3. Persona A solicita cita y persona B lleva el vehículo.
4. La misma persona solicita y lleva el vehículo.
5. Solicitud sin conocer todavía quién llevará el vehículo.
6. Venta del vehículo: cerrar relaciones anteriores y registrar nuevo propietario sin cambiar `vehicle_id`.
7. Verificar que solicitudes, citas y eventos históricos siguen asociados al mismo automóvil.
8. Verificar que el nuevo contacto no obtiene automáticamente teléfonos, correos o conversaciones del cliente anterior.
9. Verificar que RLS y aislamiento entre concesionarias no se debilitan.
10. Reintento idempotente de una solicitud no duplica clientes, vehículos ni solicitudes.

## 9. No objetivos

- No implementar grupos familiares como entidad obligatoria.
- No implementar autorizaciones para que un familiar pueda solicitar una cita.
- No inferir propiedad legal.
- No transferir datos personales entre propietarios.
- No cambiar ni borrar el historial de servicio al cambiar las relaciones.
- No integrar sistemas productivos de Mazda.

Esta decisión debe reflejarse en el esquema SQL, contratos JSON, flujo de persistencia, pruebas y documentación antes de implementar escrituras reales.