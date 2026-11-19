# Asistente IA para Posventa Mazda (prototipo académico)

Prototipo académico para demostrar recepción de solicitudes de posventa, recopilación de datos, orientación inicial no concluyente, consulta de agenda simulada y aprobación humana antes de confirmar acciones sensibles.

> Este repositorio no representa una integración oficial con Mazda, sus concesionarios, ERP ni sistemas productivos. Usar exclusivamente datos sintéticos y credenciales de prueba.

## Arquitectura acordada

- **Canales:** portal web HTML y Telegram.
- **Orquestación:** n8n local.
- **IA:** Gemini mediante Google AI Studio (plan gratuito; controlar cuotas y errores 429).
- **Aprobación humana:** Slack. La aprobación la realiza una persona, nunca el propio agente.
- **Persistencia:** Supabase.
- **Apoyo:** Python y Google Apps Script cuando aporten una función concreta.
- **Versionamiento:** Git y GitHub desde el inicio.

## Principios de seguridad y alcance

1. El asistente no emite diagnósticos mecánicos definitivos.
2. Síntomas críticos o señales de riesgo se escalan a una persona.
3. Si faltan datos, solicita aclaraciones.
4. Toda confirmación de cita o acción sensible espera aprobación humana.
5. No guardar secretos, tokens, llaves API ni datos personales reales en Git.
6. Los puntajes de confianza del LLM son señales orientativas, no probabilidades calibradas.

## Estructura

- `docs/`: alcance, arquitectura y decisiones técnicas.
- `frontend/`: portal HTML.
- `n8n/workflows/`: exportaciones JSON de workflows sin credenciales.
- `n8n/prompts/`: prompts versionados.
- `python/`: utilidades auxiliares.
- `apps-script/`: automatizaciones complementarias.
- `database/`: esquema y scripts SQL de Supabase.
- `tests/`: escenarios y evidencias.

## Estado

Consulta `docs/ROADMAP.md` para la hoja de ruta y `docs/DECISIONES_TECNICAS.md` para las decisiones acordadas.

## Inicio local

La preparación inicial solo requiere Git. Las dependencias de n8n, frontend, Python y servicios cloud se incorporarán por etapas y se documentarán aquí.
