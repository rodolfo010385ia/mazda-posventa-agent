// Gestión de sesión exclusivamente en memoria JavaScript (mitigación B-03).
// Nunca persiste access_token ni refresh_token en sessionStorage, localStorage, IndexedDB o cookies.

const LEGACY_SESSION_KEY = 'mazda_posventa_session_v1';

// Decisión del prototipo: 15 minutos de inactividad (no existía un valor fijo previo en código).
export const DEFAULT_IDLE_TIMEOUT_MS = 15 * 60 * 1000;
const IDLE_ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'click', 'touchstart'];

let memorySession = null;
let sessionEpoch = 0;
let isLoggingOut = false;

let idleTimerId = null;
let idleTimeoutMs = DEFAULT_IDLE_TIMEOUT_MS;
let idleTimeoutCallback = null;
let idleTarget = null;
let idleListenersAttached = false;

export class AuthError extends Error {
  constructor(message, code = 'AUTH_ERROR', status = 401) {
    super(message);
    this.name = 'AuthError';
    this.code = code;
    this.status = status;
  }
}

function purgeLegacyStorage() {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.removeItem(LEGACY_SESSION_KEY);
    }
  } catch {
    // Ignorar errores de acceso restringido a Web Storage.
  }
}

export function isSessionExpired(session = memorySession, nowSec = Date.now() / 1000) {
  if (!session || typeof session.access_token !== 'string' || !session.access_token) {
    return true;
  }
  if (session.expires_at !== null && session.expires_at !== undefined) {
    return Number(nowSec) >= Number(session.expires_at);
  }
  return false;
}

export function getSessionEpoch() {
  return sessionEpoch;
}

export function getActiveSession() {
  if (!memorySession) return null;
  if (isSessionExpired(memorySession)) {
    clearSession();
    return null;
  }
  return {
    expires_at: memorySession.expires_at,
    user: memorySession.user ? { ...memorySession.user } : null
  };
}

