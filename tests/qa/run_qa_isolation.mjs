#!/usr/bin/env node
/**
 * Suite QA automatizada de solo lectura para aislamiento RLS y privilegios mínimos en Supabase.
 * Carga credenciales desde `.env.qa.local` en memoria sin imprimir valores sensibles.
 * Ejecuta tres contextos independientes (anon, asesor SYN-064, asesor SYN-065) y genera
 * reportes saneados en `evidence/qa/`.
 */

import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.cwd();
const ENV_PATH = path.join(ROOT, '.env.qa.local');
const EVIDENCE_DIR = path.join(ROOT, 'evidence', 'qa');
const REPORT_JSON_PATH = path.join(EVIDENCE_DIR, 'qa-isolation-report.json');
const REPORT_MD_PATH = path.join(EVIDENCE_DIR, 'qa-isolation-report.md');

function parseEnvFile(filePath) {
  if (!fs.existsSync(filePath)) {
    throw new Error('No se encontró .env.qa.local en la raíz del repositorio.');
  }
  const raw = fs.readFileSync(filePath, 'utf8');
  const env = {};
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eqIndex = trimmed.indexOf('=');
    if (eqIndex <= 0) continue;
    const key = trimmed.slice(0, eqIndex).trim();
    let value = trimmed.slice(eqIndex + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    env[key] = value;
  }
  return env;
}

function validateConfig(env) {
  const required = [
    'SUPABASE_URL',
    'SUPABASE_PUBLISHABLE_KEY',
    'QA_ADVISOR_064_EMAIL',
    'QA_ADVISOR_064_PASSWORD',
    'QA_ADVISOR_065_EMAIL',
    'QA_ADVISOR_065_PASSWORD',
    'QA_EXPECTED_DEALER_064',
    'QA_EXPECTED_DEALER_065',
    'QA_READ_ONLY'
  ];

  for (const k of required) {
    if (!env[k]) {
      throw new Error(`Falta variable requerida en .env.qa.local: ${k}`);
    }
  }

  if (env.QA_READ_ONLY !== 'true') {
    throw new Error('QA_READ_ONLY debe ser "true". Abortando por seguridad.');
  }

  const parsedUrl = new URL(env.SUPABASE_URL);
  if (parsedUrl.protocol !== 'https:' || !/^[a-z0-9-]+\.supabase\.co$/i.test(parsedUrl.hostname)) {
    throw new Error('SUPABASE_URL no corresponde a un proyecto Supabase HTTPS válido.');
  }

  const key = env.SUPABASE_PUBLISHABLE_KEY;
  if (key.startsWith('sb_secret_')) {
    throw new Error('Clave prohibida: no se permite sb_secret_ en QA.');
  }
  if (!key.startsWith('sb_publishable_')) {
    const parts = key.split('.');
    if (parts.length === 3) {
      try {
        const payload = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
        if (payload.role === 'service_role') {
          throw new Error('Clave prohibida: no se permite service_role en QA.');
        }
      } catch (err) {
        if (err.message.includes('Clave prohibida')) throw err;
      }
    }
  }

  return parsedUrl.origin;
}

async function restSelect(baseUrl, apiKey, accessToken, table, query = 'select=*') {
  const headers = {
    apikey: apiKey,
    Accept: 'application/json'
  };
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  } else if (!apiKey.startsWith('sb_publishable_')) {
    headers.Authorization = `Bearer ${apiKey}`;
  }

  const res = await fetch(`${baseUrl}/rest/v1/${table}?${query}`, {
    method: 'GET',
    headers
  });

  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  return {
    status: res.status,
    ok: res.ok,
    data: res.ok && Array.isArray(body) ? body : null,
    error: !res.ok && body && typeof body === 'object' ? body : null
  };
}

