// Pruebas del modelo de «Monitoreo y KPI» (sin red ni DOM).
// Ejecutar: node --test tests/qa/test_monitoring_model.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

const {
  ALERT_THRESHOLDS, CHARTS, agentRunRows, bucketFor, chartModel, fmtMin, fmtMs, kpiSections, pct
} = await import('../../frontend/js/monitoring-model.js');

const KPIS = {
  embudo: {
    conversaciones: 36, turnos: 54, solicitudes: 16, citas_confirmadas: 10,
    por_canal: [{ canal: 'telegram', conversaciones: 4, solicitudes: 8, citas_confirmadas: 5 },
      { canal: 'web', conversaciones: 32, solicitudes: 8, citas_confirmadas: 5 }],
    por_tipo: [{ tipo: 'corrective', solicitudes: 11, citas_confirmadas: 8 }, { tipo: 'preventive', solicitudes: 5, citas_confirmadas: 2 }]
  },
  respuesta: {
    flujo_canal_ms: { n: 97, p50: 2605, p95: 12000 },
    agente_ia_ms: { n: 54, p50: 1380, p95: 2872 },
    llm_por_canal: [{ canal: 'web', n: 33, p50: 3593, p95: 18200 }]
  },
  asesor: { solicitudes_correctivas: 11, criticas: 0, decididas: 10, autorizadas: 8, rechazadas: 2, pendientes: 1,
    minutos_a_decision: { n: 10, p50: 2.79, p95: 108 }, minutos_a_primera_accion: { n: 10, p50: 2.34 } },
  ia: { turnos: 54, errores: 7, respaldo: 0, alertas_criticas: 7, bloqueos_seguridad: 1, fuera_de_alcance: 1,
    respuestas_deterministas: 11, servicio_no_habilitado: 5, llamadas_gemini: 130, errores_gemini: 0, tokens: 1183120,
    conversaciones_con_gemini: 49, entregas: [{ canal: 'email', enviadas: 2, fallidas: 0 }, { canal: 'slack', enviadas: 2, fallidas: 1 }] }
};

test('formatos', () => {
  assert.equal(pct(10, 16), '63 %');
  assert.equal(pct(3, 0), '—', 'sin denominador no inventa porcentaje');
  assert.equal(fmtMs(2605), '2.6 s');
  assert.equal(fmtMs(480), '480 ms');
  assert.equal(fmtMs(null), '—');
  assert.equal(fmtMin(2.79), '2.8 min');
  assert.equal(fmtMin(108), '1.8 h');
  assert.equal(bucketFor('24h'), 'hour');
  assert.equal(bucketFor('30d'), 'day');
});

test('las cuatro secciones de KPI pedidas, con muestra y alertas', () => {
  const sections = kpiSections(KPIS);
  assert.deepEqual(sections.map((s) => s.id), ['embudo', 'respuesta', 'asesor', 'ia']);
  const byLabel = Object.fromEntries(sections.flatMap((s) => s.cards).map((c) => [c.label, c]));
  assert.equal(byLabel['Citas confirmadas'].sub, '63 % de las solicitudes');
  assert.equal(byLabel['Canal web'].sub, '32 conv. → 8 solic. → 5 citas');
  assert.match(byLabel['Respuesta del bot · p50'].sub, /n = 97/);
  assert.equal(byLabel['Respuesta del bot · p95'].alert, true, `p95 > ${ALERT_THRESHOLDS.flowP95Ms} ms se resalta`);
  assert.equal(byLabel['Tasa de error'].value, '13 %');
  assert.equal(byLabel['Tasa de error'].alert, true);
  assert.equal(byLabel['Autorizadas'].value, '80 %');
  assert.equal(byLabel['Entregas fallidas'].alert, true);
  assert.match(byLabel['Entregas fallidas'].sub, /slack 1\/3/);
});

test('KPI vacíos no rompen ni inventan valores', () => {
  const cards = kpiSections({}).flatMap((s) => s.cards);
  assert.ok(cards.length >= 15);
  assert.ok(cards.every((c) => typeof c.value === 'string'));
  assert.deepEqual(cards.filter((c) => !/^—( \/ —)?$/.test(c.value)).map((c) => c.label), [], 'sin datos todas las tarjetas muestran —');
});

test('gráfica apilada: alturas proporcionales y sin barras vacías', () => {
  const series = [
    { desde: '2030-01-15T10:00:00Z', mensajes_web: 2, mensajes_telegram: 2 },
    { desde: '2030-01-15T11:00:00Z', mensajes_web: 0, mensajes_telegram: 0 },
    { desde: '2030-01-15T12:00:00Z', mensajes_web: 2, mensajes_telegram: 0 }
  ];
  const m = chartModel(series, CHARTS[0].keys, { width: 300, height: 104 });
  assert.equal(m.max, 4);
  assert.equal(m.total, 6);
  assert.equal(m.bars.length, 3, 'el intervalo sin mensajes no dibuja barras');
  const [web, tg] = m.bars.filter((b) => b.at === series[0].desde);
  assert.equal(web.h + tg.h, 100);
  assert.equal(tg.y + tg.h, web.y, 'la segunda serie se apila encima');
  assert.equal(m.bars.find((b) => b.at === series[2].desde).h, 50);
});

test('filas de ejecuciones del agente', () => {
  const rows = agentRunRows([{ id: '1', started_at: '2030-01-15T12:00:00Z', status: 'error', model: 'gemini-flash-lite-latest',
    findings_saved: 0, findings_proposed: 0, prompt_tokens: 0, completion_tokens: 0, error_code: 'GEMINI_QUOTA', error_message_sanitized: 'cuota' }]);
  assert.equal(rows[0].statusLabel, 'Error');
  assert.equal(rows[0].error, 'GEMINI_QUOTA · cuota');
  assert.deepEqual(agentRunRows(null), []);
});