export function getValidAccessToken() {
  if (!memorySession || typeof memorySession.access_token !== 'string' || !memorySession.access_token) {
    throw new AuthError('Sesión ausente. Inicia sesión nuevamente.', 'AUTH_REQUIRED', 401);
  }
  if (isSessionExpired(memorySession)) {
    clearSession();
    throw new AuthError('Tu sesión expiró. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  return memorySession.access_token;
}

function handleIdleActivity() {
  if (!memorySession || isSessionExpired(memorySession)) {
    stopIdleMonitor();
    return;
  }
  scheduleIdleTimer();
}

function scheduleIdleTimer() {
  if (idleTimerId !== null) {
    clearTimeout(idleTimerId);
    idleTimerId = null;
  }
  if (!memorySession) return;
  idleTimerId = setTimeout(() => {
    idleTimerId = null;
    if (!memorySession) return;
    const cb = idleTimeoutCallback;
    clearSession();
    if (typeof cb === 'function') {
      cb();
    }
  }, idleTimeoutMs);
}

export function startIdleMonitor({
  timeoutMs = DEFAULT_IDLE_TIMEOUT_MS,
  onTimeout = null,
  target = typeof document !== 'undefined' ? document : null
} = {}) {
  stopIdleMonitor();
  if (!memorySession) return;
  const parsed = Number(timeoutMs);
  idleTimeoutMs = Number.isFinite(parsed) && parsed > 0 ? parsed : DEFAULT_IDLE_TIMEOUT_MS;
  idleTimeoutCallback = typeof onTimeout === 'function' ? onTimeout : null;
  idleTarget = target;

  if (idleTarget && typeof idleTarget.addEventListener === 'function' && !idleListenersAttached) {
    for (const evName of IDLE_ACTIVITY_EVENTS) {
      idleTarget.addEventListener(evName, handleIdleActivity, { passive: true });
    }
    idleListenersAttached = true;
  }
  scheduleIdleTimer();
}

export function stopIdleMonitor() {
  if (idleTimerId !== null) {
    clearTimeout(idleTimerId);
    idleTimerId = null;
  }
  if (idleTarget && typeof idleTarget.removeEventListener === 'function' && idleListenersAttached) {
    for (const evName of IDLE_ACTIVITY_EVENTS) {
      idleTarget.removeEventListener(evName, handleIdleActivity);
    }
  }
  idleListenersAttached = false;
  idleTarget = null;
  idleTimeoutCallback = null;
}

export function clearSession() {
  memorySession = null;
  sessionEpoch += 1;
  stopIdleMonitor();
  purgeLegacyStorage();
}

export async function signInWithPassword(config, email, password) {
  if (!config.supabaseUrl || !config.supabaseAnonKey) {
    throw new AuthError(
      'Configura la URL de Supabase local y la ANON_KEY pública antes de iniciar sesión.',
      'CONFIG_MISSING',
      400
    );
  }
  const trimmedEmail = String(email || '').trim();
  const trimmedPwd = String(password || '');
  if (!trimmedEmail || !trimmedPwd) {
    throw new AuthError('Ingresa correo electrónico y contraseña.', 'VALIDATION_ERROR', 400);
  }

  let res;
  try {
    res = await fetch(`${config.supabaseUrl}/auth/v1/token?grant_type=password`, {
      method: 'POST',
      headers: {
        apikey: config.supabaseAnonKey,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ email: trimmedEmail, password: trimmedPwd })
    });
  } catch {
    throw new AuthError('No fue posible conectar con Supabase Auth local.', 'AUTH_UNREACHABLE', 503);
  }

  let body = {};
  try {
    body = await res.json();
  } catch {
    body = {};
  }

  if (!res.ok || !body.access_token) {
    const msg = res.status === 400 || res.status === 401
      ? 'Credenciales inválidas o usuario no autorizado en Supabase Auth local.'
      : (body.error_description || body.msg || 'Error al autenticar sesión.');
    throw new AuthError(msg, 'AUTH_FAILED', res.status || 401);
  }

  purgeLegacyStorage();
  sessionEpoch += 1;
  memorySession = {
    access_token: body.access_token,
    expires_at: body.expires_at || (body.expires_in ? Math.floor(Date.now() / 1000) + Number(body.expires_in) : null),
    user: body.user ? { id: body.user.id, email: body.user.email } : null
  };

  return getActiveSession();
}

export async function verifySession(config) {
  const accessToken = getValidAccessToken();
  if (!config.supabaseUrl || !config.supabaseAnonKey) {
    throw new AuthError('Configuración de Supabase incompleta.', 'CONFIG_MISSING', 400);
  }
  let res;
  try {
    res = await fetch(`${config.supabaseUrl}/auth/v1/user`, {
      method: 'GET',
      headers: {
        apikey: config.supabaseAnonKey,
        Authorization: `Bearer ${accessToken}`
      }
    });
  } catch {
    throw new AuthError('No se pudo validar la sesión con Supabase Auth local.', 'AUTH_UNREACHABLE', 503);
  }

  if (res.status === 401 || res.status === 403) {
    clearSession();
    throw new AuthError('Tu sesión expiró o dejó de ser válida. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  if (!res.ok) {
    throw new AuthError('Error al verificar la sesión del asesor.', 'AUTH_ERROR', res.status);
  }
  return res.json();
}

export async function signOut(config) {
  if (isLoggingOut) return;
  isLoggingOut = true;
  const tokenToRevoke = memorySession ? memorySession.access_token : null;
  // Invalidar primero el estado local antes de notificar al servidor.
  clearSession();
  try {
    if (!config || !config.supabaseUrl || !config.supabaseAnonKey || !tokenToRevoke) return;
    await fetch(`${config.supabaseUrl}/auth/v1/logout`, {
      method: 'POST',
      headers: {
        apikey: config.supabaseAnonKey,
        Authorization: `Bearer ${tokenToRevoke}`
      }
    });
  } catch {
    // El cierre local de sesión ya se ejecutó; nunca restaurar la sesión por error de red.
  } finally {
    isLoggingOut = false;
  }
}
