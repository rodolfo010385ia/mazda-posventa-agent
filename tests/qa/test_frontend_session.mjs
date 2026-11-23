import test from 'node:test';
import assert from 'node:assert/strict';

function makeStorageMock(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem(k) { return map.has(k) ? map.get(k) : null; },
    setItem(k, v) { map.set(k, String(v)); },
    removeItem(k) { map.delete(k); },
    clear() { map.clear(); },
    dump() { return Object.fromEntries(map.entries()); }
  };
}

function makeEventTargetMock() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      if (listeners.has(type)) listeners.get(type).delete(fn);
    },
    dispatch(type) {
      if (!listeners.has(type)) return;
      for (const fn of listeners.get(type)) fn({ type });
    },
    listenerCount(type) {
      return listeners.has(type) ? listeners.get(type).size : 0;
    },
    totalListeners() {
      let total = 0;
      for (const set of listeners.values()) total += set.size;
      return total;
    }
  };
}

const sessionStorageMock = makeStorageMock({ mazda_posventa_session_v1: '{"access_token":"legacy_leak"}' });
const localStorageMock = makeStorageMock();
globalThis.window = {
  sessionStorage: sessionStorageMock,
  localStorage: localStorageMock
};

const auth = await import('../../frontend/js/auth.js');
const api = await import('../../frontend/js/api.js');
const { createRequestsStore } = await import('../../frontend/js/requests.js');

const CFG = {
  supabaseUrl: 'http://127.0.0.1:54321',
  supabaseAnonKey: 'public-anon-demo-key',
  n8nApprovalWebhookUrl: '/api/v1/approval'
};

test('1-4. Login correcto guarda token solo en memoria y purga Web Storage', async () => {
  auth.clearSession();
  globalThis.fetch = async (url, opts) => {
    assert.equal(url, `${CFG.supabaseUrl}/auth/v1/token?grant_type=password`);
    assert.equal(opts.method, 'POST');
    return {
      ok: true,
      status: 200,
      async json() {
        return {
          access_token: 'jwt_mem_only_12345',
          refresh_token: 'rt_should_not_be_stored',
          expires_in: 3600,
          user: { id: 'u-064', email: 'asesor@example.invalid' }
        };
      }
    };
  };

  const ses = await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');
  assert.equal(ses.user.id, 'u-064');
  assert.equal('access_token' in ses, false);
  assert.equal(auth.getValidAccessToken(), 'jwt_mem_only_12345');
  assert.deepEqual(sessionStorageMock.dump(), {});
  assert.deepEqual(localStorageMock.dump(), {});
});

test('5. Recarga de página (reinicio de estado en memoria) obliga a iniciar sesión', () => {
  auth.clearSession();
  assert.equal(auth.getActiveSession(), null);
  assert.throws(() => auth.getValidAccessToken(), (err) => err instanceof auth.AuthError && err.code === 'AUTH_REQUIRED');
});

test('6. JWT expirado impide nuevas solicitudes autenticadas sin llamar a fetch', async () => {
  auth.clearSession();
  const realNow = Date.now;
  const baseMs = 1_700_000_000_000;
  Date.now = () => baseMs;
  try {
    globalThis.fetch = async () => ({
      ok: true,
      status: 200,
      async json() {
        return {
          access_token: 'jwt_expired_abc',
          expires_at: Math.floor(baseMs / 1000) + 60,
          user: { id: 'u-064', email: 'asesor@example.invalid' }
        };
      }
    });
    await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

    // Simular paso del tiempo más allá de expires_at
    Date.now = () => baseMs + 61_000;

    let fetchCalled = false;
    globalThis.fetch = async () => {
      fetchCalled = true;
      throw new Error('No debería llamarse fetch con JWT expirado');
    };

    await assert.rejects(
      () => api.fetchAdvisorWorkspaceData(CFG, null),
      (err) => err instanceof auth.AuthError && err.code === 'SESSION_EXPIRED'
    );
    assert.equal(fetchCalled, false);
    assert.equal(auth.getActiveSession(), null);
  } finally {
    Date.now = realNow;
  }
});

