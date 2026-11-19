# Decisiones técnicas

## Confirmadas
- Canales de interacción: web HTML y Telegram.
- Motor de orquestación: n8n local.
- Modelo: Gemini mediante Google AI Studio, plan gratuito.
- Aprobación humana: Slack.
- Persistencia: Supabase.
- Repositorio y control de versiones: GitHub.

## Criterios
- Slack es un canal de aprobación humana; el agente no puede aprobar sus propias acciones.
- Supabase será la persistencia principal; no duplicar almacenamiento en Sheets sin necesidad.
- Telegram complementa al portal web como canal de conversación y pruebas.
- Python y Apps Script se incorporarán solo si resuelven una necesidad concreta.
- El prototipo usa datos sintéticos y no se conecta a sistemas productivos de Mazda.

## Pendientes de validar
- Esquema de tablas y políticas de Supabase.
- Diseño de interacción de aprobación en Slack.
- Contrato JSON común para web y Telegram.
- Límites de uso y manejo de cuota de Gemini.
- KPI operativo y método de medición.
