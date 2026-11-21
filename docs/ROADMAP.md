# Hoja de ruta del proyecto

## Decisiones confirmadas

| Componente | Decisión |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| Modelo IA | Gemini vía Google AI Studio, plan gratuito |
| Aprobación humana | Slack como opción inicial de aprobación humana |
| Persistencia | Supabase |
| Apoyo | Python y Apps Script, solo cuando se justifique |
| Control de versiones | Git + GitHub desde el inicio |

## Estado por fases

### Fase 0 — Preparación y control de versiones
- [x] Crear repositorio remoto en GitHub.
- [x] Inicializar repositorio local y rama `main`.
- [x] Agregar README, `.gitignore` y estructura base.
- [x] Realizar commits iniciales y validar árbol de trabajo limpio.
- [x] Documentar URL del repositorio y estrategia de ramas/PR.

**Estado:** completada. PR #1, #2 y #3 fueron integradas a `main`.

### Fase 1 — Definición funcional y datos sintéticos
- [x] Delimitar los casos de uso de mantenimiento preventivo, prediagnóstico orientativo y gestión de citas.
- [x] Definir reglas de escalamiento y aprobación humana para acciones sensibles.
- [x] Definir entidades de datos y preparar datos sintéticos de distribuidores, horarios y disponibilidad.
- [ ] Cerrar contrato JSON común de entrada/salida para web, Telegram y n8n.
- [ ] Definir KPI y método de medición de línea base.

**Estado:** diseño funcional y datos de prueba avanzados; contrato de integración y KPI pendientes.

### Fase 2 — Diseño de datos y persistencia
- [x] Diseñar y crear el esquema inicial de 11 tablas en Supabase.
- [x] Definir políticas RLS y permisos de mínimo privilegio.
- [x] Separar configuración local de secretos y excluir archivos sensibles de Git.
- [x] Ejecutar pruebas locales pgTAP: 48/48 assertions aprobadas.
- [x] Ejecutar QA remoto de solo lectura: 15 PASS, 0 FAIL, 3 BLOCKED.
- [ ] Validar desde n8n una consulta autenticada de solo lectura.
- [ ] Validar operaciones de escritura controladas con datos sintéticos y permisos explícitos.

**Estado:** esquema y seguridad implementados; la validación de integración autenticada desde n8n sigue pendiente. Las pruebas remotas bloqueadas no ejecutaron escrituras.

### Fase 3 — Prototipo web y canal Telegram
- [ ] Construir formulario web HTML.
- [ ] Cerrar contrato JSON de entrada/salida.
- [ ] Crear bot de Telegram para pruebas.
- [ ] Conectar los canales al flujo de n8n.

**Estado:** pendiente.

### Fase 4 — Orquestación e IA con n8n + Gemini
- [x] Reutilizar la instancia n8n local existente y comprobar acceso a su interfaz.
- [x] Conectar el contenedor n8n a la red Docker de Supabase.
- [x] Comprobar resolución DNS del servicio PostgreSQL desde n8n.
- [x] Comprobar respuesta HTTP 200 del API REST de Supabase desde n8n.
- [ ] Crear y guardar el workflow principal.
- [ ] Configurar credenciales de mínimo privilegio en n8n.
- [ ] Validar una consulta REST autenticada.
- [ ] Validar y normalizar entradas.
- [ ] Incorporar Gemini para clasificación y orientación inicial.
- [ ] Implementar límites, escalamiento y manejo de errores.

**Estado:** infraestructura y conectividad básica comprobadas. No existe todavía evidencia de un workflow guardado ni de una consulta autenticada desde n8n. Ver `docs/ESTADO_ACTUAL.md`.

### Fase 5 — Aprobación humana
- [ ] Configurar canal/app de pruebas en Slack o alternativa acordada.
- [ ] Enviar solicitud de aprobación con resumen y datos mínimos.
- [ ] Capturar decisión humana aprobar/rechazar.
- [ ] Ejecutar confirmación simulada únicamente después de aprobación.
- [ ] Registrar quién decidió, cuándo y resultado.

**Estado:** pendiente.

### Fase 6 — Pruebas, mejora y evidencias
- [ ] Conservar versión V1.
- [ ] Ejecutar casos normal, ambiguo, fuera de alcance, prompt injection, error API y entrada malformada.
- [ ] Aplicar mejoras controladas para V2.
- [ ] Probar recuperación y evitar duplicados por reintentos.
- [ ] Guardar capturas numeradas con datos sintéticos.

**Estado:** pendiente de la implementación del flujo.

### Fase 7 — Reporte académico y entrega
- [ ] Completar el formato `Formato_Reporte_U3_T3.4.docx`.
- [ ] Verificar cada requisito de la rúbrica.
- [ ] Publicar JSON de workflow sin credenciales con acceso de lectura.
- [ ] Revisar capturas, KPI, riesgos y análisis crítico.
- [ ] Entregar enlaces y reporte final.

**Estado:** pendiente.

## Reglas transversales
- Usar datos sintéticos y ocultar cualquier dato sensible en capturas.
- No subir `.env`, tokens, API keys, contraseñas ni credenciales exportadas.
- Versionar workflows y prompts; etiquetar versiones V1 y V2.
- No presentar métricas estimadas como resultados medidos.
- Los valores del caso de negocio son referencias del caso, no resultados medidos del prototipo.
- No conectar sistemas productivos de Mazda ni permitir diagnósticos mecánicos definitivos.
- No trabajar directamente en `main`; usar ramas de funcionalidad y pull requests.
