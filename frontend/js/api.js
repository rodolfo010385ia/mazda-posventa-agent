import { AuthError, clearSession, getValidAccessToken } from './auth.js';
import { UUID_REGEX } from './validators.js';

export class ApiError extends Error {
  constructor(message, { status = 500, code = 'API_ERROR', retryable = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.retryable = retryable;
  }
}

async function supabaseRestGet(config, accessToken, pathAndQuery) {
  const token = accessToken || getValidAccessToken();
  let res;
  try {
    res = await fetch(`${config.supabaseUrl}/rest/v1/${pathAndQuery}`, {
      method: 'GET',
      headers: {
        apikey: config.supabaseAnonKey,
        Authorization: `Bearer ${token}`,
        Accept: 'application/json'
      }
    });
  } catch {
    throw new ApiError('No fue posible conectar con Supabase REST local.', {
      status: 503,
      code: 'UPSTREAM_UNAVAILABLE',
      retryable: true
    });
  }

  if (res.status === 401) {
    clearSession();
    throw new AuthError('Tu sesión expiró. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  if (res.status === 403) {
    throw new ApiError('Acceso denegado por políticas RLS de Supabase.', {
      status: 403,
      code: 'FORBIDDEN'
    });
  }
  if (!res.ok) {
    throw new ApiError(`Error al consultar datos de solo lectura (HTTP ${res.status}).`, {
      status: res.status,
      code: 'READ_ERROR',
      retryable: res.status >= 500
    });
  }
  return res.json();
}

// Lecturas complementarias del tablero: si RLS o la red las rechazan, el Panel sigue
// funcionando y el tablero lo indica; un 401 sí termina la sesión.
async function optionalRestGet(config, accessToken, pathAndQuery) {
  try {
    return await supabaseRestGet(config, accessToken, pathAndQuery);
  } catch (err) {
    if (err instanceof ApiError) return null;
    throw err;
  }
}

export const DASHBOARD_EVENTS_LOOKBACK_DAYS = 8;

export function buildDashboardEventsQuery(now = new Date()) {
  const since = new Date(now.getTime() - DASHBOARD_EVENTS_LOOKBACK_DAYS * 24 * 60 * 60 * 1000).toISOString();
  return `approval_events?select=id,request_id,actor_type,action,created_at&created_at=gte.${encodeURIComponent(since)}&order=created_at.desc&limit=1000`;
}

// Eventos de ciclo de vida medidos en BD (migración 026): quemadas y cambios de estado.
export function buildRequestEventsQuery(now = new Date()) {
  const since = new Date(now.getTime() - DASHBOARD_EVENTS_LOOKBACK_DAYS * 24 * 60 * 60 * 1000).toISOString();
  return `service_request_events?select=request_id,dealer_id,event_type,metadata_sanitized,occurred_at&event_type=in.(burned_detected,status_changed)&occurred_at=gte.${encodeURIComponent(since)}&order=occurred_at.desc&limit=2000`;
}

export async function fetchAdvisorWorkspaceData(config, accessToken) {
  const [profiles, dealers, services, requests, slots, appointments, holds, dealerServices, events, requestEvents] = await Promise.all([
    supabaseRestGet(config, accessToken, 'advisor_profiles?select=user_id,dealer_id,role,display_name,is_active&limit=1'),
    supabaseRestGet(config, accessToken, 'dealers?select=id,code,name,city,state,timezone,is_active'),
    supabaseRestGet(config, accessToken, 'services?select=id,code,name,service_category,default_duration_minutes&is_active=eq.true'),
    supabaseRestGet(
      config,
      accessToken,
      'service_requests?select=id,request_number,customer_id,vehicle_id,dealer_id,service_id,service_type,status,channel,customer_description,symptom_data,ai_triage,is_safety_critical,preferred_slot_start,preferred_slot_end,created_at,updated_at,customers!service_requests_customer_id_fkey(id,first_name,last_name,preferred_contact_channel,phone,email),vehicles(id,make,model,model_year,odometer_km,vin_demo,plate_demo)&order=created_at.desc&limit=100'
    ),
    supabaseRestGet(config, accessToken, 'availability_slots?select=id,dealer_id,service_type,starts_at,ends_at,capacity,reserved_count,held_count,is_active&is_active=eq.true&order=starts_at.asc'),
    supabaseRestGet(config, accessToken, 'appointments?select=id,request_id,slot_id,status,confirmation_code,confirmed_at'),
    supabaseRestGet(config, accessToken, 'slot_holds?select=id,request_id,slot_id,status,hold_token,expires_at&status=eq.active'),
    optionalRestGet(config, accessToken, 'dealer_services?select=dealer_id,service_id,duration_minutes_override&is_active=eq.true'),
    optionalRestGet(config, accessToken, buildDashboardEventsQuery()),
    optionalRestGet(config, accessToken, buildRequestEventsQuery())
  ]);

  const advisorProfile = Array.isArray(profiles) && profiles.length > 0 ? profiles[0] : null;
  if (!advisorProfile || !advisorProfile.is_active) {
    throw new ApiError('El usuario autenticado no tiene un perfil de asesor activo en advisor_profiles.', {
      status: 403,
      code: 'ADVISOR_INACTIVE_OR_UNAUTHORIZED'
    });
  }

  return {
    advisorProfile,
    dealers: Array.isArray(dealers) ? dealers : [],
    services: Array.isArray(services) ? services : [],
    requests: Array.isArray(requests) ? requests : [],
    slots: Array.isArray(slots) ? slots : [],
    appointments: Array.isArray(appointments) ? appointments : [],
    holds: Array.isArray(holds) ? holds : [],
    dealerServices: Array.isArray(dealerServices) ? dealerServices : [],
    events: Array.isArray(events) ? events : [],
    requestEvents: Array.isArray(requestEvents) ? requestEvents : null,
    dashboardWarnings: [
      ...(dealerServices === null ? ['No se pudo leer la duración por agencia; se usa la duración base del servicio.'] : []),
      ...(events === null ? ['No se pudieron leer los eventos recientes; «Rechazos post-4 PM» y «Resueltas hoy» pueden quedar en cero.'] : [])
    ]
  };
}

export const HISTORY_PAGE_SIZE = 50;

export function buildApprovalEventsQuery(requestId, { limit = HISTORY_PAGE_SIZE, offset = 0 } = {}) {
  if (!UUID_REGEX.test(String(requestId || ''))) {
    throw new ApiError('Identificador de solicitud inválido para consultar historial.', {
      status: 400,
      code: 'VALIDATION_ERROR'
    });
  }
  const safeLimit = Math.min(Math.max(Number(limit) || HISTORY_PAGE_SIZE, 1), 101);
  const safeOffset = Math.max(Number(offset) || 0, 0);
  return `approval_events?select=id,request_id,actor_type,action,previous_status,new_status,observations,metadata,created_at&request_id=eq.${encodeURIComponent(requestId)}&order=created_at.desc,id.desc&limit=${safeLimit}&offset=${safeOffset}`;
}

export async function fetchRequestApprovalEvents(config, accessToken, requestId, { pageSize = HISTORY_PAGE_SIZE, offset = 0 } = {}) {
  const safePageSize = Math.min(Math.max(Number(pageSize) || HISTORY_PAGE_SIZE, 1), 100);
  const safeOffset = Math.max(Number(offset) || 0, 0);
  const path = buildApprovalEventsQuery(requestId, { limit: safePageSize + 1, offset: safeOffset });
  const rows = await supabaseRestGet(config, accessToken, path);
  const list = Array.isArray(rows) ? rows : [];
  const hasMore = list.length > safePageSize;
  const events = hasMore ? list.slice(0, safePageSize) : list;
  return {
    events,
    hasMore,
    nextOffset: safeOffset + events.length
  };
}

export async function sendAdvisorDecision(config, accessToken, payload) {
  const token = accessToken || getValidAccessToken();
  let res;
  try {
    res = await fetch(config.n8nApprovalWebhookUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({
        contract_version: '1.0',
        ...payload
      })
    });
  } catch {
    throw new ApiError(
      'No fue posible contactar al webhook de Workflow 02 en n8n (verifica que el servicio esté activo y accesible).',
      { status: 503, code: 'UPSTREAM_UNAVAILABLE', retryable: true }
    );
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (res.status === 401 || (data && data.http_status === 401)) {
    clearSession();
    throw new AuthError('La sesión del asesor expiró o el token fue rechazado.', 'SESSION_EXPIRED', 401);
  }

  if (!res.ok || !data || data.ok !== true) {
    const errCode = (data && (data.error_code || (data.error && data.error.code))) || `HTTP_${res.status}`;
    const errMsg = (data && ((data.error && data.error.message_es) || data.message))
      || (res.status === 404 ? 'Endpoint de aprobación no disponible en local.' : 'Error al procesar la decisión del asesor.');
    throw new ApiError(errMsg, {
      status: (data && data.http_status) || res.status || 500,
      code: errCode,
      retryable: Boolean(data && data.retryable) || res.status >= 500
    });
  }

  return data;
}

export async function triggerBookingOutboxWorker(config, accessToken) {
  const token = accessToken || getValidAccessToken();
  const base = String(config.apiBaseUrl || '').trim().replace(/\/+$/, '');
  const endpoint = base ? `${base}/api/v1/appointments/outbox/process` : '/api/v1/appointments/outbox/process';

  let res;
  try {
    res = await fetch(endpoint, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: '{}'
    });
  } catch {
    throw new ApiError('No fue posible contactar a la API para procesar la cola de confirmaciones.', {
      status: 503,
      code: 'UPSTREAM_UNAVAILABLE',
      retryable: true
    });
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (res.status === 401) {
    clearSession();
    throw new AuthError('Tu sesión expiró. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  if (!res.ok || !data || data.ok !== true) {
    const errMsg = (data && (data.message_es || data.message)) || `Error al procesar la cola (HTTP ${res.status}).`;
    throw new ApiError(errMsg, {
      status: res.status || 500,
      code: (data && data.error_code) || `HTTP_${res.status}`,
      retryable: res.status >= 500
    });
  }

  return data;
}
