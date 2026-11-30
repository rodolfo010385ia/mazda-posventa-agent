# Instrucciones para agentes y colaboradores

## Propósito y fuente de verdad
Este repositorio contiene un prototipo académico de asistente IA para procesos de posventa Mazda. No es una integración oficial ni debe conectarse a sistemas productivos de Mazda.

## Memoria compartida entre agentes
- Al inicio de cada sesión, lee `Memory.md` si existe; úsalo junto con `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md` y `docs/DECISIONES_TECNICAS.md` para recuperar continuidad.
- Antes de terminar cada sesión de trabajo, actualiza `Memory.md` con decisiones justificadas, resultados comprobados, errores y próximos pasos concretos. Distingue lo implementado, probado, simulado, pendiente y bloqueado.
- Mantén `Memory.md` en un máximo absoluto de 100 líneas y nunca incluyas secretos, credenciales, datos personales ni información sensible.
- Estas reglas aplican a Codex, Antigravity y cualquier agente o colaborador, sin depender del proveedor.

Antes de proponer cambios o escribir código:
1. Lee este archivo completo.
2. Lee `docs/PROJECT_STATUS.md` para conocer el punto exacto del proyecto.
3. Consulta `docs/ROADMAP.md` y `docs/DECISIONES_TECNICAS.md`.
4. Revisa el código y los archivos existentes antes de crear o reemplazar algo.

Si una conversación contradice el estado documentado, no inventes avances: señala la diferencia y pide validación. Los archivos del repositorio son la fuente compartida de continuidad entre ChatGPT, Google Antigravity y cualquier colaborador.

## Entorno de desarrollo
- Sistema del usuario: macOS con procesador Intel (arquitectura x86_64).
- IDE/agente de desarrollo: Google Antigravity.
- Tutoría, análisis de arquitectura y revisión: ChatGPT.
- Control de versiones y respaldo: Git + GitHub.
- No asumas Apple Silicon/ARM64. Comprueba compatibilidad de herramientas y dependencias con macOS Intel antes de recomendar instalaciones o imágenes de contenedor.

## Arquitectura acordada
- Canales: portal web HTML y Telegram.
- Orquestación: n8n ejecutado localmente.
- IA: Gemini mediante Google AI Studio, plan gratuito.
- Aprobación humana: Slack.
- Persistencia principal: Supabase.
- Python y Google Apps Script: auxiliares, solo cuando exista una necesidad concreta.
- Datos: exclusivamente sintéticos para el prototipo.

No cambies una decisión confirmada sin explicar motivo, alternativas, costo/limitaciones e impacto, y registrar la decisión en `docs/DECISIONES_TECNICAS.md`.

## Límites funcionales y de seguridad
- El asistente no emite diagnósticos mecánicos definitivos.
- Síntomas críticos o señales de riesgo se escalan a una persona.
- No ejecutar confirmaciones de citas ni acciones sensibles sin aprobación humana explícita en Slack.
- No almacenar datos personales reales.
- Nunca incluir secretos, tokens, API keys, contraseñas, archivos `.env` o credenciales en Git.
- Los puntajes de confianza del LLM son señales orientativas, no probabilidades calibradas.
- No presentar estimaciones como resultados medidos.
- Validar entradas, salidas y respuestas externas; contemplar timeouts, límites de cuota, errores HTTP y respuestas malformadas.

## Flujo Git obligatorio
- `main` es la rama estable.
- No trabajar directamente ni hacer commits directos a `main`.
- Cada cambio se realiza en una rama por funcionalidad/tarea, creada desde `main` actualizado.
- Convención: `feature/<tema>`, `fix/<tema>`, `docs/<tema>`, `test/<tema>`.
- Ejemplos: `feature/supabase-schema`, `feature/telegram-validation`, `fix/gemini-timeout`, `docs/project-governance`.
- Abrir Pull Request hacia `main`; revisar diferencias, pruebas, riesgos y documentación antes de integrar.
- No sobrescribir trabajo ajeno ni hacer force-push salvo autorización expresa.
- Commits pequeños y descriptivos, preferentemente con prefijos `docs:`, `feat:`, `fix:`, `test:`, `chore:`.

