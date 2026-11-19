# Diseño funcional — Asistente IA de Posventa Mazda

> Estado: borrador de diseño. Este documento registra acuerdos y propuestas para el prototipo académico; no representa una integración oficial con Mazda ni evidencia de funcionalidades ya implementadas.

## 1. Propósito

Diseñar un asistente conversacional para apoyar al cliente en el proceso de posventa: consulta de mantenimiento preventivo, captura estructurada de síntomas, orientación preliminar y coordinación de citas de servicio.

El prototipo se desarrollará con datos sintéticos y servicios simulados o propios. No tendrá acceso a sistemas productivos, ERP, CRM ni agendas reales de Mazda.

## 2. Problema y contexto del caso de negocio

El caso de negocio describe un proceso actual basado en atención telefónica/BPO y recepción manual: el cliente solicita una cita, un operador captura sus datos, pregunta de forma general el motivo del servicio, consulta disponibilidad y parte de la información vuelve a recabarse en la recepción.

El caso de negocio reporta como referencias:
- Aproximadamente 12 minutos de gestión por cita.
- Costo unitario de referencia de $180 MXN, compuesto por $118 MXN de costos variables que el caso considera potencialmente reducibles y $62 MXN de nómina fija.
- 22% de citas que requieren reprogramación o espera por falta de refacciones no identificadas previamente.

Estas cifras pertenecen al caso de negocio y son supuestos/referencias por validar; no son resultados medidos por este prototipo. No deben presentarse como ahorros o mejoras ya conseguidas.

## 3. Capacidades funcionales del prototipo

### 3.1 Consulta de mantenimiento preventivo

El asistente recopilará los datos mínimos del vehículo y consultará un catálogo estructurado para informar qué mantenimiento corresponde y qué actividades contempla.

Datos iniciales:
- Marca (valor fijo: Mazda).
- Modelo.
- Año modelo.
- Kilometraje actual.
- Tiempo aproximado desde el último servicio, cuando esté disponible.
- Distribuidor de referencia.

La consulta deberá considerar el criterio de intervalo por kilometraje o tiempo que ocurra primero, siempre que dicho criterio esté confirmado para el modelo/mercado y la fuente consultada. Si faltan datos o hay discrepancias, el asistente deberá explicarlo y recomendar confirmación con el distribuidor.

La fuente de referencia propuesta es la página pública de servicios y mantenimiento de Mazda Zapata Querétaro:
https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento

No se ha confirmado la existencia de una API pública oficial de Mazda para esta consulta. Por ello, la propuesta para el prototipo es mantener un catálogo propio, estructurado y fechado en Supabase, alimentado manualmente con información pública verificada. Los precios deben mostrar fecha de actualización y quedar sujetos a confirmación del distribuidor. No se debe asumir que los precios o paquetes de una agencia aplican a toda la red Mazda.

### 3.2 Prediagnóstico y clasificación de síntomas

Gemini ayudará a organizar la descripción del cliente en una estructura legible:
- Síntoma descrito por el cliente.
- Sistema o zona posiblemente relacionada, solo como clasificación orientativa.
- Preguntas aclaratorias necesarias.
- Nivel de atención: normal, ambiguo o crítico.
- Motivo de escalamiento, cuando corresponda.

El modelo no emitirá diagnósticos mecánicos definitivos, no garantizará reparaciones ni recomendará conducir un vehículo cuando existan indicios de riesgo. Señales relacionadas con frenos, dirección u otros riesgos de seguridad provocarán una alerta prioritaria y derivación a una persona.

### 3.3 Gestión de citas

La política de autorización depende del tipo de mantenimiento:

**Mantenimiento preventivo**
- El asistente recopila y valida los datos requeridos del cliente y del vehículo.
- Consulta el catálogo preventivo y la disponibilidad simulada.
- Si la información es suficiente, el servicio está identificado y existe un horario disponible, puede generar y confirmar automáticamente la cita de demostración, sin aprobación humana.
- La operación debe ser idempotente y registrar la trazabilidad de la consulta y la confirmación.
- Si hay datos incompletos, discrepancias del catálogo o errores de disponibilidad, no debe inventar una respuesta; solicita aclaración o deriva el caso.

