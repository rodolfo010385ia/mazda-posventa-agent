// Pruebas del modelo de la Consola de auditoría (sin red ni DOM).
// Ejecutar: node --test tests/qa/test_audit_model.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

const {
  buildRange, componentTiles, formatMs, parseSection, parseTraceQuery, prettyJson, traceRows
} = await import('../../frontend/js/audit-model.js');

test('rango de periodo', () => {
  const now = new Date('2026-12-01T12:00:00Z');
  const r = buildRange('24h', now);
  assert.equal(r.from, '2026-11-30T12:00:00.000Z');
  assert.equal(r.to, '2026-12-01T12:01:00.000Z');
  assert.equal(buildRange('desconocido', now).from, r.from, 'periodo inválido usa 24 h');
});

test('estado de componentes: error > advertencia > operando > sin eventos', () => {
  const tiles = componentTiles({ components: [
    { component: 'api', total: 40, errors: 2, warnings: 5, p95_ms: 380 },
    { component: 'slack', total: 3, errors: 0, warnings: 1, p95_ms: 210 },
    { component: 'email', total: 2, errors: 0, warnings: 0, p95_ms: 900 }
  ] });
  const byId = Object.fromEntries(tiles.map((t) => [t.id, t.state]));
  assert.equal(byId.api, 'error');
  assert.equal(byId.slack, 'warning');
  assert.equal(byId.email, 'ok');
  assert.equal(byId.gemini, 'idle');
  assert.equal(tiles.length, 9);
});

test('búsqueda de traza: folio o correlation_id', () => {
  assert.deepEqual(parseTraceQuery('req-drf-12129a8d'), { p_folio: 'REQ-DRF-12129A8D', p_correlation_id: null });
  assert.deepEqual(parseTraceQuery('corr_tg_344_5f2a'), { p_folio: null, p_correlation_id: 'corr_tg_344_5f2a' });
  assert.equal(parseTraceQuery(''), null);
  assert.equal(parseTraceQuery('<script>'), null);
});

test('filas de traza con etiquetas legibles', () => {
  const rows = traceRows({ items: [
    { at: '2026-11-30T23:10:00Z', source: 'audit_events', component: 'api', direction: 'inbound', level: 'info', title: 'POST /api/v1/requests/draft', detail: '201 · 160 ms', ref_id: 'a1' },
    { at: '2026-11-30T23:12:10Z', source: 'delivery_logs', component: 'slack', direction: 'outbound', level: 'error', title: 'slack_pending_approval', detail: 'failed · invalid_auth', ref_id: 'b2' }
  ] });
  assert.equal(rows[0].source, 'Entrada/salida');
  assert.equal(rows[0].isAudit, true);
  assert.equal(rows[1].component, 'Slack');
  assert.equal(rows[1].direction, 'salida');
  assert.equal(rows[1].isAudit, false);
  assert.deepEqual(traceRows(null), []);
});

test('formatos y secciones', () => {
  assert.equal(formatMs(4012), '4.0 s');
  assert.equal(formatMs(38), '38 ms');
  assert.equal(formatMs(null), '—');
  assert.equal(prettyJson(null), '(sin contenido)');
  assert.equal(prettyJson({ a: 1 }), '{\n  "a": 1\n}');
  assert.equal(parseSection('#eventos'), 'eventos');
  assert.equal(parseSection('#settings'), 'resumen');
});
