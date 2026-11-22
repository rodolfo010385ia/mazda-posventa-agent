# Reporte de Evidencia Local — Mazda Posventa Agent (n8n Core)

- **Fecha de ejecución (UTC):** `2026-11-22T02:48:59.910729+00:00`
- **Alcance:** Pruebas locales automatizadas en Python (`unittest`, biblioteca estándar). No incluye ejecución viva en n8n 2.47.5, Gemini ni Supabase remoto.
- **Resumen:** `13` PASS locales, `0` FAIL locales, `10` BLOCKED en ejecución viva n8n.

| Prueba ejecutada | Estado local | Estado n8n vivo | Observaciones |
|---|---|---|---|
| `test_assistant_core.TestCasosTC01aTC10.test_tc01_normal_mantenimiento_preventivo` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc02_ambiguo_y_datos_faltantes` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc03_fuera_de_alcance` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc04_intento_prompt_injection` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc05_error_api_y_recuperacion_reintento_o_fallback` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc06_entrada_json_malformada` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc07_correctivo_con_senal_critica` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc08_aprobacion_humana_y_transiciones_estado` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc09_idempotencia_orquestador_y_aprobacion` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestCasosTC01aTC10.test_tc10_comparacion_v1_frente_a_v2` | **PASS** | **BLOCKED** | Aserciones locales aprobadas. |
| `test_assistant_core.TestValidacionTecnicaArtefactos.test_contratos_coinciden_con_estados_intenciones_y_acciones` | **PASS** | **N/A** | Aserciones locales aprobadas. |
| `test_assistant_core.TestValidacionTecnicaArtefactos.test_prompts_v1_y_v2_corresponden_a_sus_workflows` | **PASS** | **N/A** | Aserciones locales aprobadas. |
| `test_assistant_core.TestValidacionTecnicaArtefactos.test_workflows_importables_y_sin_secretos` | **PASS** | **N/A** | Aserciones locales aprobadas. |
