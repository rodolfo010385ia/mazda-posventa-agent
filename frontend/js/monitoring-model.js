// Modelo de la pestaña «Monitoreo y KPI» de la Consola de auditoría (sin red ni DOM; probado en Node).
// Los KPI vienen de monitoring_kpis() (migración 032). Cada tarjeta muestra su muestra (n): en DEV los
// datos son sintéticos y los valores describen el prototipo, no una línea base de un taller real.

const NUM = (v) => (v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? null : Number(v));

export function fmtInt(v) {
  const n = NUM(v);
  return n === null ? '—' : Math.round(n).toLocaleString('es-MX');
}

export function pct(num, den) {
  const a = NUM(num); const b = NUM(den);
  if (a === null || !b) return '—';
  return `${Math.round((a * 100) / b)} %`;
}

export function fmtMs(v) {
  const n = NUM(v);
  if (n === null) return '—';
  return n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`;
}

export function fmtMin(v) {
  const n = NUM(v);
  if (n === null) return '—';
  if (n < 60) return `${n.toFixed(n < 10 ? 1 : 0)} min`;
  return `${(n / 60).toFixed(1)} h`;
}

// Intervalo de la serie según el periodo elegido en la consola.
export function bucketFor(periodId) {
  return periodId === '7d' || periodId === '30d' ? 'day' : 'hour';
}

const card = (label, value, sub, alert = false) => ({ label, value, sub, alert });

function channelLine(c) {
  return `${c.conversaciones} conv. → ${c.solicitudes} solic. → ${c.citas_confirmadas} citas`;
}

// Umbrales orientativos para resaltar una tarjeta; no son metas del negocio.
export const ALERT_THRESHOLDS = { errorRate: 0.1, flowP95Ms: 10000 };

export function kpiSections(kpis) {
  const k = kpis || {};
  const e = k.embudo || {};
  const r = k.respuesta || {};
  const a = k.asesor || {};
  const ia = k.ia || {};
  const flow = r.flujo_canal_ms || {};
  const agent = r.agente_ia_ms || {};
  const decision = a.minutos_a_decision || {};
  const touch = a.minutos_a_primera_accion || {};
  const deliveries = Array.isArray(ia.entregas) ? ia.entregas : [];
  const failed = deliveries.reduce((s, d) => s + (NUM(d.fallidas) || 0), 0);
  const sent = deliveries.reduce((s, d) => s + (NUM(d.enviadas) || 0), 0);
  const errorRate = NUM(ia.turnos) ? (NUM(ia.errores) || 0) / NUM(ia.turnos) : 0;

  return [
    {
      id: 'embudo',
      title: 'Conversión del embudo',
      help: 'Conversaciones (sesiones distintas) → solicitudes registradas → citas confirmadas de esas solicitudes.',
      cards: [
        card('Conversaciones', fmtInt(e.conversaciones), `${fmtInt(e.turnos)} turnos`),
        card('Solicitudes registradas', fmtInt(e.solicitudes), `${pct(e.solicitudes, e.conversaciones)} de las conversaciones`),
        card('Citas confirmadas', fmtInt(e.citas_confirmadas), `${pct(e.citas_confirmadas, e.solicitudes)} de las solicitudes`),
        ...(Array.isArray(e.por_canal) ? e.por_canal : []).map((c) => card(c.canal === 'web' ? 'Canal web' : 'Canal Telegram', pct(c.citas_confirmadas, c.solicitudes), channelLine(c))),
        ...(Array.isArray(e.por_tipo) ? e.por_tipo : []).map((t) => card(t.tipo === 'preventive' ? 'Preventivo' : 'Correctivo', pct(t.citas_confirmadas, t.solicitudes), `${fmtInt(t.solicitudes)} solicitudes → ${fmtInt(t.citas_confirmadas)} citas`))
      ]
    },
    {
      id: 'respuesta',
      title: 'Tiempo de respuesta',
      help: 'Duración del flujo del canal en n8n (de recibir el mensaje a responder) y del agente con Gemini; p50 = mediana, p95 = 95 % de los casos.',
      cards: [
        card('Respuesta del bot · p50', fmtMs(flow.p50), `n = ${fmtInt(flow.n)} mensajes`),
        card('Respuesta del bot · p95', fmtMs(flow.p95), 'el 95 % responde en este tiempo o menos', NUM(flow.p95) !== null && NUM(flow.p95) > ALERT_THRESHOLDS.flowP95Ms),
        card('Agente IA · p50 / p95', `${fmtMs(agent.p50)} / ${fmtMs(agent.p95)}`, `n = ${fmtInt(agent.n)} llamadas del agente`),
        ...(Array.isArray(r.llm_por_canal) ? r.llm_por_canal : []).map((c) => card(`IA en ${c.canal === 'web' ? 'web' : 'Telegram'} · p95`, fmtMs(c.p95), `p50 ${fmtMs(c.p50)} · n = ${fmtInt(c.n)} turnos`))
      ]
    },
    {
      id: 'asesor',
      title: 'Ciclo del asesor',
      help: 'Solicitudes correctivas creadas en el periodo: tiempo hasta la primera acción y hasta la decisión (autorizar o rechazar).',
      cards: [
        card('Solicitudes correctivas', fmtInt(a.solicitudes_correctivas), `${fmtInt(a.criticas)} con alerta crítica`),
        card('Tiempo a la decisión · p50', fmtMin(decision.p50), `p95 ${fmtMin(decision.p95)} · n = ${fmtInt(decision.n)}`),
        card('Primera acción · p50', fmtMin(touch.p50), `n = ${fmtInt(touch.n)}`),
        card('Autorizadas', pct(a.autorizadas, a.decididas), `${fmtInt(a.autorizadas)} de ${fmtInt(a.decididas)} decididas`),
        card('Rechazadas', fmtInt(a.rechazadas), `${pct(a.rechazadas, a.decididas)} de las decididas`),
        card('Pendientes', fmtInt(a.pendientes), 'sin decisión todavía', (NUM(a.pendientes) || 0) > 0)
      ]
    },
    {
      id: 'ia',
      title: 'Calidad y costo de IA',
      help: 'Turnos registrados por el Adapter, llamadas a Gemini recolectadas de n8n y entregas de correo, Slack y Telegram.',
      cards: [
        card('Tasa de error', pct(ia.errores, ia.turnos), `${fmtInt(ia.errores)} de ${fmtInt(ia.turnos)} turnos`, errorRate > ALERT_THRESHOLDS.errorRate),
        card('Respuestas deterministas', pct(ia.respuestas_deterministas, ia.turnos), 'guardias sin llamar a Gemini'),
        card('Alertas críticas', fmtInt(ia.alertas_criticas), 'síntomas de riesgo detectados'),
        card('Bloqueos', NUM(ia.bloqueos_seguridad) === null && NUM(ia.fuera_de_alcance) === null ? '—' : fmtInt((NUM(ia.bloqueos_seguridad) || 0) + (NUM(ia.fuera_de_alcance) || 0)), `${fmtInt(ia.bloqueos_seguridad)} seguridad · ${fmtInt(ia.fuera_de_alcance)} fuera de alcance`),
        card('Servicio no habilitado', fmtInt(ia.servicio_no_habilitado), 'respuestas con agencias alternativas'),
        card('Tokens por conversación', fmtInt(NUM(ia.conversaciones_con_gemini) ? NUM(ia.tokens) / NUM(ia.conversaciones_con_gemini) : null), `${fmtInt(ia.tokens)} tokens · ${fmtInt(ia.llamadas_gemini)} llamadas`),
        card('Errores de Gemini', fmtInt(ia.errores_gemini), `de ${fmtInt(ia.llamadas_gemini)} llamadas`, (NUM(ia.errores_gemini) || 0) > 0),
        card('Entregas fallidas', deliveries.length ? fmtInt(failed) : '—', `${fmtInt(sent)} enviadas · ${deliveries.map((d) => `${d.canal} ${d.fallidas}/${(NUM(d.enviadas) || 0) + (NUM(d.fallidas) || 0)}`).join(' · ') || 'sin entregas'}`, failed > 0)
      ]
    }
  ];
}

// Gráficas de barras (SVG sin estilos en línea): geometría calculada aquí para poder probarla.
export const CHARTS = [
  { id: 'mensajes', title: 'Mensajes recibidos', keys: ['mensajes_web', 'mensajes_telegram'], labels: ['Web', 'Telegram'], format: fmtInt },
  { id: 'errores', title: 'Eventos con error', keys: ['errores'], labels: ['Errores'], format: fmtInt },
  { id: 'latencia', title: 'Respuesta del bot · p95', keys: ['flujo_p95_ms'], labels: ['p95'], format: fmtMs },
  { id: 'tokens', title: 'Tokens de Gemini', keys: ['tokens'], labels: ['Tokens'], format: fmtInt },
  { id: 'solicitudes', title: 'Solicitudes registradas', keys: ['solicitudes'], labels: ['Solicitudes'], format: fmtInt }
];

export function chartModel(series, keys, { width = 600, height = 120, gap = 2 } = {}) {
  const rows = Array.isArray(series) ? series : [];
  const totals = rows.map((row) => keys.reduce((s, k) => s + (NUM(row[k]) || 0), 0));
  const max = Math.max(0, ...totals);
  const step = rows.length ? width / rows.length : width;
  const barWidth = Math.max(1, step - gap);
  const bars = [];
  rows.forEach((row, i) => {
    let base = height;
    keys.forEach((k, ki) => {
      const v = NUM(row[k]) || 0;
      const h = max ? Math.round((v / max) * (height - 4)) : 0;
      if (h > 0) {
        base -= h;
        bars.push({ x: Math.round(i * step), y: base, w: Math.round(barWidth), h, series: ki, value: v, at: row.desde });
      }
    });
  });
  const total = totals.reduce((s, v) => s + v, 0);
  return { width, height, bars, max, total, buckets: rows.length };
}

export const AGENT_STATUS_LABELS = { ok: 'Con hallazgos', sin_hallazgos: 'Sin hallazgos nuevos', error: 'Error' };

export function agentRunRows(runs) {
  return (Array.isArray(runs) ? runs : []).map((r) => ({
    id: r.id,
    at: r.started_at,
    status: r.status,
    statusLabel: AGENT_STATUS_LABELS[r.status] || r.status,
    model: r.model || '—',
    findings: `${fmtInt(r.findings_saved)} de ${fmtInt(r.findings_proposed)}`,
    tokens: fmtInt((NUM(r.prompt_tokens) || 0) + (NUM(r.completion_tokens) || 0)),
    error: r.error_code ? `${r.error_code}${r.error_message_sanitized ? ` · ${r.error_message_sanitized}` : ''}` : ''
  }));
}

export const ORIGIN_LABELS = { regla: 'Regla', agente: 'Agente IA' };
