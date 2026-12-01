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

test('conversación: burbujas de cliente y bot, pasos internos con tokens', async () => {
  const { conversationItems } = await import('../../frontend/js/audit-model.js');
  const items = conversationItems([
    { id: '1', component: 'telegram', direction: 'inbound', operation: 'mensaje recibido', payload_in: { text: 'Quiero cita' } },
    { id: '2', component: 'gemini', direction: 'outbound', operation: 'gemini.generate · Google Gemini Chat Model', duration_ms: 693, metadata: { total_tokens: 4340 } },
    { id: '3', component: 'telegram', direction: 'outbound', operation: 'respuesta enviada', payload_out: { text: '¿En qué agencia?' }, request_number: 'REQ-DRF-ABCDEF12' }
  ]);
  assert.deepEqual(items.map((i) => i.kind), ['client', 'step', 'bot']);
  assert.equal(items[0].text, 'Quiero cita');
  assert.equal(items[1].tokens, 4340);
  assert.equal(items[2].requestNumber, 'REQ-DRF-ABCDEF12');
});

test('recorrido de nodos y estadísticas de Gemini', async () => {
  const { flowNodes, geminiStats } = await import('../../frontend/js/audit-model.js');
  const nodes = flowNodes({ metadata: { nodos: [
    { nodo: 'Webhook', ms: 1, estado: 'success' },
    { nodo: 'Llamar Orquestador Central', ms: 4000, estado: 'success' },
    { nodo: 'Llamar FastAPI Draft V2.7', ms: 74, estado: 'error', error: '409' }
  ] } });
  assert.equal(nodes[1].pct, 100);
  assert.equal(nodes[2].state, 'error');
  assert.equal(nodes[0].pct, 2, 'barra mínima visible');
  assert.deepEqual(flowNodes(null), []);
  const st = geminiStats([{ gemini_calls: 3, tool_calls: 2, total_tokens: 26446, errors: 0 }, { gemini_calls: 1, tool_calls: 0, total_tokens: 4000, errors: 1 }]);
  assert.deepEqual(st, { conversations: 2, calls: 4, tools: 2, tokens: 30446, withErrors: 1 });
});

test('reporte de errores del navegador: sin consulta en URLs, límite y deduplicación', async () => {
  globalThis.window = undefined;
  const { buildErrorPayload, shouldSend, resetReporterState, currentPage } = await import('../../frontend/js/error-reporter.js');
  const p = buildErrorPayload(
    { message: 'TypeError: x', source: 'http://h/js/chat.js?token=abc', stack: 'at f (http://h/js/chat.js?token=abc:10:2)', line: 10 },
    { pathname: '/chat.html', userAgent: 'test', reference: 'corr_web_1_aaaaaaaa' }
  );
  assert.equal(p.page, 'chat.html');
  assert.equal(p.source, 'http://h/js/chat.js');
  assert.ok(!p.stack.includes('token=abc'));
  assert.equal(p.reference, 'corr_web_1_aaaaaaaa');
  assert.equal(currentPage('/x/otra.html'), 'otra');
  resetReporterState();
  assert.equal(shouldSend(p, 1000), true);
  assert.equal(shouldSend(p, 2000), false, 'mismo error dentro de 60 s no se repite');
  assert.equal(shouldSend(p, 70_000), true);
  resetReporterState();
  let sentCount = 0;
  for (let i = 0; i < 15; i += 1) if (shouldSend({ ...p, message: `e${i}` }, 1000)) sentCount += 1;
  assert.equal(sentCount, 10, 'máximo 10 reportes por página');
});

test('hallazgos: enlaces de evidencia y conteos', async () => {
  const { findingEvidence, findingCounts } = await import('../../frontend/js/audit-model.js');
  const links = findingEvidence({ evidence: { correlation_ids: ['corr_tg_1'], ejecuciones: ['344'], eventos: ['aaaaaaaa-bbbb'] } });
  assert.deepEqual(links.map((l) => l.type), ['traza', 'flujo', 'evento']);
  assert.equal(links[1].label, 'ejecución #344');
  assert.deepEqual(findingEvidence(null), []);
  const c = findingCounts([
    { status: 'abierto', severity: 'alta' }, { status: 'abierto', severity: 'media' },
    { status: 'revisado', severity: 'alta' }, { status: 'descartado', severity: 'baja' }
  ]);
  assert.deepEqual(c, { open: 2, high: 1, reviewed: 1, total: 4 });
});
