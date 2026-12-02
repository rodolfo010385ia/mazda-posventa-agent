// Acceso a datos de la Consola de auditoría: RPC de Supabase con el JWT del administrador.
// La autorización real vive en la base (is_active_admin); aquí solo se traducen los errores.
import { AuthError, clearSession, getValidAccessToken } from './auth.js';

export class AuditApiError extends Error {
  constructor(message, status = 500, code = 'AUDIT_ERROR') {
    super(message);
    this.name = 'AuditApiError';
    this.status = status;
    this.code = code;
  }
}

async function call(config, method, path, body) {
  const token = getValidAccessToken();
  let res;
  try {
    res = await fetch(`${config.supabaseUrl}/rest/v1/${path}`, {
      method,
      headers: {
        apikey: config.supabaseAnonKey,
        Authorization: `Bearer ${token}`,
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {})
      },
      body: body !== undefined ? JSON.stringify(body) : undefined
    });
  } catch {
    throw new AuditApiError('No fue posible conectar con Supabase.', 503, 'UPSTREAM_UNAVAILABLE');
  }
  if (res.status === 401) {
    clearSession();
    throw new AuthError('Tu sesión expiró. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (res.status === 403 || (data && data.code === '42501')) {
    throw new AuditApiError('Tu usuario no tiene rol admin activo para usar la Consola de auditoría.', 403, 'ADMIN_REQUIRED');
  }
  if (!res.ok) {
    throw new AuditApiError((data && data.message) || `Error al consultar la auditoría (HTTP ${res.status}).`, res.status);
  }
  return data;
}

export function fetchProfile(config) {
  return call(config, 'GET', 'advisor_profiles?select=user_id,role,display_name,is_active&limit=1')
    .then((rows) => (Array.isArray(rows) && rows[0]) || null);
}

export const rpc = (config, fn, args) => call(config, 'POST', `rpc/${fn}`, args || {});

export const fetchSummary = (config, range) => rpc(config, 'audit_summary', { p_from: range.from, p_to: range.to });

export const fetchEvents = (config, range, { component = null, level = null, search = null, limit = 200 } = {}) =>
  rpc(config, 'audit_list_events', {
    p_from: range.from, p_to: range.to,
    p_component: component || null, p_level: level || null,
    p_search: search ? String(search).trim() || null : null, p_limit: limit
  });

export const fetchEvent = (config, id) => rpc(config, 'audit_get_event', { p_id: id });

export const fetchTrace = (config, query) => rpc(config, 'audit_trace', query);

export const fetchConversationList = (config, range, limit = 100) =>
  rpc(config, 'audit_conversation_list', { p_from: range.from, p_to: range.to, p_limit: limit });

export const fetchConversation = (config, correlationId) => rpc(config, 'audit_conversation', { p_correlation_id: correlationId });

export const fetchFindings = (config, status = null) => rpc(config, 'audit_findings_list', { p_status: status });

export const setFindingStatus = (config, id, status, note) =>
  rpc(config, 'audit_finding_set_status', { p_id: id, p_status: status, p_note: note || null });

export const runFindingRules = (config, hours = 24) => rpc(config, 'audit_detect_findings', { p_window_hours: hours });

// Monitoreo y KPI (migración 032): lectura solo admin.
export const fetchKpis = (config, range) => rpc(config, 'monitoring_kpis', { p_from: range.from, p_to: range.to });
export const fetchTimeseries = (config, range, bucket) =>
  rpc(config, 'monitoring_timeseries', { p_from: range.from, p_to: range.to, p_bucket: bucket });
export const fetchAgentRuns = (config, limit = 20) => rpc(config, 'monitoring_agent_runs_list', { p_limit: limit });