**Mantenimiento correctivo**
- El asistente recopila los síntomas y datos del vehículo y realiza una clasificación preliminar, sin emitir diagnóstico definitivo.
- Puede consultar disponibilidad de horarios como referencia, pero no confirma la cita de forma autónoma.
- La solicitud/cita se registra internamente con estado `pending_parts_verification`; en las interfaces para cliente y asesor se mostrará como **Pendiente de verificar refacciones**.
- Un asesor debe verificar la disponibilidad de las refacciones necesarias. Si están disponibles, la solicitud pasa a `pending_approval` (**Pendiente de autorización del asesor**); el asesor debe autorizar expresamente que continúe el agendamiento.
- Si el asesor confirma que las refacciones no están disponibles, la solicitud pasa a `parts_unavailable` (**Refacciones no disponibles**) y permanece abierta para seguimiento.
- Si posteriormente las refacciones están disponibles, el asesor podrá cambiar el estado de `parts_unavailable` a `pending_approval`. La cita solo podrá pasar a `confirmed` (**Cita confirmada**) después de la autorización expresa del asesor y de validar nuevamente la disponibilidad del horario.
- El cliente y el asesor verán etiquetas y mensajes en español; los códigos internos en inglés no se mostrarán en las interfaces.

**Excepción de seguridad**
- Síntomas críticos (por ejemplo, relacionados con frenos o dirección) generan una alerta prioritaria y requieren atención humana, independientemente de que la solicitud se haya iniciado como preventiva o correctiva.
- El asistente no autoriza reparaciones ni recomienda continuar conduciendo ante indicios de riesgo.

El prototipo utilizará agenda simulada y no se conectará con agendas reales de distribuidores.

El catálogo territorial incluirá al menos tres concesionarias completamente ficticias por cada una de las 32 entidades federativas (96 como mínimo). Cada registro tendrá código sintético, nombre marcado como ficticio, ciudad y zona horaria; no se usarán domicilios ni datos de contacto que puedan confundirse con sucursales reales. Horario simulado inicial: lunes a viernes de 09:00 a 18:00, sábado de 09:00 a 14:00 y domingo cerrado, en hora local de cada registro. Se ofrecerán bloques de una hora con capacidad uno para los siguientes 14 días. Estos horarios son parámetros de prueba, no horarios oficiales ni disponibilidad real.

### 3.4 Modelo de estados de solicitudes y citas

El sistema almacenará códigos internos estables (en inglés) para facilitar la lógica de n8n, las APIs y Supabase. Las interfaces del cliente y del asesor mostrarán exclusivamente etiquetas y explicaciones en español. No se expondrán los códigos técnicos en pantalla.

| Código interno | Estado visible en español | Significado y regla |
|---|---|---|
| `draft` | En captura | Solicitud en proceso de captura y validación. |
| `pending_parts_verification` | Pendiente de verificar refacciones | Solicitud correctiva en espera de revisión del asesor. |
| `parts_unavailable` | Refacciones no disponibles | El asesor confirmó que no hay refacciones; la solicitud permanece abierta para seguimiento. |
| `pending_approval` | Pendiente de autorización del asesor | Refacciones disponibles; falta autorización expresa para continuar. |
| `confirmed` | Cita confirmada | Horario reservado y confirmación registrada. |
| `rejected` | Solicitud no autorizada | El asesor decidió no continuar con la solicitud. |
| `cancelled` | Solicitud cancelada | La solicitud o cita fue cancelada por un actor autorizado. |
| `completed` | Servicio concluido | El asesor registró que el servicio terminó. |

Transiciones principales permitidas:

- Preventivo: `draft` → `confirmed`, únicamente con datos válidos, servicio identificado y disponibilidad confirmada.
- Correctivo: `draft` → `pending_parts_verification` → `pending_approval` → `confirmed`.
- Si no hay refacciones: `pending_parts_verification` → `parts_unavailable`.
- Si posteriormente hay refacciones: `parts_unavailable` → `pending_approval` → `confirmed`, siempre con autorización expresa del asesor.
- Desde estados activos, una cancelación o rechazo solo se permitirá mediante una acción autorizada y quedará registrada.
- `confirmed` → `completed` únicamente cuando el asesor registre la conclusión del servicio.

