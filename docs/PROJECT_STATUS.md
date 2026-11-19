# Estado del proyecto

> Este archivo es la bitácora operativa compartida para ChatGPT, Google Antigravity y el usuario. Actualizarlo al cerrar cada tarea relevante. No confundir trabajo planeado con trabajo ejecutado o probado.

## Identificación
- Proyecto: Asistente IA para Posventa Mazda (prototipo académico).
- Repositorio: https://github.com/rodolfo010385ia/mazda-posventa-agent
- Entorno del usuario: macOS Intel (x86_64).
- IDE/agente de desarrollo: Google Antigravity.
- Tutoría y revisión: ChatGPT.
- Última actualización: 2026-11-18.
- Rama de trabajo documental actual: `docs/project-governance`.

## Fase actual
**Fase 0 — Preparación, gobierno del repositorio y control de versiones.**

Estado: en progreso. El repositorio remoto existe y cuenta con README, .gitignore, estructura inicial, hoja de ruta y decisiones técnicas. Se está incorporando la guía compartida para agentes y el mecanismo de seguimiento del avance.

## Arquitectura acordada
| Componente | Decisión |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| IA | Gemini vía Google AI Studio, plan gratuito |
| Aprobación humana | Slack |
| Persistencia | Supabase |
| Auxiliares | Python y Google Apps Script, si se justifican |
| Versionamiento | Git + GitHub, ramas por feature y Pull Requests |

## Alcance y restricciones vigentes
- Prototipo académico, no integración oficial con Mazda ni con sistemas productivos.
- Usar únicamente datos sintéticos.
- No emitir diagnósticos mecánicos definitivos.
- Escalar síntomas críticos a una persona.
- Aprobación humana en Slack antes de confirmar citas o ejecutar acciones sensibles.
- No subir secretos ni credenciales al repositorio.

## Hechos comprobados en GitHub
- [x] El repositorio remoto está disponible en la URL indicada.
- [x] Existe la rama `main`.
- [x] README documenta arquitectura, alcance y estructura.
- [x] Existe `.gitignore` con exclusiones para secretos y archivos locales.
- [x] Existe `docs/ROADMAP.md` y `docs/DECISIONES_TECNICAS.md`.
- [x] Se creó la rama `docs/project-governance` desde `main`.

## Pendiente de validar en el equipo local
- [x] Repositorio clonado/sincronizado en el Mac Intel.
- [x] `git status` limpio antes de comenzar una tarea.
- [x] Confirmar que los archivos locales coinciden con GitHub (rama `docs/project-governance` sincronizada con `origin/docs/project-governance`).
- [ ] Revisar que no existan secretos ni datos personales en el historial.
- [ ] Revisar e integrar los documentos de gobierno en el Pull Request #1 hacia `main`.

## Desarrollo funcional
Aún no se registra como implementado ni probado en esta bitácora:
- [ ] Esquema de tablas y políticas de Supabase.
- [ ] Contrato JSON común para web y Telegram.
- [ ] Portal web funcional.
- [ ] Bot de Telegram funcional.
- [ ] Workflow n8n funcional.
- [ ] Integración Gemini probada.
- [ ] Aprobación Slack probada de extremo a extremo.
- [ ] Matriz de pruebas V1/V2 y evidencias.

## Registro de actividad
### 2026-11-18 — Validación local y revisión documental (Fase 0)
- Se verificó la rama activa `docs/project-governance` y su sincronización con `origin/docs/project-governance` (`0` adelante / `0` atrás).
- Se validó `git status` limpio en el equipo local (macOS Intel `x86_64`) y la coincidencia de los 19 archivos versionados con GitHub.
- Se ejecutó revisión de seguridad sobre archivos versionados, no rastreados e historial Git (4 commits): sin hallazgos de archivos `.env`, tokens, API keys ni credenciales.
- Se verificó consistencia entre `AGENTS.md`, `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md` y `docs/DECISIONES_TECNICAS.md` sin contradicciones funcionales ni de arquitectura.

### 2026-11-18 — Inicio de gobierno documental
- Se revisó el README, la hoja de ruta, las decisiones técnicas y el .gitignore publicados en `main`.
- Se confirmó la rama `main` y se creó `docs/project-governance`.
- Se preparan `AGENTS.md`, este archivo de estado y la plantilla de Pull Request.
- Pruebas funcionales de la solución: todavía no ejecutadas.

## Bloqueos
- Ningún bloqueo técnico registrado.
- Pendiente completar la revisión e integración del Pull Request #1 hacia `main`.

## Siguiente tarea autorizada
Revisar los documentos de gobierno en la rama `docs/project-governance`, completar la validación local y abrir un Pull Request hacia `main`. No iniciar todavía integraciones funcionales hasta cerrar la preparación del repositorio.
