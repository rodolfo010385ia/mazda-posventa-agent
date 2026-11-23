# Protocolo de Trabajo e Integración IA — `mazda-posventa-agent`

> Guía operativa compartida para mantener continuidad entre sesiones, herramientas y colaboradores.

## 1. Roles

- **ChatGPT:** tutor, arquitecto, planificación, decisiones técnicas y revisión.
- **Google Antigravity:** inspección del repositorio, implementación, pruebas y documentación.
- **Git / GitHub:** fuente de verdad del código, historial y decisiones documentadas.

## 2. Reglas de eficiencia

- Consultar primero la documentación existente (`AGENTS.md`, `docs/PROJECT_STATUS.md`, `docs/NEXT_TASK.md`, `docs/DECISIONES_TECNICAS.md`, `docs/ROADMAP.md`) antes de solicitar contexto adicional.
- No repetir arquitectura ni decisiones ya documentadas.
- Dividir el trabajo en unidades pequeñas y verificables.
- Evitar análisis o implementaciones duplicadas entre ChatGPT y Antigravity.
- Entregar informes breves, con evidencias reproducibles y referencias a archivos.

## 3. Protocolo de cada tarea

1. **Objetivo y alcance:** delimitar exactamente qué se va a construir o revisar.
2. **Contexto documental:** consultar los documentos y archivos fuente vigentes antes de editar.
3. **Criterios de aceptación:** definir qué pruebas y validaciones demuestran que la unidad está lista.
4. **Restricciones y permisos:** respetar límites de rama, entorno remoto, credenciales y workflows.
5. **Implementación y pruebas:** aplicar cambios incrementales y ejecutar pruebas deterministas/locales.
6. **Actualización de documentación y estado:** reflejar lo implementado y probado (sin marcar como completado lo no validado).
7. **Informe final:** reportar rama, SHA de `HEAD`, archivos modificados/creados, pruebas ejecutadas, riesgos abiertos y estado Git.

## 4. Control de cambios

- Trabajar en ramas `feature/*`, `feat/*`, `fix/*`, `docs/*` o `test/*`; nunca modificar `main` directamente.
- No hacer `commit`, `push`, `PR`, `merge` ni acciones remotas sin autorización expresa.
- No aplicar migraciones en Supabase remoto ni activar workflows n8n sin autorización expresa.
- Proteger credenciales, secretos, JWT y datos personales (usar únicamente datos sintéticos).
- Mantener evidencia de pruebas y decisiones técnicas en el repositorio.

## 5. Cierre de cada unidad

- Actualizar [`docs/PROJECT_STATUS.md`](PROJECT_STATUS.md).
- Actualizar [`docs/NEXT_TASK.md`](NEXT_TASK.md).
- Registrar decisiones relevantes en [`docs/DECISIONES_TECNICAS.md`](DECISIONES_TECNICAS.md).
- Verificar pruebas relevantes, `git diff --check` y estado Git (`git status --short`).
- Dejar explícito qué está **terminado**, qué está **pendiente** y qué permanece **bloqueado**.
