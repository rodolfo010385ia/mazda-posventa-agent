# Resultados de pruebas — RLS y permisos Supabase

## Datos de ejecución

- Proyecto: `mazda-posventa` (ref `kvhhrtvvtsiczdikdyqw`).
- Uso acordado: desarrollo/pruebas académicas con datos sintéticos.
- Fecha de registro: 2026-11-19.
- Usuario de prueba: `Asesor Demo Querétaro`, rol `advisor`, activo, dealer `SYN-064`.
- UUID de Auth de prueba: `70e609ce-69e1-41cc-bf7c-7023e6da6e7d`.
- Procedimientos: SQL Editor de Supabase; para las pruebas del asesor se simularon el rol y las claims JWT dentro de una transacción.

## Resumen

| ID | Resultado observado | Estado |
|---|---|---|
| SEC-RLS-001 | Usuario anon: 0 dealers visibles | Aprobado |
| SEC-RLS-002 | Asesor: 1 perfil visible | Aprobado |
| SEC-RLS-003 | Asesor: solo SYN-064; 0 otros dealers | Aprobado |
| SEC-RLS-004 | Asesor: 7 horarios y 200 espacios | Aprobado |
| SEC-PERM-001 | SELECT authenticated true en 10 tablas; error_logs false | Aprobado |
| SEC-PERM-002 | INSERT/UPDATE/DELETE false en 6 tablas críticas | Aprobado |
| SEC-AUTH-001 | Sesión real Supabase Auth desde aplicación | Pendiente |
| SEC-RLS-005 | Aislamiento con segundo asesor/dealer | Pendiente |
| SEC-PERM-003 | Escritura denegada mediante API con sesión real | Pendiente |

## Incidencias y resolución

1. **Columna incorrecta en consulta de perfil.** La consulta inicial usó `dealers.dealer_code`; el esquema real utiliza `dealers.code`. Se inspeccionó `information_schema.columns` y se corrigió la consulta. No se modificó el esquema.
2. **Prueba anónima detenida por permiso SQL.** Inicialmente el rol anon no tenía SELECT en la mayoría de las tablas; la consulta combinada se detuvo al consultar `dealers` por falta de permiso. Se inspeccionaron permisos con `has_table_privilege`. La tabla `dealers` ya tenía SELECT para anon, por lo que se probó RLS específicamente y devolvió cero filas.
3. **Permisos de lectura para authenticated.** Se concedió SELECT al rol authenticated en diez tablas con políticas de lectura. `error_logs` quedó sin permiso. Los GRANT se ejecutaron inicialmente desde SQL Editor y se versionan ahora en la migración 003 para reproducibilidad.
4. **Validación de identidad.** Se confirmó que el usuario demo está activo y asignado a SYN-064.

## Interpretación

Los resultados demuestran que las políticas filtran la lectura anónima de `dealers` y aíslan las lecturas simuladas del asesor a su concesionaria. Los permisos SQL de escritura también están ausentes en las seis tablas críticas consultadas.

No se afirma todavía que toda la superficie de la API esté validada: falta probar sesiones reales de Auth, un segundo distribuidor y denegaciones de escritura desde la API. Tampoco se han probado aún reservas concurrentes, idempotencia ni transiciones de estado, porque las operaciones de escritura no están implementadas.

## Evidencias visuales por adjuntar

Registrar las capturas reales en `evidence/supabase/` y completar los nombres/fechas al guardarlas:

| Figura | Evidencia requerida | Estado |
|---|---|---|
| Figura 01 | Historial de migraciones 001 y 002 aplicadas | Pendiente de captura |
| Figura 02 | Consulta de perfil Asesor Demo Querétaro vinculado a SYN-064 | Pendiente de captura |
| Figura 03 | Resultado SEC-RLS-001: 0 dealers anónimos | Pendiente de captura |
| Figura 04 | Resultado SEC-RLS-002 a 004: solo SYN-064, 7 horarios, 200 espacios | Pendiente de captura |
| Figura 05 | Permisos SELECT para authenticated y error_logs sin SELECT | Pendiente de captura |
| Figura 06 | Permisos INSERT/UPDATE/DELETE false en seis tablas | Pendiente de captura |
| Figura 07 | Migración 003 aplicada y lista de migraciones sincronizada | Pendiente de ejecución/captura |

No insertar capturas ficticias ni afirmar que existen archivos de evidencia hasta guardarlos. Ocultar tokens, contraseñas, claves y datos personales.

## Próximas acciones

1. Sincronizar la rama local.
2. Aplicar migración 003 con dry-run y después push remoto.
3. Confirmar lista de migraciones.
4. Tomar capturas de evidencia.
5. Ejecutar pruebas con sesión real y segundo asesor.
