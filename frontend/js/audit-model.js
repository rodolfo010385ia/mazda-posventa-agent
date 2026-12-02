// Modelo de la Consola de auditoría (funciones puras, sin DOM ni red).

export const PERIODS = [
  { id: '1h', label: 'Última hora', ms: 60 * 60 * 1000 },
  { id: '24h', label: 'Últimas 24 h', ms: 24 * 60 * 60 * 1000 },
  { id: '7d', label: '7 días', ms: 7 * 24 * 60 * 60 * 1000 },
  { id: '30d', label: '30 días (retención)', ms: 30 * 24 * 60 * 60 * 1000 }
];

export const COMPONENTS = [
  { id: 'web', label: 'Web' },
  { id: 'telegram', label: 'Telegram' },
  { id: 'n8n', label: 'n8n' },
  { id: 'gemini', label: 'Gemini' },
  { id: 'api', label: 'API' },
  { id: 'db', label: 'Base de datos' },
  { id: 'worker', label: 'Worker' },
  { id: 'slack', label: 'Slack' },
  { id: 'email', label: 'Correo' }
];

export const DIRECTION_LABELS = { inbound: 'entrada', outbound: 'salida', error: 'error' };
export const SECTIONS = ['resumen', 'monitoreo', 'eventos', 'conversaciones', 'flujos', 'gemini', 'hallazgos', 'traza'];

export function componentLabel(id) {
  const c = COMPONENTS.find((x) => x.id === id);
  return c ? c.label : String(id || '—');
}

export function buildRange(periodId, now = new Date()) {
  const period = PERIODS.find((p) => p.id === periodId) || PERIODS[1];
  const to = new Date(now.getTime() + 60 * 1000);
  return { from: new Date(now.getTime() - period.ms).toISOString(), to: to.toISOString() };
}

// Estado de cada componente para el mapa: error > advertencia > operando > sin eventos.
export function componentTiles(summary) {
  const byId = new Map(((summary && summary.components) || []).map((c) => [c.component, c]));
  return COMPONENTS.map((c) => {
    const s = byId.get(c.id);
    if (!s) return { ...c, state: 'idle', total: 0, errors: 0, warnings: 0, p95: null, lastAt: null };
    const state = s.errors > 0 ? 'error' : s.warnings > 0 ? 'warning' : 'ok';
    return { ...c, state, total: s.total, errors: s.errors, warnings: s.warnings, p95: s.p95_ms, lastAt: s.last_at };
  });
}

export function stateLabel(state) {
  return { error: 'Con errores', warning: 'Con advertencias', ok: 'Operando', idle: 'Sin eventos' }[state] || state;
}

