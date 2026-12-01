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
export const SECTIONS = ['resumen', 'eventos', 'traza'];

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
