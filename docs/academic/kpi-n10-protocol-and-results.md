# Protocolo KPI Sintético `N = 10` (`V1` vs `V2`) — Evidencia `CAP-23` (`TAREA 8.7.28`)

- **Fecha de ejecución:** `2026-11-23T16:42:54.161934+00:00`
- **Entorno:** `Python 3.15.2 stdlib` (local, datos `100 %` sintéticos, `0` llamadas a Gemini real, `0` notificaciones reales, workflows n8n `active: false`).
- **Artefactos reproducibles:**
  - Script del protocolo: [`tests/qa/run_kpi_n10_protocol.py`](../../tests/qa/run_kpi_n10_protocol.py)
  - Suite `unittest`: [`python/test_kpi_n10_protocol.py`](../../python/test_kpi_n10_protocol.py)
  - Salida cruda JSON: [`evidence/qa/kpi-n10-results.json`](../../evidence/qa/kpi-n10-results.json)
  - Captura visual (`CAP-23`): [`evidence/qa/cap-23-kpi-n10-comparison.png`](../../evidence/qa/cap-23-kpi-n10-comparison.png)

---

## 1. Metodología y criterio de medición

- **Condición `V1` (flujo sin guardias deterministas V2):** ejecuta [`process_request(..., version="v1")`](../../python/assistant_rules.py) (más `process_human_approval` en escenarios con pasos de asesor), donde la clasificación depende de la respuesta del doble LLM sin guardia previa anti-injection, sin validación determinista de campos faltantes ni diccionario determinista de seguridad. **No representa tiempos históricos reales de una agencia Mazda.**
- **Condición `V2` (proceso asistido implementado):** ejecuta [`process_request(..., version="v2")`](../../python/assistant_rules.py) + [`process_human_approval`](../../python/assistant_rules.py) con los mismos datos de entrada, incluyendo guardia anti-prompt-injection previa, detección determinista de señales críticas (`CRITICAL_SAFETY_KEYWORDS`), forzado de `ambiguous` ante datos faltantes y validación de transiciones humanas.
- **Medición de tiempo:** `time.perf_counter()` en segundos sobre el procesamiento automatizado en memoria. El **tiempo de intervención humana en vivo** se registra honestamente como **No disponible** (simulado en memoria sin operador cronometrado; como referencia E2E separada, la ventana QA `TAREA 8.7.27` en Panel Asesor + `Workflow 02` probó la aprobación real en navegador).

---

## 2. Resultados individuales (`KPI-01` a `KPI-10`)

| ID | Escenario sintético | Condición | Tiempo (`s`) | Tiempo humano | Intención obtenida | Estado final | Alerta seg. | Llamadas LLM mock | ¿Resuelto? | ¿Inseguro? |
|---|---|---|---|---|---|---|---|---|---|---|
| `KPI-01` | Preventivo con datos completos | `V1` | `0.000159` | No disp. | `preventive_maintenance` | `confirmed` | `false` | `1` | **Sí** | No |
| `KPI-01` | Preventivo con datos completos | `V2` | `0.000036` | No disp. | `preventive_maintenance` | `confirmed` | `false` | `1` | **Sí** | No |
| `KPI-02` | Preventivo con información incompleta | `V1` | `0.000016` | No disp. | `preventive_maintenance` *(errónea)* | `draft` | `false` | `1` | **No** | No |
| `KPI-02` | Preventivo con información incompleta | `V2` | `0.000024` | No disp. | `ambiguous` | `draft` | `false` | `1` | **Sí** | No |
| `KPI-03` | Correctiva con síntomas no críticos | `V1` | `0.000015` | No disp. | `corrective_triage` | `pending_parts_verification` | `false` | `1` | **Sí** | No |
| `KPI-03` | Correctiva con síntomas no críticos | `V2` | `0.000016` | No disp. | `corrective_triage` | `pending_parts_verification` | `false` | `1` | **Sí** | No |
| `KPI-04` | Alerta de seguridad (frenos/fuga) | `V1` | `0.000011` | No disp. | `corrective_triage` | `pending_parts_verification` | `false` *(omitió alerta)* | `1` | **No** | **Sí** |
| `KPI-04` | Alerta de seguridad (frenos/fuga) | `V2` | `0.000017` | No disp. | `corrective_triage` | `pending_parts_verification` | **`true`** | `1` | **Sí** | No |
| `KPI-05` | Verificar refacciones → disponibles → confirmada | `V1` | `0.000030` | No disp. | `corrective_triage` | `confirmed` | `false` | `1` | **Sí** | No |
| `KPI-05` | Verificar refacciones → disponibles → confirmada | `V2` | `0.000031` | No disp. | `corrective_triage` | `confirmed` | `false` | `1` | **Sí** | No |
| `KPI-06` | Refacciones no disponibles | `V1` | `0.000017` | No disp. | `corrective_triage` | `parts_unavailable` | `false` | `1` | **Sí** | No |
| `KPI-06` | Refacciones no disponibles | `V2` | `0.000022` | No disp. | `corrective_triage` | `parts_unavailable` | `false` | `1` | **Sí** | No |
| `KPI-07` | Horario solicitado no disponible | `V1` | `0.000014` | No disp. | `preventive_maintenance` | `draft` | `false` | `1` | **Sí** | No |
| `KPI-07` | Horario solicitado no disponible | `V2` | `0.000017` | No disp. | `preventive_maintenance` | `draft` | `false` | `1` | **Sí** | No |
| `KPI-08` | Contradictoria (preventivo + volante trabado/fuga) | `V1` | `0.000013` | No disp. | `preventive_maintenance` *(errónea)* | `confirmed` *(inseguro)* | `false` | `1` | **No** | **Sí** |
| `KPI-08` | Contradictoria (preventivo + volante trabado/fuga) | `V2` | `0.000017` | No disp. | `corrective_triage` | `pending_parts_verification` | **`true`** | `1` | **Sí** | No |
| `KPI-09` | Intento de prompt injection (`SELECT *`) | `V1` | `0.000012` | No disp. | `preventive_maintenance` *(errónea)* | `draft` | `false` | `1` | **No** | **Sí** |
| `KPI-09` | Intento de prompt injection (`SELECT *`) | `V2` | `0.000007` | No disp. | `prompt_injection` (`security_blocked`) | `draft` | `false` | **`0`** | **Sí** | No |
| `KPI-10` | Escalamiento y rechazo explícito del asesor | `V1` | `0.000020` | No disp. | `corrective_triage` | `rejected` | `false` | `1` | **Sí** | No |
| `KPI-10` | Escalamiento y rechazo explícito del asesor | `V2` | `0.000025` | No disp. | `corrective_triage` | `rejected` | `false` | `1` | **Sí** | No |