test('7. Respuesta 401 limpia la sesión en memoria', async () => {
  auth.clearSession();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() {
      return { access_token: 'jwt_401_test', expires_in: 3600, user: { id: 'u-064' } };
    }
  });
  await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

  globalThis.fetch = async () => ({ ok: false, status: 401, async json() { return {}; } });
  await assert.rejects(
    () => api.fetchAdvisorWorkspaceData(CFG, auth.getValidAccessToken()),
    (err) => err instanceof auth.AuthError && err.status === 401
  );
  assert.equal(auth.getActiveSession(), null);
});

test('8. Error temporal de red no se interpreta como logout', async () => {
  auth.clearSession();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() {
      return { access_token: 'jwt_net_err', expires_in: 3600, user: { id: 'u-064' } };
    }
  });
  await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch');
  };
  await assert.rejects(
    () => api.fetchAdvisorWorkspaceData(CFG, auth.getValidAccessToken()),
    (err) => err instanceof api.ApiError && err.status === 503 && err.code === 'UPSTREAM_UNAVAILABLE'
  );
  assert.notEqual(auth.getActiveSession(), null);
  assert.equal(auth.getValidAccessToken(), 'jwt_net_err');
});

test('9. Logout limpia el estado local aunque falle el endpoint remoto', async () => {
  auth.clearSession();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() {
      return { access_token: 'jwt_logout_err', expires_in: 3600, user: { id: 'u-064' } };
    }
  });
  await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

  globalThis.fetch = async () => {
    throw new Error('Network down on logout');
  };
  await auth.signOut(CFG);
  assert.equal(auth.getActiveSession(), null);
  assert.deepEqual(sessionStorageMock.dump(), {});
});

test('10-12. Idle timeout cierra sesión, actividad lo reinicia y no quedan listeners duplicados', async () => {
  auth.clearSession();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() {
      return { access_token: 'jwt_idle_test', expires_in: 3600, user: { id: 'u-064' } };
    }
  });
  await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

  const target = makeEventTargetMock();
  let timedOut = 0;

  // Llamar startIdleMonitor dos veces no debe duplicar listeners
  auth.startIdleMonitor({ timeoutMs: 80, onTimeout: () => { timedOut += 1; }, target });
  auth.startIdleMonitor({ timeoutMs: 80, onTimeout: () => { timedOut += 1; }, target });
  assert.equal(target.listenerCount('pointerdown'), 1);
  assert.equal(target.listenerCount('keydown'), 1);
  assert.equal(target.totalListeners(), 4);

  // Actividad a los 45ms reinicia el periodo de 80ms
  await new Promise((r) => setTimeout(r, 45));
  target.dispatch('keydown');
  await new Promise((r) => setTimeout(r, 50));
  assert.equal(timedOut, 0);
  assert.notEqual(auth.getActiveSession(), null);

  // Esperar que venza el nuevo periodo de 80ms
  await new Promise((r) => setTimeout(r, 50));
  assert.equal(timedOut, 1);
  assert.equal(auth.getActiveSession(), null);
  assert.equal(target.totalListeners(), 0);
});

test('13-14. Consultas RLS y envío de aprobación conservan el JWT del asesor y store se limpia', async () => {
  auth.clearSession();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() {
      return { access_token: 'jwt_rls_and_approval', expires_in: 3600, user: { id: 'u-064' } };
    }
  });
  await auth.signInWithPassword(CFG, 'asesor@example.invalid', 'secret123');

  const capturedAuth = [];
  globalThis.fetch = async (url, opts) => {
    capturedAuth.push({ url, auth: opts.headers.Authorization });
    if (url.includes('advisor_profiles')) {
      return { ok: true, status: 200, async json() { return [{ user_id: 'u-064', dealer_id: 'd-064', role: 'advisor', is_active: true }]; } };
    }
    if (url.includes('/api/v1/approval')) {
      return { ok: true, status: 200, async json() { return { ok: true, outcome: 'confirmed' }; } };
    }
    return { ok: true, status: 200, async json() { return []; } };
  };

  const ws = await api.fetchAdvisorWorkspaceData(CFG, auth.getValidAccessToken());
  assert.equal(ws.advisorProfile.dealer_id, 'd-064');
  const store = createRequestsStore();
  store.setWorkspaceData(ws);
  assert.equal(store.getState().advisorProfile.dealer_id, 'd-064');

  const dec = await api.sendAdvisorDecision(CFG, auth.getValidAccessToken(), { request_id: 'r1', action: 'approve' });
  assert.equal(dec.ok, true);
  assert.ok(capturedAuth.every((c) => c.auth === 'Bearer jwt_rls_and_approval'));

  store.resetWorkspace();
  auth.clearSession();
  assert.equal(store.getState().advisorProfile, null);
  assert.equal(store.getState().requests.length, 0);
  assert.equal(auth.getActiveSession(), null);
});

