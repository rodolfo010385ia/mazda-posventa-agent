const SESSION_KEY = 'mazda_posventa_session_v1';

export class AuthError extends Error {
  constructor(message, code = 'AUTH_ERROR', status = 401) {
    super(message);
    this.name = 'AuthError';
    this.code = code;
    this.status = status;
  }
}

export function loadStoredSession() {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw);
    if (!session || typeof session.access_token !== 'string' || !session.access_token) {
      return null;
    }
    if (session.expires_at && Date.now() / 1000 >= Number(session.expires_at)) {
      clearStoredSession();
      return { expired: true };
    }
    return session;
  } catch {
    return null;
  }
}

export function saveStoredSession(session) {
  window.sessionStorage.setItem(SESSION_KEY, JSON.stringify({
    access_token: session.access_token,
    expires_at: session.expires_at || null,
    user: session.user ? { id: session.user.id, email: session.user.email } : null
  }));
}

export function clearStoredSession() {
  window.sessionStorage.removeItem(SESSION_KEY);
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

  const session = {
    access_token: body.access_token,
    expires_at: body.expires_at || (body.expires_in ? Math.floor(Date.now() / 1000) + Number(body.expires_in) : null),
    user: body.user ? { id: body.user.id, email: body.user.email } : null
  };
  saveStoredSession(session);
  return session;
}

export async function verifySession(config, accessToken) {
  if (!config.supabaseUrl || !config.supabaseAnonKey || !accessToken) {
    throw new AuthError('Sesión ausente o configuración incompleta.', 'AUTH_REQUIRED', 401);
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
    clearStoredSession();
    throw new AuthError('Tu sesión expiró o dejó de ser válida. Inicia sesión nuevamente.', 'SESSION_EXPIRED', 401);
  }
  if (!res.ok) {
    throw new AuthError('Error al verificar la sesión del asesor.', 'AUTH_ERROR', res.status);
  }
  return res.json();
}

export async function signOut(config, accessToken) {
  clearStoredSession();
  if (!config.supabaseUrl || !config.supabaseAnonKey || !accessToken) return;
  try {
    await fetch(`${config.supabaseUrl}/auth/v1/logout`, {
      method: 'POST',
      headers: {
        apikey: config.supabaseAnonKey,
        Authorization: `Bearer ${accessToken}`
      }
    });
  } catch {
    // El cierre local de sesión ya se ejecutó.
  }
}