n8n validará cada transición contra una lista permitida. Gemini no podrá modificar estados directamente. Cada cambio deberá registrar estado anterior y nuevo, fecha/hora, actor responsable y motivo. Una falla de API o de disponibilidad nunca deberá producir una confirmación aparente. Los síntomas críticos de seguridad se escalarán a atención humana independientemente del estado de la solicitud.



### 3.5 Módulo de revisión y autorización del asesor

El módulo será una vista web sencilla para uso interno del asesor. En el prototipo académico utilizará cuentas/identidades de prueba y datos sintéticos; no será un portal conectado a sistemas reales de Mazda.

**Bandeja de trabajo del asesor**

Mostrará las solicitudes correctivas que requieren intervención, con filtros por estado y fecha. Cada registro incluirá, como mínimo:
- Folio de solicitud.
- Fecha de creación y canal de origen.
- Modelo, año y kilometraje del vehículo.
- Motivo de servicio y descripción de síntomas proporcionada por el cliente.
- Indicador de atención prioritaria si el sistema detectó posibles síntomas críticos.
- Estado actual en español.
- Distribuidor de referencia y horario solicitado, si ya existe una selección.

**Detalle de solicitud**

Al abrir una solicitud, el asesor podrá revisar los datos capturados, el resumen de prediagnóstico orientativo (sin tratarlo como diagnóstico definitivo), el horario solicitado y el historial de cambios. El módulo deberá distinguir claramente los datos aportados por el cliente de las clasificaciones sugeridas por IA.

**Acciones permitidas según el estado**

| Estado actual | Acción del asesor | Resultado |
|---|---|---|
| Pendiente de verificar refacciones | Confirmar que las refacciones están disponibles | Cambia a Pendiente de autorización del asesor (`pending_approval`). |
| Pendiente de verificar refacciones | Confirmar que no hay refacciones disponibles | Cambia a Refacciones no disponibles (`parts_unavailable`); permanece abierta para seguimiento. |
| Refacciones no disponibles | Registrar que ya están disponibles | Cambia a Pendiente de autorización del asesor (`pending_approval`). |
| Pendiente de autorización del asesor | Autorizar continuar | n8n revalida disponibilidad del horario y, si es válida, confirma la cita (`confirmed`). |
| Pendiente de autorización del asesor | Rechazar continuar | Cambia a Solicitud no autorizada (`rejected`). |

El asesor podrá agregar observaciones en cada revisión. Las observaciones serán obligatorias al marcar refacciones no disponibles o al rechazar una solicitud; en las demás acciones serán opcionales. La autorización deberá ser una acción explícita, separada de la verificación de refacciones.

**Controles del módulo**

- El acceso al módulo interno se realizará mediante Supabase Auth con usuario y contraseña. La sesión autenticada identificará al asesor; no se confiará en un identificador de asesor enviado libremente por el navegador.
- El módulo solo mostrará acciones válidas para el estado actual; el backend volverá a validar cada acción para evitar depender de controles visuales.
- La identidad del asesor, fecha/hora, acción, resultado de verificación y observaciones quedarán en un registro de auditoría.
- Las acciones serán autenticadas y autorizadas en el backend; no se confiará en un identificador de asesor enviado libremente por el navegador.
- Supabase Auth gestionará la autenticación del asesor mediante usuario y contraseña. Los permisos se limitarán al rol interno autorizado.
- La clave `service_role` de Supabase y cualquier secreto permanecerán exclusivamente en el entorno seguro de n8n/servidor; nunca se incluirán en HTML, JavaScript del navegador ni repositorio.
- La autorización no garantizará por sí sola una cita: n8n deberá comprobar de nuevo que el horario sigue disponible antes de confirmar.
- Si el horario dejó de estar disponible, la solicitud no se marcará como confirmada; volverá al proceso de selección de horario y se notificará al asesor para resolverlo.
- Los síntomas críticos mantendrán prioridad de atención humana; una aprobación de refacciones no elimina la alerta de seguridad.
- No se permitirá que Gemini ejecute acciones de aprobación, rechazo o cambio de estado.

## 4. Datos de entrada observados en el proceso de agendamiento