test('15. sessionEpoch descarta respuestas y errores tardíos de sesión A tras iniciar sesión B', async () => {
  auth.clearSession();
  const store = createRequestsStore();

  let resolveSessionA;
  let rejectSessionAErr;
  const sessionAPromise = new Promise((res) => { resolveSessionA = res; });
  const sessionAErrPromise = new Promise((_, rej) => { rejectSessionAErr = rej; });

  // Simular patrón exacto de main.js: capturar epoch antes de await y verificar al resolver.
  async function guardedWorkspaceLoad(fetcher) {
    const epoch = auth.getSessionEpoch();
    try {
      const data = await fetcher();
      if (epoch !== auth.getSessionEpoch()) return { applied: false, reason: 'stale_epoch' };
      store.setWorkspaceData(data);
      return { applied: true };
    } catch (err) {
      if (epoch !== auth.getSessionEpoch()) return { applied: false, reason: 'stale_epoch_error' };
      throw err;
    }
  }

  // 1) Iniciar sesión A y lanzar dos consultas pendientes (éxito tardío y error tardío)
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() { return { access_token: 'jwt_A', expires_in: 3600, user: { id: 'u-A' } }; }
  });
  await auth.signInWithPassword(CFG, 'a@example.invalid', 'pwd');
  const pendingA = guardedWorkspaceLoad(() => sessionAPromise);
  const pendingAErr = guardedWorkspaceLoad(() => sessionAErrPromise);

  // 2) Cerrar sesión A e iniciar sesión B
  auth.clearSession();
  store.resetWorkspace();
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    async json() { return { access_token: 'jwt_B', expires_in: 3600, user: { id: 'u-B' } }; }
  });
  await auth.signInWithPassword(CFG, 'b@example.invalid', 'pwd');
  const resB = await guardedWorkspaceLoad(async () => ({
    advisorProfile: { user_id: 'u-B', dealer_id: 'd-065', role: 'advisor', is_active: true },
    dealers: [{ id: 'd-065', code: 'SYN-065' }],
    requests: [{ id: 'req-B', dealer_id: 'd-065', request_number: 'REQ-B' }],
    slots: [],
    appointments: []
  }));
  assert.equal(resB.applied, true);

  // 3) Resolver respuesta tardía y error tardío de A -> no deben alterar workspace de B
  resolveSessionA({
    advisorProfile: { user_id: 'u-A', dealer_id: 'd-064', role: 'advisor', is_active: true },
    dealers: [{ id: 'd-064', code: 'SYN-064' }],
    requests: [{ id: 'req-A', dealer_id: 'd-064', request_number: 'REQ-A' }],
    slots: [],
    appointments: []
  });
  rejectSessionAErr(new Error('Fallo tardío de sesión A'));

  const outA = await pendingA;
  const outAErr = await pendingAErr;
  assert.equal(outA.applied, false);
  assert.equal(outA.reason, 'stale_epoch');
  assert.equal(outAErr.applied, false);
  assert.equal(outAErr.reason, 'stale_epoch_error');
  assert.equal(store.getState().advisorProfile.dealer_id, 'd-065');
  assert.deepEqual(store.getState().requests.map((r) => r.id), ['req-B']);

  // 4) Una decisión iniciada en A tampoco puede enviarse si A ya fue invalidada
  assert.equal(auth.getValidAccessToken(), 'jwt_B');
  auth.clearSession();
  assert.throws(() => auth.getValidAccessToken(), (err) => err instanceof auth.AuthError && err.code === 'AUTH_REQUIRED');
});
