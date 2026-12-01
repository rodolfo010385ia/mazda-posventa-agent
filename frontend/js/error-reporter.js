// Reporte de errores de JavaScript hacia la Consola de auditoría (Fase 3).
// Captura errores no controlados y promesas rechazadas, quita la consulta de las URL (puede traer
// tokens de confirmación), limita volumen y nunca interrumpe a la página si el envío falla.

const ENDPOINT = '/api/v1/client-errors';
const MAX_REPORTS_PER_PAGE = 10;
const DEDUP_WINDOW_MS = 60_000;
const KNOWN_PAGES = ['index.html', 'chat.html', 'auditoria.html'];

const sent = new Map();
let total = 0;
let lastReference = null;

export function newReference(now = Date.now()) {
  return `corr_web_${Math.floor(now / 1000)}_${Math.random().toString(16).slice(2, 10).padEnd(8, '0')}`;
}

export function currentPage(pathname = (typeof location !== 'undefined' ? location.pathname : '')) {
  const file = String(pathname || '').split('/').pop() || 'index.html';
  return KNOWN_PAGES.includes(file) ? file : 'otra';
}

const stripQuery = (value) => String(value || '').split(/[?#]/)[0];

export function buildErrorPayload({ kind = 'error', message, source, line, column, stack, action } = {}, env = {}) {
  const text = String(message || 'Error sin mensaje').slice(0, 500);
  return {
    page: currentPage(env.pathname),
    kind,
    message: text,
    source: source ? stripQuery(source).slice(0, 300) : null,
    line: Number.isFinite(line) ? line : null,
    column: Number.isFinite(column) ? column : null,
    stack: stack ? String(stack).replace(/\?[^\s):]*/g, '').slice(0, 4000) : null,
    url_path: stripQuery(env.pathname ?? (typeof location !== 'undefined' ? location.pathname : '')).slice(0, 300) || null,
    action: action ? String(action).slice(0, 120) : null,
    reference: env.reference || newReference(),
    user_agent: String(env.userAgent ?? (typeof navigator !== 'undefined' ? navigator.userAgent : '')).slice(0, 200) || null
  };
}

export function shouldSend(payload, now = Date.now()) {
  if (total >= MAX_REPORTS_PER_PAGE) return false;
  const key = `${payload.kind}|${payload.message}|${payload.source}|${payload.line}`;
  const prev = sent.get(key);
  if (prev && now - prev < DEDUP_WINDOW_MS) return false;
  sent.set(key, now);
  total += 1;
  return true;
}

export function resetReporterState() {
  sent.clear();
  total = 0;
}

// Envía el reporte y devuelve el código de referencia para mostrarlo al usuario si se quiere.
export function reportError(details, env = {}) {
  const payload = buildErrorPayload(details, env);
  lastReference = payload.reference;
  if (!shouldSend(payload)) return payload.reference;
  try {
    fetch(ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Correlation-ID': payload.reference },
      body: JSON.stringify(payload),
      keepalive: true
    }).catch(() => {});
  } catch {
    // El reporte nunca debe romper la página.
  }
  return payload.reference;
}

export function getLastErrorReference() {
  return lastReference;
}

export function installErrorReporter() {
  if (typeof window === 'undefined' || window.__mazdaErrorReporter) return;
  window.__mazdaErrorReporter = true;
  window.addEventListener('error', (ev) => {
    if (!ev || !ev.message) return; // errores de recursos (img/css) no traen mensaje útil
    reportError({ kind: 'error', message: ev.message, source: ev.filename, line: ev.lineno, column: ev.colno, stack: ev.error && ev.error.stack });
  });
  // Violaciones de la política de seguridad (CSP): estilos o scripts bloqueados sin aviso visible.
  window.addEventListener('securitypolicyviolation', (ev) => {
    reportError({
      kind: 'csp',
      message: `CSP bloqueó ${ev.effectiveDirective || ev.violatedDirective || 'un recurso'}: ${stripQuery(ev.blockedURI) || 'inline'}`,
      source: ev.sourceFile, line: ev.lineNumber, column: ev.columnNumber
    });
  });
  window.addEventListener('unhandledrejection', (ev) => {
    const reason = ev && ev.reason;
    reportError({ kind: 'unhandledrejection', message: (reason && (reason.message || String(reason))) || 'Promesa rechazada', stack: reason && reason.stack });
  });
}

installErrorReporter();