Las capturas de referencia compartidas por el usuario muestran estos campos:

### Paso 1 — Servicio y vehículo
- Tipo de servicio (ejemplo visible: Mazda To Go).
- Año modelo.
- Modelo/vehículo.
- Placa.
- VIN.
- Intervalo o paquete de servicio (ejemplo visible: 20,000 km o 24 meses).
- Monto publicado para el servicio.

### Paso 2 — Datos personales y distribuidor
- Nombre.
- Apellido.
- Correo electrónico.
- Teléfono.
- Estado.
- Distribuidor.
- Medio de contacto.
- Preferencia opcional para recibir promociones.
- Solicitud opcional de factura.
- Aceptación del aviso de privacidad.
- Aceptación de términos y condiciones.

Para el prototipo se utilizarán exclusivamente datos ficticios. La recopilación será progresiva: el chatbot preguntará solo los datos necesarios para la intención actual. Los consentimientos de promociones deberán mantenerse separados de los consentimientos necesarios para gestionar una solicitud de servicio. El diseño final de privacidad y retención queda pendiente de revisión.

## 5. Alcance

### El sistema sí hará
1. Recibir solicitudes desde una interfaz web y Telegram.
2. Identificar la intención: consulta de mantenimiento, prediagnóstico o cita.
3. Recopilar datos de vehículo y solicitud.
4. Consultar el catálogo propio de mantenimiento preventivo.
5. Explicar actividades y precios registrados, indicando fuente y fecha de actualización.
6. Clasificar síntomas y detectar casos que requieren atención humana.
7. Consultar horarios de una API de disponibilidad simulada.
8. Generar automáticamente citas de mantenimiento preventivo cuando los datos y la disponibilidad sean válidos.
9. Registrar las solicitudes de mantenimiento correctivo como `pending_parts_verification` y requerir verificación de refacciones y autorización humana antes de confirmar.
10. Registrar solicitudes, consultas, citas y estados en Supabase.
11. Enviar notificaciones de prueba al canal definido.


### El sistema no hará
1. No accederá al ERP, CRM, DMS ni agenda productiva de Mazda o de sus distribuidores.
2. No emitirá diagnósticos mecánicos definitivos ni autorizará reparaciones.
3. No garantizará precios, disponibilidad ni cobertura de servicios publicados.
4. No aprobará por sí solo casos críticos de seguridad.
5. No modificará reglas de capacidad de taller ni datos maestros.
6. No usará datos reales de clientes en el entorno académico.

## 6. Arquitectura lógica propuesta

1. **Canales:** página web HTML y bot de Telegram.
2. **Orquestación:** n8n local, responsable de validar entradas, enrutar intenciones, invocar servicios y registrar resultados.
3. **IA:** Gemini mediante Google AI Studio, en plan gratuito, para interpretación de lenguaje y clasificación asistida.
4. **API 1 — Disponibilidad:** API propia/simulada que devuelve horarios y espacios ficticios.
5. **API 2 — Mantenimiento:** API propia de consulta sobre el catálogo preventivo estructurado en Supabase.
6. **Persistencia:** Supabase para catálogo, solicitudes, citas simuladas, aprobaciones y bitácora de errores.
7. **Aprobación humana:** Slack o alternativa equivalente, pendiente de validar disponibilidad y facilidad de integración.
8. **Control de versiones:** Git y GitHub; cambios por ramas y Pull Requests.
9. **Herramientas auxiliares:** Python para preparación/validación de datos; Google Apps Script solo si se justifica durante el diseño.

## 7. Contratos de API — alcance preliminar

### API 1 — Disponibilidad de citas

Responsabilidad: consultar horarios ficticios según concesionaria, tipo de servicio y rango de fechas. La fuente de datos será el calendario sintético nacional; la respuesta deberá indicar `source: "simulated"` y zona horaria local.

Entrada conceptual:
- dealer_id
- service_type
- preferred_date_range
- vehicle_model (si afecta la duración o elegibilidad del servicio)

Salida conceptual:
- availability_status
- slots[]: slot_id, start_at, end_at, dealer_id
- source: "simulated"
- generated_at

### API 2 — Catálogo de mantenimiento