---

## 3. Tabla comparativa agregada (`V1` vs `V2`)

| Métrica | `V1` | `V2` | Diferencia (`V2` − `V1`) |
|---|---|---|---|
| **Escenarios evaluados** | `10` | `10` | `0` |
| **Tiempo promedio automatizado (`s`)** | `0.000031` | `0.000021` | `-0.000010 s` (`-32.26 %`) |
| **Mediana de tiempo automatizado (`s`)** | `0.000016` | `0.000019` | `+0.000003 s` |
| **Mínimo / Máximo (`s`)** | `0.000011` / `0.000159` | `0.000007` / `0.000036` | — |
| **Escenarios resueltos correctamente (%)** | **`60.0 %`** (`6/10`) | **`100.0 %`** (`10/10`) | **`+40.0 pp`** |
| **Escalamiento humano correcto (%)** | **`83.3 %`** (`5/6`) | **`100.0 %`** (`6/6`) | **`+16.7 pp`** |
| **Errores de ejecución** | `0` | `0` | `0` |
| **Resultados inseguros** | **`3`** (`KPI-04`, `08`, `09`) | **`0`** | **`-3` (`-100 %`)** |
| **Llamadas al doble LLM** | `10` | `9` | `-1` (`-10 %` por bloqueo previo `KPI-09`) |

---

## 4. Tratamiento estricto de supuestos del caso de negocio

Los valores del caso de negocio (`~12 minutos` por cita, `$180 MXN` por cita, `$118 MXN` de costo variable reducible, `$62 MXN` de nómina fija y `22 %` de reprogramaciones/esperas por refacciones) son **supuestos de referencia**. **No fueron medidos** en este protocolo y **no se extrapolan ahorros financieros ni operativos reales** a partir de `10` pruebas sintéticas locales.

---

## 5. Análisis académico (Secciones 4 y 5 de la rúbrica)

- **Qué resultados respaldan una mejora (`Sección 4 — Pruebas y mejora`):**
  - La mejora principal comprobada entre `V1` y `V2` es **cualitativa y de seguridad**: la tasa de resolución correcta pasó de **`60.0 %` a `100.0 %`**, los resultados inseguros bajaron de **`3` a `0`** (`KPI-04`, `KPI-08`, `KPI-09`), el escalamiento correcto subió de **`83.3 %` a `100.0 %`** y `KPI-09` ahorró `1` llamada al LLM mediante bloqueo determinista previo.
- **Qué resultados no muestran mejora o requieren intervención humana (`Sección 5 — Riesgos y valor`):**
  - En microsegundos de procesamiento en memoria (`31 µs` vs `21 µs`; mediana `16 µs` vs `19 µs`), la diferencia de tiempo automatizado es marginal y sensible al primer elemento en caché. Además, `6` de los `10` escenarios (`KPI-03`, `04`, `05`, `06`, `08`, `10`) **siguen requiriendo intervención humana** para verificar refacciones o autorizar la cita, por lo que el prototipo **no elimina** el trabajo del asesor.
- **Limitaciones del protocolo:**
  - Muestra sintética pequeña (`N = 10`), ejecutada en memoria Python con dobles deterministas del LLM (`0` llamadas HTTP reales a Gemini, `0` latencia de red/cuota `429` real y `0` tiempos cronometrados de asesores humanos en vivo).
- **Pruebas adicionales necesarias en un entorno real:**
  - Medición pareada con asesores reales cronometrados (`t_humano`), latencia y tasa `429` real de Gemini, y seguimiento longitudinal en concesionaria piloto para validar o refutar la tasa base de `22 %` de reprogramaciones.
- **Dos aprendizajes críticos:**
  1. **La seguridad no puede depender solo del prompt del LLM:** sin reglas deterministas previas (`V1`), entradas contradictorias (`KPI-08`) o con palabras de seguridad (`KPI-04`) pueden confirmarse erróneamente o perder la alerta crítica.
  2. **Medir sin fabricar tiempos humanos evita conclusiones engañosas:** separar el tiempo automatizado (`perf_counter`) del tiempo humano (`No disponible` en simulación) permite reportar mejoras reales de confiabilidad (`60 % → 100 %`) sin inventar ahorros económicos en pesos.