export function formatMs(ms) {
  if (ms === null || ms === undefined || !Number.isFinite(Number(ms))) return '—';
  const n = Number(ms);
  return n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`;
}

export function prettyJson(value) {
  if (value === null || value === undefined) return '(sin contenido)';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

// La búsqueda de traza acepta folio (REQ-…) o correlation_id; decide cuál enviar a la RPC.
export function parseTraceQuery(query) {
  const q = String(query || '').trim();
  if (!q) return null;
  if (/^REQ-[A-Za-z0-9-]{4,40}$/i.test(q)) return { p_folio: q.toUpperCase(), p_correlation_id: null };
  if (/^[A-Za-z0-9_.:-]{6,128}$/.test(q)) return { p_folio: null, p_correlation_id: q };
  return null;
}

export const TRACE_SOURCE_LABELS = {
  audit_events: 'Entrada/salida',
  service_request_events: 'Ciclo de vida',
  approval_events: 'Decisión',
  delivery_logs: 'Entrega',
  error_logs: 'Error',
  conversation_turn_logs: 'Turno IA'
};

export function traceRows(trace) {
  const items = (trace && Array.isArray(trace.items)) ? trace.items : [];
  return items.map((it) => ({
    at: it.at,
    source: TRACE_SOURCE_LABELS[it.source] || it.source,
    component: componentLabel(it.component),
    componentId: it.component,
    direction: DIRECTION_LABELS[it.direction] || it.direction,
    level: it.level || 'info',
    title: it.title || '',
    detail: it.detail || '',
    refId: it.ref_id,
    isAudit: it.source === 'audit_events'
  }));
}

// Rutas por hash: #resumen, #eventos, #traza (nombres simples compatibles con enlaces compartidos).
export function parseSection(hash) {
  const s = String(hash || '').replace(/^#\/?/, '').split('/')[0];
  return SECTIONS.includes(s) ? s : 'resumen';
}

// Convierte los eventos de una conversación en burbujas (cliente / bot) y pasos internos.
export function conversationItems(events) {
  const list = Array.isArray(events) ? events : [];
  return list.map((e) => {
    const isChannel = e.component === 'telegram' || e.component === 'web';
    let kind = 'step';
    if (isChannel && e.direction === 'inbound') kind = 'client';
    else if (isChannel && e.direction === 'outbound') kind = 'bot';
    const text = kind === 'client' ? (e.payload_in && e.payload_in.text) : kind === 'bot' ? (e.payload_out && e.payload_out.text) : '';
    const meta = e.metadata || {};
    return {
      id: e.id,
      kind,
      at: e.occurred_at,
      component: e.component,
      operation: e.operation,
      level: e.level,
      text: text || '',
      durationMs: e.duration_ms,
      tokens: Number.isFinite(Number(meta.total_tokens)) ? Number(meta.total_tokens) : null,
      payloadIn: e.payload_in,
      payloadOut: e.payload_out,
      requestNumber: e.request_number,
      execution: e.n8n_execution_id
    };
  });
}

// Recorrido de nodos de un evento «flujo: …» del colector.
export function flowNodes(event) {
  const nodes = (event && event.metadata && Array.isArray(event.metadata.nodos)) ? event.metadata.nodos : [];
  const maxMs = Math.max(1, ...nodes.map((n) => Number(n.ms) || 0));
  return nodes.map((n) => ({
    name: n.nodo,
    type: n.tipo || '',
    ms: Number(n.ms) || 0,
    pct: Math.max(2, Math.round(((Number(n.ms) || 0) / maxMs) * 100)),
    state: n.estado === 'success' ? 'ok' : 'error',
    error: n.error || '',
    run: n.ejecucion || 0
  }));
}

export function geminiStats(conversations) {
  const list = Array.isArray(conversations) ? conversations : [];
  return {
    conversations: list.length,
    calls: list.reduce((a, c) => a + (Number(c.gemini_calls) || 0), 0),
    tools: list.reduce((a, c) => a + (Number(c.tool_calls) || 0), 0),
    tokens: list.reduce((a, c) => a + (Number(c.total_tokens) || 0), 0),
    withErrors: list.filter((c) => Number(c.errors) > 0).length
  };
}

export const FINDING_STATUS_LABELS = { abierto: 'Abierto', revisado: 'Revisado', descartado: 'Descartado', sin_actividad: 'Sin actividad' };

// Enlaces de evidencia: correlation_id → Traza, ejecución n8n → Flujos, evento → Eventos.
export function findingEvidence(finding) {
  const ev = (finding && finding.evidence) || {};
  const links = [];
  for (const c of ev.correlation_ids || ev.referencias || []) links.push({ type: 'traza', value: c, label: c });
  for (const x of ev.ejecuciones || []) links.push({ type: 'flujo', value: String(x), label: `ejecución #${x}` });
  for (const e of ev.eventos || []) links.push({ type: 'evento', value: e, label: `evento ${String(e).slice(0, 8)}` });
  for (const r of ev.solicitudes || []) links.push({ type: 'solicitud', value: r, label: `solicitud ${String(r).slice(0, 8)}` });
  return links.slice(0, 12);
}

export function findingCounts(findings) {
  const list = Array.isArray(findings) ? findings : [];
  const open = list.filter((f) => f.status === 'abierto');
  return {
    open: open.length,
    high: open.filter((f) => f.severity === 'alta').length,
    reviewed: list.filter((f) => f.status === 'revisado').length,
    total: list.length
  };
}