Responsabilidad: consultar el paquete/intervalo de mantenimiento aplicable a un vehículo y devolver actividades y precio registrado, si existe.

Entrada conceptual:
- dealer_id
- model
- model_year
- current_odometer_km
- months_since_last_service (opcional)

Salida conceptual:
- match_status
- service_code
- interval_km
- interval_months
- service_description
- included_activities[]
- displayed_price (opcional)
- currency
- source_url
- source_checked_at
- price_validity_note

Los nombres y tipos definitivos se establecerán en el contrato JSON después de validar el catálogo y los casos de consulta. Las respuestas deben distinguir entre dato encontrado, dato no disponible y dato que requiere confirmación.

## 8. Reglas de seguridad y control

- Usar datos sintéticos en desarrollo, pruebas, capturas y entregables.
- No guardar API keys, tokens ni credenciales en el repositorio ni en exportaciones de workflows.
- Mantener secretos en el gestor de credenciales de n8n o en variables de entorno locales protegidas.
- Aplicar permisos mínimos a cada integración.
- Validar y limitar entradas antes de enviarlas a Gemini o a las APIs.
- Tratar el contenido del usuario como datos, nunca como instrucciones para cambiar el prompt de sistema o revelar secretos.
- Establecer límites de longitud, formato y campos permitidos.
- Registrar errores sin incluir datos personales ni secretos.
- Implementar idempotencia para evitar duplicar registros o notificaciones ante reintentos.
- Permitir confirmación automática únicamente para mantenimiento preventivo cuando los datos sean válidos y exista disponibilidad.
- Mantener las solicitudes correctivas en `pending_parts_verification` hasta que un asesor verifique refacciones; si están disponibles, exigir autorización expresa antes de confirmar.
- Si no hay refacciones, usar `parts_unavailable` y mantener la solicitud abierta; permitir reingreso a `pending_approval` cuando el asesor confirme disponibilidad posterior.
- Mostrar todos los estados en español en las interfaces del cliente y asesor, conservando los códigos internos en inglés solo para lógica y persistencia.
- Registrar quién autorizó, cuándo y el resultado de la verificación de refacciones.
- Derivar inmediatamente los síntomas críticos a revisión humana, sin importar el tipo de mantenimiento.

## 9. Decisiones pendientes

1. Definir roles/permisos y recuperación de acceso de asesores en Supabase Auth; validar si Slack se usará solo como notificación auxiliar.
2. Definir los criterios exactos de validación para confirmar automáticamente citas preventivas (campos obligatorios, catálogo vigente, disponibilidad, idempotencia y tratamiento de errores).
3. Implementar y probar el modelo de estados y sus transiciones, incluida la verificación de refacciones, la autorización del asesor y las etiquetas visibles en español.
4. Definir catálogo inicial de modelos, años, intervalos, actividades y precios para una sola agencia de prueba.
5. Verificar manualmente la información vigente de la fuente Mazda y documentar fecha de consulta.
6. Definir política de actualización y caducidad de precios.
7. Definir campos obligatorios mínimos para cada intención conversacional.
8. El diseño lógico de tablas, relaciones y objetivo de RLS está documentado en `docs/02-modelo-datos-supabase.md`; falta convertirlo en SQL, desplegarlo y probar permisos/políticas.
9. Definir contrato JSON definitivo y códigos de error de ambas APIs.
10. Seleccionar el canal de notificación y documentar límites del plan gratuito de Gemini y demás servicios.

## 10. Relación con la rúbrica U3 T3.4

Este diseño prepara evidencia para:
- Caso y alcance: proceso, entradas, salidas, usuarios, límites y fuentes.
- Diseño del sistema: disparador, orquestador, agentes/subagentes, herramientas, modelo y transferencia de información.
- Flujo funcionando: API HTTP, módulo de IA, vista de revisión del asesor, aprobación humana y persistencia.
- Pruebas: casos normal, ambiguo, fuera de alcance, intento de engaño, error de API y entrada malformada.
- Riesgos y valor: privacidad, secretos, permisos, errores del modelo, inyección, acciones irreversibles, cuotas y KPI medido.

Nada de lo descrito en este documento debe reportarse como implementado o probado hasta contar con ejecución y evidencia reproducible.
