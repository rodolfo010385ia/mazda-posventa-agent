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
- La solicitud/cita se registra con estado `pending_parts_verification` (pendiente de verificación de refacciones).
- Un asesor debe verificar la disponibilidad de las refacciones necesarias y autorizar expresamente que continúe el agendamiento.
- Después de la autorización, el flujo podrá confirmar la cita y notificar al cliente. Si las refacciones no están disponibles, el caso permanece pendiente o se reprograma según la decisión del asesor.

**Excepción de seguridad**
- Síntomas críticos (por ejemplo, relacionados con frenos o dirección) generan una alerta prioritaria y requieren atención humana, independientemente de que la solicitud se haya iniciado como preventiva o correctiva.
- El asistente no autoriza reparaciones ni recomienda continuar conduciendo ante indicios de riesgo.

El prototipo utilizará agenda simulada y no se conectará con agendas reales de distribuidores.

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

Responsabilidad: consultar horarios ficticios según distribuidor, tipo de servicio y rango de fechas.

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
- Mantener las citas correctivas en `pending_parts_verification` hasta que un asesor verifique refacciones y autorice expresamente la continuación.
- Registrar quién autorizó, cuándo y el resultado de la verificación de refacciones.
- Derivar inmediatamente los síntomas críticos a revisión humana, sin importar el tipo de mantenimiento.

## 9. Decisiones pendientes

1. Confirmar el mecanismo de aprobación: Slack u otra alternativa accesible en plan gratuito.
2. Definir los criterios exactos de validación para confirmar automáticamente citas preventivas (campos obligatorios, catálogo vigente, disponibilidad, idempotencia y tratamiento de errores).
3. Definir los estados y transiciones de las citas correctivas, incluida la verificación de refacciones y la autorización del asesor.
4. Definir catálogo inicial de modelos, años, intervalos, actividades y precios para una sola agencia de prueba.
5. Verificar manualmente la información vigente de la fuente Mazda y documentar fecha de consulta.
6. Definir política de actualización y caducidad de precios.
7. Definir campos obligatorios mínimos para cada intención conversacional.
8. Diseñar el esquema de tablas y políticas de acceso de Supabase, incluyendo estado de verificación de refacciones y datos de autorización.
9. Definir contrato JSON definitivo y códigos de error de ambas APIs.
10. Seleccionar el canal de notificación y documentar límites del plan gratuito de Gemini y demás servicios.

## 10. Relación con la rúbrica U3 T3.4

Este diseño prepara evidencia para:
- Caso y alcance: proceso, entradas, salidas, usuarios, límites y fuentes.
- Diseño del sistema: disparador, orquestador, agentes/subagentes, herramientas, modelo y transferencia de información.
- Flujo funcionando: API HTTP, módulo de IA, aprobación humana y persistencia.
- Pruebas: casos normal, ambiguo, fuera de alcance, intento de engaño, error de API y entrada malformada.
- Riesgos y valor: privacidad, secretos, permisos, errores del modelo, inyección, acciones irreversibles, cuotas y KPI medido.

Nada de lo descrito en este documento debe reportarse como implementado o probado hasta contar con ejecución y evidencia reproducible.