async function signInAdvisor(baseUrl, apiKey, email, password) {
  const res = await fetch(`${baseUrl}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: {
      apikey: apiKey,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({ email, password })
  });

  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  if (!res.ok || !body?.access_token || !body?.user?.id) {
    return {
      ok: false,
      status: res.status,
      errorCode: body?.error_code || body?.code || null
    };
  }

  const userRes = await fetch(`${baseUrl}/auth/v1/user`, {
    method: 'GET',
    headers: {
      apikey: apiKey,
      Authorization: `Bearer ${body.access_token}`
    }
  });

  let userBody = null;
  try {
    userBody = await userRes.json();
  } catch {
    userBody = null;
  }

  if (!userRes.ok || !userBody?.id || userBody.id !== body.user.id) {
    return {
      ok: false,
      status: userRes.status,
      errorCode: userBody?.error_code || userBody?.code || 'GET_USER_FAILED'
    };
  }

  return {
    ok: true,
    status: res.status,
    accessToken: body.access_token,
    userId: userBody.id
  };
}

async function signOutAdvisor(baseUrl, apiKey, accessToken) {
  if (!accessToken) return;
  try {
    await fetch(`${baseUrl}/auth/v1/logout`, {
      method: 'POST',
      headers: {
        apikey: apiKey,
        Authorization: `Bearer ${accessToken}`
      }
    });
  } catch {
    // Ignorar errores al cerrar sesión en limpieza.
  }
}

function addResult(results, entry) {
  results.push({
    id: entry.id,
    grupo: entry.grupo,
    objetivo: entry.objetivo,
    esperado: entry.esperado,
    obtenido: entry.obtenido,
    estado: entry.estado,
    codigo: entry.codigo ?? 'N/A',
    observaciones: entry.observaciones ?? ''
  });
}

async function runAdvisorChecks({
  results,
  baseUrl,
  apiKey,
  session,
  expectedCode,
  otherCode,
  grupo
}) {
  const prefix = expectedCode === 'SYN-064' ? 'QA-064' : 'QA-065';

  // 1. Login
  addResult(results, {
    id: `${prefix}-001`,
    grupo,
    objetivo: `Inicio de sesión real Supabase Auth para asesor ${expectedCode}`,
    esperado: 'HTTP 200 y usuario confirmado vía /auth/v1/user',
    obtenido: session.ok ? 'Sesión autenticada y confirmada' : 'Fallo de autenticación',
    estado: session.ok ? 'PASS' : 'FAIL',
    codigo: `HTTP ${session.status}`,
    observaciones: session.ok ? 'Contexto independiente en memoria; sin impresión de tokens.' : `Error: ${session.errorCode || 'desconocido'}`
  });

  if (!session.ok) {
    return { dealerId: null };
  }

  const token = session.accessToken;

  // 2. Perfil propio
  const profiles = await restSelect(baseUrl, apiKey, token, 'advisor_profiles', 'select=user_id,dealer_id,role,is_active');
  const profRows = profiles.data || [];

  // 3. Concesionaria propia y ausencia de la contraria
  const dealers = await restSelect(baseUrl, apiKey, token, 'dealers', 'select=id,code,is_active');
  const dealerRows = dealers.data || [];
  const ownDealer = dealerRows.length === 1 && dealerRows[0].code === expectedCode && dealerRows[0].is_active === true
    ? dealerRows[0]
    : null;
  const seesOtherDealer = dealerRows.some((d) => d.code === otherCode);

  const profileValid =
    profiles.ok &&
    profRows.length === 1 &&
    profRows[0].user_id === session.userId &&
    profRows[0].role === 'advisor' &&
    profRows[0].is_active === true &&
    Boolean(ownDealer) &&
    profRows[0].dealer_id === ownDealer.id;

  addResult(results, {
    id: `${prefix}-002`,
    grupo,
    objetivo: `Consultar perfil propio en advisor_profiles (${expectedCode})`,
    esperado: '1 perfil activo con role=advisor, user_id y dealer_id coincidentes',
    obtenido: profiles.ok ? `${profRows.length} perfil(es) visible(s)` : `Error HTTP ${profiles.status}`,
    estado: profileValid ? 'PASS' : 'FAIL',
    codigo: `HTTP ${profiles.status}`,
    observaciones: profileValid ? 'Perfil coincide exactamente con usuario autenticado y concesionaria esperada.' : 'Discrepancia en perfil o error de consulta.'
  });

  addResult(results, {
    id: `${prefix}-003`,
    grupo,
    objetivo: `Visualizar exclusivamente ${expectedCode} en dealers y ocultar ${otherCode}`,
    esperado: `1 fila (${expectedCode}, is_active=true) y 0 filas de ${otherCode}`,
    obtenido: dealers.ok
      ? `${dealerRows.length} fila(s): [${dealerRows.map((d) => d.code).join(', ')}]`
      : `Error HTTP ${dealers.status}`,
    estado: Boolean(ownDealer) && !seesOtherDealer ? 'PASS' : 'FAIL',
    codigo: `HTTP ${dealers.status}`,
    observaciones: seesOtherDealer ? `ALERTA: se expuso ${otherCode}` : `Solo visible ${expectedCode}.`
  });

  const dealerId = ownDealer ? ownDealer.id : null;

  // 4. Tablas operativas permitidas por RLS
  const [hours, slots, catalog, requests, customers, vehicles, appointments, approvals] = await Promise.all([
    restSelect(baseUrl, apiKey, token, 'dealer_business_hours', 'select=id,dealer_id'),
    restSelect(baseUrl, apiKey, token, 'availability_slots', 'select=id,dealer_id&limit=500'),
    restSelect(baseUrl, apiKey, token, 'maintenance_catalog', 'select=id,dealer_id,is_active'),
    restSelect(baseUrl, apiKey, token, 'service_requests', 'select=id,dealer_id'),
    restSelect(baseUrl, apiKey, token, 'customers', 'select=id'),
    restSelect(baseUrl, apiKey, token, 'vehicles', 'select=id'),
    restSelect(baseUrl, apiKey, token, 'appointments', 'select=id'),
    restSelect(baseUrl, apiKey, token, 'approval_events', 'select=id')
  ]);

  const hoursOk = hours.ok && Boolean(dealerId) && hours.data.length > 0 && hours.data.every((r) => r.dealer_id === dealerId);
  const slotsOk = slots.ok && Boolean(dealerId) && slots.data.length > 0 && slots.data.every((r) => r.dealer_id === dealerId);
  const catalogOk = catalog.ok && Boolean(dealerId) && catalog.data.every((r) => r.is_active === true && (r.dealer_id === null || r.dealer_id === dealerId));
  const requestsOk = requests.ok && Boolean(dealerId) && requests.data.every((r) => r.dealer_id === dealerId);
  const secondaryOk = customers.ok && vehicles.ok && appointments.ok && approvals.ok;

  const allRlsReadOk = hoursOk && slotsOk && catalogOk && requestsOk && secondaryOk;

  addResult(results, {
    id: `${prefix}-004`,
    grupo,
    objetivo: `Acceso RLS a tablas permitidas (${expectedCode})`,
    esperado: 'Horarios (>0) y espacios (>0) propios; catálogo, solicitudes y tablas vinculadas sin errores ni filas ajenas',
    obtenido: `hours=${hours.data?.length ?? 'ERR'}, slots=${slots.data?.length ?? 'ERR'}, catalog=${catalog.data?.length ?? 'ERR'}, requests=${requests.data?.length ?? 'ERR'}, customers=${customers.data?.length ?? 'ERR'}, vehicles=${vehicles.data?.length ?? 'ERR'}, appointments=${appointments.data?.length ?? 'ERR'}, approvals=${approvals.data?.length ?? 'ERR'}`,
    estado: allRlsReadOk ? 'PASS' : 'FAIL',
    codigo: `HTTP ${hours.status}/${slots.status}/${requests.status}`,
    observaciones: allRlsReadOk
      ? 'Todas las filas devueltas corresponden al dealer esperado o catálogo global activo.'
      : 'Alguna consulta falló o devolvió filas fuera de alcance.'
  });

  // 5. error_logs denegado por privilegio SQL 42501
  const errorLogs = await restSelect(baseUrl, apiKey, token, 'error_logs', 'select=id&limit=1');
  const errCode = errorLogs.error?.code || null;
  const errDeniedBySql = !errorLogs.ok && errCode === '42501';

  addResult(results, {
    id: `${prefix}-005`,
    grupo,
    objetivo: `Denegación de SELECT en error_logs (${expectedCode})`,
    esperado: 'Error SQLSTATE 42501 (privilegio SQL revocado, no respuesta vacía 200 [])',
    obtenido: errorLogs.ok
      ? `INESPERADO: HTTP ${errorLogs.status} con ${errorLogs.data?.length ?? 0} filas`
      : `Rechazado (code=${errCode || 'N/A'})`,
    estado: errDeniedBySql ? 'PASS' : 'FAIL',
    codigo: `HTTP ${errorLogs.status} / SQLSTATE ${errCode || 'N/A'}`,
    observaciones: errDeniedBySql
      ? 'Denegación por privilegio SQL (42501) antes de evaluar RLS.'
      : 'No se recibió SQLSTATE 42501.'
  });

  // 6. Escrituras remotas bloqueadas por política QA_READ_ONLY
  addResult(results, {
    id: `${prefix}-006`,
    grupo,
    objetivo: `Ausencia de privilegios de escritura vía API remota (${expectedCode})`,
    esperado: 'Sin ejecución de INSERT/UPDATE/DELETE remotos por política QA_READ_ONLY=true',
    obtenido: 'No ejecutado contra base remota por restricción de solo lectura',
    estado: 'BLOCKED',
    codigo: 'N/A (QA_READ_ONLY=true)',
    observaciones: 'Las pruebas de escritura están prohibidas en el proyecto remoto por tests/qa/README.md y reglas de QA; la ausencia de GRANT INSERT/UPDATE/DELETE fue verificada en pgTAP local (48/48 con ROLLBACK).'
  });

  return { dealerId };
}

async function main() {
  const env = parseEnvFile(ENV_PATH);
  const baseUrl = validateConfig(env);
  const apiKey = env.SUPABASE_PUBLISHABLE_KEY;

  const results = [];
  let session064 = null;
  let session065 = null;

  try {
    // =========================================================================
    // Prueba A: Acceso anónimo
    // =========================================================================
    const anonDealers = await restSelect(baseUrl, apiKey, null, 'dealers', 'select=id,code,name');
    addResult(results, {
      id: 'QA-ANON-001',
      grupo: 'Prueba A: Acceso anónimo',
      objetivo: 'Consultar public.dealers como anon sin exponer registros',
      esperado: 'HTTP 200 con 0 filas (GRANT SELECT controlado + filtrado RLS)',
      obtenido: anonDealers.ok ? `${anonDealers.data.length} filas visibles` : `Error HTTP ${anonDealers.status}`,
      estado: anonDealers.ok && anonDealers.data.length === 0 ? 'PASS' : 'FAIL',
      codigo: `HTTP ${anonDealers.status}`,
      observaciones: anonDealers.ok && anonDealers.data.length === 0
        ? 'RLS filtró correctamente todas las concesionarias para anon.'
        : `Detalle error: ${anonDealers.error?.code || 'N/A'}`
    });

    const protectedTables = [
      'advisor_profiles',
      'maintenance_catalog',
      'dealer_business_hours',
      'availability_slots',
      'service_requests',
      'customers',
      'vehicles',
      'appointments',
      'approval_events',
      'error_logs'
    ];

    const anonProtectedChecks = await Promise.all(
      protectedTables.map(async (t) => ({
        table: t,
        res: await restSelect(baseUrl, apiKey, null, t, 'select=*&limit=1')
      }))
    );

    const allAnonBlocked42501 = anonProtectedChecks.every(
      ({ res }) => !res.ok && res.error?.code === '42501'
    );
    const anonStatuses = [...new Set(anonProtectedChecks.map(({ res }) => `${res.status}/${res.error?.code || 'ok'}`))];

    addResult(results, {
      id: 'QA-ANON-002',
      grupo: 'Prueba A: Acceso anónimo',
      objetivo: 'Verificar bloqueo de las 10 tablas protegidas para anon',
      esperado: 'Todas rechazadas con SQLSTATE 42501 (sin GRANT SELECT)',
      obtenido: allAnonBlocked42501
        ? '10/10 tablas protegidas rechazadas con 42501'
        : `Fallo en alguna tabla: ${anonStatuses.join(', ')}`,
      estado: allAnonBlocked42501 ? 'PASS' : 'FAIL',
      codigo: anonStatuses.join(', '),
      observaciones: 'Denegación por falta de privilegio SQL SELECT para anon (migración 004).'
    });

    addResult(results, {
      id: 'QA-ANON-003',
      grupo: 'Prueba A: Acceso anónimo',
      objetivo: 'Verificar ausencia de escritura anónima vía API remota',
      esperado: 'Sin ejecución de INSERT/UPDATE/DELETE remotos por política QA_READ_ONLY=true',
      obtenido: 'No ejecutado contra base remota por restricción de solo lectura',
      estado: 'BLOCKED',
      codigo: 'N/A (QA_READ_ONLY=true)',
      observaciones: 'Las operaciones de escritura remotas están prohibidas en QA; cubierto en pgTAP local (48/48 con ROLLBACK).'
    });

    // =========================================================================
    // Prueba B y C: Sesiones independientes SYN-064 y SYN-065
    // =========================================================================
    session064 = await signInAdvisor(baseUrl, apiKey, env.QA_ADVISOR_064_EMAIL, env.QA_ADVISOR_064_PASSWORD);
    session065 = await signInAdvisor(baseUrl, apiKey, env.QA_ADVISOR_065_EMAIL, env.QA_ADVISOR_065_PASSWORD);

    const info064 = await runAdvisorChecks({
      results,
      baseUrl,
      apiKey,
      session: session064,
      expectedCode: env.QA_EXPECTED_DEALER_064,
      otherCode: env.QA_EXPECTED_DEALER_065,
      grupo: 'Prueba B: Asesor SYN-064'
    });

    const info065 = await runAdvisorChecks({
      results,
      baseUrl,
      apiKey,
      session: session065,
      expectedCode: env.QA_EXPECTED_DEALER_065,
      otherCode: env.QA_EXPECTED_DEALER_064,
      grupo: 'Prueba C: Asesor SYN-065'
    });

    // =========================================================================
    // Prueba D: Aislamiento cruzado explícito
    // =========================================================================
    if (session064.ok && session065.ok && info064.dealerId && info065.dealerId) {
      const [c64Dealers, c64Hours, c64Slots, c64Req] = await Promise.all([
        restSelect(baseUrl, apiKey, session064.accessToken, 'dealers', `select=id,code&code=eq.${env.QA_EXPECTED_DEALER_065}`),
        restSelect(baseUrl, apiKey, session064.accessToken, 'dealer_business_hours', `select=id&dealer_id=eq.${info065.dealerId}`),
        restSelect(baseUrl, apiKey, session064.accessToken, 'availability_slots', `select=id&dealer_id=eq.${info065.dealerId}&limit=10`),
        restSelect(baseUrl, apiKey, session064.accessToken, 'service_requests', `select=id&dealer_id=eq.${info065.dealerId}`)
      ]);

      const cross64Ok =
        c64Dealers.ok && c64Dealers.data.length === 0 &&
        c64Hours.ok && c64Hours.data.length === 0 &&
        c64Slots.ok && c64Slots.data.length === 0 &&
        c64Req.ok && c64Req.data.length === 0;

      addResult(results, {
        id: 'QA-CROSS-001',
        grupo: 'Prueba D: Aislamiento cruzado',
        objetivo: 'Asesor SYN-064 intenta consultar registros de SYN-065',
        esperado: 'HTTP 200 con 0 filas en dealers, horarios, slots y solicitudes de SYN-065',
        obtenido: `dealers=${c64Dealers.data?.length ?? 'ERR'}, hours=${c64Hours.data?.length ?? 'ERR'}, slots=${c64Slots.data?.length ?? 'ERR'}, requests=${c64Req.data?.length ?? 'ERR'}`,
        estado: cross64Ok ? 'PASS' : 'FAIL',
        codigo: `HTTP ${c64Dealers.status}`,
        observaciones: cross64Ok ? 'Aislamiento cruzado verificado.' : 'Se detectó fuga de filas o error de consulta.'
      });

      const [c65Dealers, c65Hours, c65Slots, c65Req] = await Promise.all([
        restSelect(baseUrl, apiKey, session065.accessToken, 'dealers', `select=id,code&code=eq.${env.QA_EXPECTED_DEALER_064}`),
        restSelect(baseUrl, apiKey, session065.accessToken, 'dealer_business_hours', `select=id&dealer_id=eq.${info064.dealerId}`),
        restSelect(baseUrl, apiKey, session065.accessToken, 'availability_slots', `select=id&dealer_id=eq.${info064.dealerId}&limit=10`),
        restSelect(baseUrl, apiKey, session065.accessToken, 'service_requests', `select=id&dealer_id=eq.${info064.dealerId}`)
      ]);

      const cross65Ok =
        c65Dealers.ok && c65Dealers.data.length === 0 &&
        c65Hours.ok && c65Hours.data.length === 0 &&
        c65Slots.ok && c65Slots.data.length === 0 &&
        c65Req.ok && c65Req.data.length === 0;

      addResult(results, {
        id: 'QA-CROSS-002',
        grupo: 'Prueba D: Aislamiento cruzado',
        objetivo: 'Asesor SYN-065 intenta consultar registros de SYN-064',
        esperado: 'HTTP 200 con 0 filas en dealers, horarios, slots y solicitudes de SYN-064',
        obtenido: `dealers=${c65Dealers.data?.length ?? 'ERR'}, hours=${c65Hours.data?.length ?? 'ERR'}, slots=${c65Slots.data?.length ?? 'ERR'}, requests=${c65Req.data?.length ?? 'ERR'}`,
        estado: cross65Ok ? 'PASS' : 'FAIL',
        codigo: `HTTP ${c65Dealers.status}`,
        observaciones: cross65Ok ? 'Aislamiento cruzado verificado.' : 'Se detectó fuga de filas o error de consulta.'
      });
    } else {
      addResult(results, {
        id: 'QA-CROSS-001',
        grupo: 'Prueba D: Aislamiento cruzado',
        objetivo: 'Asesor SYN-064 intenta consultar registros de SYN-065',
        esperado: '0 filas de SYN-065',
        obtenido: 'No ejecutado por fallo previo de sesión o dealer_id',
        estado: 'BLOCKED',
        codigo: 'N/A',
        observaciones: 'Requiere ambas sesiones activas y dealer_id resueltos.'
      });
    }

    // =========================================================================
    // Prueba E: Distinción explícita en error_logs (SQL 42501 vs RLS vacío)
    // =========================================================================
    const err064 = results.find((r) => r.id === 'QA-064-005');
    const err065 = results.find((r) => r.id === 'QA-065-005');
    const errBothPass = err064?.estado === 'PASS' && err065?.estado === 'PASS';

    addResult(results, {
      id: 'QA-ERRLOG-001',
      grupo: 'Prueba E: Tabla error_logs',
      objetivo: 'Confirmar rechazo de error_logs por falta de GRANT SELECT (42501) y no por respuesta vacía RLS (200 [])',
      esperado: 'SQLSTATE 42501 en SYN-064 y SYN-065',
      obtenido: `SYN-064: ${err064?.codigo || 'N/A'} | SYN-065: ${err065?.codigo || 'N/A'}`,
      estado: errBothPass ? 'PASS' : 'FAIL',
      codigo: 'SQLSTATE 42501',
      observaciones: errBothPass
        ? 'Se distinguió explícitamente el rechazo por privilegio SQL (42501) de una respuesta vacía filtrada por RLS.'
        : 'Una o ambas sesiones no devolvieron SQLSTATE 42501.'
    });
  } finally {
    await Promise.all([
      signOutAdvisor(baseUrl, apiKey, session064?.accessToken),
      signOutAdvisor(baseUrl, apiKey, session065?.accessToken)
    ]);
  }

  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });

  const summary = {
    fecha_utc: new Date().toISOString(),
    entorno: env.QA_ENVIRONMENT || 'remote-test',
    solo_lectura: true,
    total_pruebas: results.length,
    pass: results.filter((r) => r.estado === 'PASS').length,
    fail: results.filter((r) => r.estado === 'FAIL').length,
    blocked: results.filter((r) => r.estado === 'BLOCKED').length,
    resultados: results
  };

  fs.writeFileSync(REPORT_JSON_PATH, JSON.stringify(summary, null, 2) + '\n', 'utf8');

  const mdLines = [
    '# Reporte QA — Aislamiento RLS y Privilegios Mínimos (Sesiones Reales)',
    '',
    `- **Fecha (UTC):** ${summary.fecha_utc}`,
    `- **Entorno:** ${summary.entorno}`,
    `- **Modo:** solo lectura (\`QA_READ_ONLY=true\`), sin secretos ni tokens registrados.`,
    `- **Resumen:** ${summary.pass} PASS | ${summary.fail} FAIL | ${summary.blocked} BLOCKED (total: ${summary.total_pruebas})`,
    '',
    '| ID | Grupo | Objetivo | Esperado | Obtenido | Estado | Código | Observaciones |',
    '|---|---|---|---|---|---|---|---|',
    ...results.map(
      (r) =>
        `| ${r.id} | ${r.grupo} | ${r.objetivo} | ${r.esperado} | ${r.obtenido} | **${r.estado}** | ${r.codigo} | ${r.observaciones} |`
    ),
    ''
  ];

  fs.writeFileSync(REPORT_MD_PATH, mdLines.join('\n'), 'utf8');

  console.log(JSON.stringify({
    resumen: {
      total: summary.total_pruebas,
      pass: summary.pass,
      fail: summary.fail,
      blocked: summary.blocked
    },
    archivos_generados: [
      'evidence/qa/qa-isolation-report.json',
      'evidence/qa/qa-isolation-report.md'
    ]
  }, null, 2));

  if (summary.fail > 0) {
    process.exitCode = 1;
  }
}

// Dentro de `node --test tests/qa/*.mjs` (NODE_TEST_CONTEXT) y sin `.env.qa.local`, la suite remota
// se reporta como omitida en vez de fallar. Ejecutada directamente, la falta del archivo sigue siendo un error.
if (process.env.NODE_TEST_CONTEXT && !fs.existsSync(ENV_PATH)) {
  const { default: test } = await import('node:test');
  test('aislamiento RLS remoto (suite QA)', {
    skip: 'falta .env.qa.local; ejecútala con: node tests/qa/run_qa_isolation.mjs'
  }, () => {});
} else {
  main().catch((err) => {
    console.error('Error ejecutando suite QA:', err.message);
    process.exit(1);
  });
}