## Política obligatoria DEV primero, promoción después
- Toda corrección o funcionalidad nueva se implementa y valida primero en `DEV` local: Supabase local, n8n DEV (`:5678`), FastAPI (`:8000`), worker/outbox y Web (`:4173`), además de mocks o simuladores necesarios. Usar exclusivamente datos sintéticos.
- `TEST` es un ambiente estable. Ningún agente puede editar workflows, activar o publicar flujos, aplicar migraciones/seeds, desplegar código, resetear datos ni ejecutar scripts dirigidos a `TEST` sin autorización explícita del usuario para esa promoción concreta. No inferir seguridad del nombre de una variable o ambiente.
- Promover solo después de que el mismo cambio haya pasado las validaciones pertinentes en DEV. Antes de una promoción, presentar el SHA, diff, evidencia, migraciones, impacto y plan de reversa; luego promover ese mismo SHA y verificarlo. Un push a una rama de funcionalidad no equivale a autorización para desplegar.
- El trabajo puede continuar por turnos y entre agentes distintos según disponibilidad de contexto/tokens. Cada agente debe leer `Memory.md` y los documentos de estado; no debe pedir que se reconstruya lo ya registrado.
- En cada relevo, registrar en `Memory.md` (máximo 100 líneas) y `docs/PROJECT_STATUS.md`: fecha, objetivo, rama y HEAD vigente, archivos modificados y trabajo local preservado, qué se implementó y probó con comandos/resultados, qué no se ejecutó, estado de DEV y TEST, bloqueos y siguiente paso concreto. No declarar aprobado lo que no tenga evidencia.
- Antes de escribir o hacer commit, inspeccionar `git status` y el diff. Conservar cambios locales previos; nunca incluir secretos ni cambios ajenos al alcance. No trabajar en `main`.

## Idioma y convenciones de comunicación
- El idioma oficial de documentación y comunicación del proyecto es el español.
- Toda documentación, instrucciones, comentarios de código, mensajes de commit, descripciones de Pull Request y registros de actividad deberán redactarse en español.
- Los mensajes de commit deben ser breves, descriptivos y estar en español. Ejemplos: `docs: actualizar estado del proyecto`, `feat: agregar validación de solicitudes`, `fix: corregir manejo de errores`.
- Se permiten nombres técnicos en inglés cuando sean convenciones propias de lenguajes, herramientas, bibliotecas, APIs, variables, funciones, endpoints o estructuras.
- No traducir nombres oficiales de tecnologías, comandos ni identificadores técnicos.
- Cuando una herramienta genere mensajes o salidas en inglés, se pueden conservar como evidencia, pero nuestras explicaciones y documentación deberán estar en español.
- El reporte académico deberá redactarse en español y respetar los términos del formato y la rúbrica.

## Persistencia del avance
Al iniciar una tarea, identifica en `docs/PROJECT_STATUS.md` el objetivo autorizado y su estado.
Al terminar una funcionalidad o cambio relevante:
1. Actualiza `docs/PROJECT_STATUS.md`: qué cambió, qué se probó, resultado real, pendientes y siguiente paso.
2. Actualiza `docs/ROADMAP.md` solo cuando exista evidencia suficiente para cambiar el estado de una tarea.
3. Registra decisiones nuevas o modificadas en `docs/DECISIONES_TECNICAS.md`.
4. Incluye comandos ejecutados, resultados y evidencia reproducible. Distingue claramente entre planeado, implementado y probado.
5. No marques una tarea como completada solo porque se generó código; debe haberse validado.

## Forma de trabajo
- Avanzar por incrementos pequeños y verificables.
- Explicar al usuario las decisiones técnicas y los nodos/servicios relevantes; no ocultar complejidad.
- Antes de agregar una dependencia, justificar su necesidad y alternativa.
- No crear agentes múltiples si un flujo único cubre el caso.
- Mantener workflows n8n exportados en JSON sin credenciales.
- Si una prueba no se ejecutó, decirlo explícitamente.
- No modificar archivos fuera del alcance de la tarea autorizada.

## Criterio de finalización de una tarea
Una tarea está terminada cuando el cambio está en su rama, las validaciones acordadas se ejecutaron y documentaron, los archivos de estado/decisiones están actualizados y el Pull Request está listo para revisión. La integración a `main` requiere revisión y autorización del usuario.
