# Hoja de ruta del proyecto

## Decisiones confirmadas

| Componente | Decisión |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| Modelo IA | Gemini vía Google AI Studio, plan gratuito |
| Aprobación humana | Slack |
| Persistencia | Supabase |
| Apoyo | Python y Apps Script, solo cuando se justifique |
| Control de versiones | Git + GitHub desde el inicio |

## Fases

### Fase 0 — Preparación y control de versiones
- [ ] Crear repositorio remoto en GitHub.
- [ ] Inicializar repositorio local y rama `main`.
- [ ] Agregar README, `.gitignore` y estructura base.
- [ ] Realizar primer commit y validar `git status`.
- [ ] Documentar URL del repositorio y estrategia de ramas.

**Criterio de salida:** repositorio creado, primer commit publicado y sin secretos.

### Fase 1 — Definición funcional y datos sintéticos
- [ ] Delimitar casos de uso: solicitud de mantenimiento y reporte de síntoma.
- [ ] Definir campos mínimos de entrada y respuestas esperadas.
- [ ] Definir reglas de escalamiento, síntomas críticos y aprobación.
- [ ] Preparar datos ficticios para clientes, vehículos y agenda.
- [ ] Definir KPI y método de medición de línea base.

**Criterio de salida:** requisitos y escenarios de prueba documentados.

### Fase 2 — Diseño de datos y persistencia
- [ ] Diseñar tablas iniciales en Supabase.
- [ ] Definir políticas de acceso y mínimo privilegio.
- [ ] Separar configuración local de secretos.
- [ ] Probar persistencia con registros sintéticos.

**Criterio de salida:** CRUD de prueba validado sin datos reales.

### Fase 3 — Prototipo web y canal Telegram
- [ ] Construir formulario web HTML.
- [ ] Definir contrato JSON de entrada/salida.
- [ ] Crear bot de Telegram para pruebas.
- [ ] Conectar ambos canales al flujo de n8n.

**Criterio de salida:** ambos canales envían solicitudes sintéticas al flujo.

### Fase 4 — Orquestación e IA con n8n + Gemini
- [ ] Crear workflow principal.
- [ ] Validar y normalizar entradas.
- [ ] Incorporar Gemini para clasificación y orientación inicial.
- [ ] Implementar límites: no diagnóstico definitivo y escalamiento de riesgos.
- [ ] Manejar cuotas, timeout, errores y respuestas malformadas.

**Criterio de salida:** recorrido conversacional básico probado y errores registrados.

### Fase 5 — Aprobación humana con Slack
- [ ] Configurar canal/app de pruebas en Slack.
- [ ] Enviar solicitud de aprobación con resumen y datos mínimos.
- [ ] Capturar decisión humana aprobar/rechazar.
- [ ] Ejecutar confirmación simulada únicamente después de aprobación.
- [ ] Registrar quién decidió, cuándo y resultado.

**Criterio de salida:** ninguna acción sensible se ejecuta sin aprobación humana.

### Fase 6 — Pruebas, mejora y evidencias
- [ ] Conservar versión V1.
- [ ] Ejecutar casos normal, ambiguo, fuera de alcance, prompt injection, error API y entrada malformada.
- [ ] Aplicar mejoras controladas para V2.
- [ ] Probar recuperación y evitar duplicados por reintentos.
- [ ] Guardar capturas numeradas con datos sintéticos.

**Criterio de salida:** matriz V1→V2 y evidencias reproducibles.

### Fase 7 — Reporte académico y entrega
- [ ] Completar el formato `Formato_Reporte_U3_T3.4.docx`.
- [ ] Verificar cada requisito de la rúbrica.
- [ ] Publicar JSON de workflow sin credenciales con acceso de lectura.
- [ ] Revisar capturas, KPI, riesgos y análisis crítico.
- [ ] Entregar enlaces y reporte final.

**Criterio de salida:** reporte y artefactos cumplen la rúbrica.

## Reglas transversales
- Usar datos sintéticos y ocultar cualquier dato sensible en capturas.
- No subir `.env`, tokens, API keys ni credenciales exportadas.
- Versionar workflows y prompts; etiquetar versiones V1 y V2.
- No presentar métricas estimadas como resultados medidos.
- Los valores del caso de negocio son línea de referencia declarada, no resultados del prototipo.
