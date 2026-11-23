// Chatbot Web para clientes (prototipo académico con datos 100 % sintéticos).
// No almacena tokens privilegiados ni utiliza innerHTML/eval.

const CHAT_ENDPOINT = '/api/v1/chat';

function makeId(prefix) {
  const rnd = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `${prefix}_${ts}_${rnd}`;
}

const state = {
  sessionId: makeId('web_sess'),
  pendingRetryPayload: null,
  isBusy: false,
};

const els = {
  sessionIdLabel: document.getElementById('session-id-label'),
  btnNewSession: document.getElementById('btn-new-session'),
  messages: document.getElementById('chat-messages'),
  status: document.getElementById('chat-status'),
  errorBox: document.getElementById('chat-error'),
  errorText: document.getElementById('chat-error-text'),
  btnRetry: document.getElementById('btn-retry-last'),
  form: document.getElementById('chat-form'),
  input: document.getElementById('chat-input'),
  btnSend: document.getElementById('btn-send'),
  firstName: document.getElementById('cust-first-name'),
  lastName: document.getElementById('cust-last-name'),
  phone: document.getElementById('cust-phone'),
  dealerCode: document.getElementById('dealer-code'),
  vehModel: document.getElementById('veh-model'),
  vehYear: document.getElementById('veh-year'),
  vehKm: document.getElementById('veh-km'),
  privacyAccepted: document.getElementById('privacy-accepted'),
};

function appendMessage(role, text, metaText = '', isAlert = false) {
  const wrapper = document.createElement('div');
  wrapper.className = `msg ${role === 'user' ? 'msg-user' : 'msg-assistant'}${isAlert ? ' msg-alert' : ''}`;

  const bodyNode = document.createElement('div');
  bodyNode.textContent = text;
  wrapper.appendChild(bodyNode);

  if (metaText) {
    const metaNode = document.createElement('span');
    metaNode.className = 'msg-meta';
    metaNode.textContent = metaText;
    wrapper.appendChild(metaNode);
  }

  els.messages.appendChild(wrapper);
  els.messages.scrollTop = els.messages.scrollHeight;
}

function setBusy(busy) {
  state.isBusy = busy;
  els.btnSend.disabled = busy;
  els.status.classList.toggle('hidden', !busy);
}

function showError(message, canRetry) {
  els.errorText.textContent = message;
  els.btnRetry.classList.toggle('hidden', !canRetry);
  els.errorBox.classList.remove('hidden');
}

function clearError() {
  els.errorBox.classList.add('hidden');
  els.errorText.textContent = '';
}

function buildPayload(messageText, existingMessageId = null) {
  const msgId = existingMessageId || makeId('msg');
  const firstName = (els.firstName.value || '').trim() || 'Cliente';
  const lastName = (els.lastName.value || '').trim();
  const phone = (els.phone.value || '').trim();
  const model = (els.vehModel.value || '').trim();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);

  const customer = {
    first_name: firstName,
    preferred_contact_channel: 'web',
    privacy_notice_accepted: Boolean(els.privacyAccepted.checked),
  };
  if (lastName) customer.last_name = lastName;
  if (phone) customer.phone = phone;

  const payload = {
    channel: 'web',
    channel_user_id: state.sessionId,
    session_id: state.sessionId,
    message_id: msgId,
    message_text: messageText,
    received_at: new Date().toISOString(),
    correlation_id: `corr_${msgId}`.slice(0, 64),
    dealer_code: els.dealerCode.value,
    customer,
  };

  if (model || !Number.isNaN(yearNum) || !Number.isNaN(kmNum)) {
    payload.vehicle = { make: 'Mazda' };
    if (model) payload.vehicle.model = model;
    if (!Number.isNaN(yearNum)) payload.vehicle.model_year = yearNum;
    if (!Number.isNaN(kmNum)) payload.vehicle.odometer_km = kmNum;
  }

  return payload;
}

async function sendChatPayload(payload, isRetry = false) {
  if (state.isBusy) return;
  clearError();
  setBusy(true);

  if (!isRetry) {
    appendMessage('user', payload.message_text, `Mensaje ${payload.message_id}`);
  }

  try {
    const res = await fetch(CHAT_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    const body = await res.json().catch(() => null);
    if (!res.ok && (res.status >= 500 || res.status === 404)) {
      state.pendingRetryPayload = payload;
      const errMsg = res.status === 404
        ? 'El servicio de chat no está activo en n8n local (HTTP 404). Puedes reintentar sin duplicar tu mensaje.'
        : ((body && body.error && body.error.message_es) || `Error temporal HTTP ${res.status}.`);
      showError(errMsg, true);
      return;
    }

    state.pendingRetryPayload = null;
    if (!body) {
      showError(`Respuesta inválida del servidor local (HTTP ${res.status}).`, false);
      return;
    }

    if (!res.ok && res.status !== 403) {
      const errMsg = body.message_es || (body.error && body.error.message_es) || `Error en la solicitud (HTTP ${res.status}).`;
      showError(errMsg, false);
      return;
    }

    const replyText = body.message_es || (body.error && body.error.message_es) || 'Solicitud procesada.';
    const metaParts = [
      `Canal: ${body.channel || 'web'}`,
      `Estado: ${body.visible_status_es || body.outcome || '—'}`,
    ];
    if (body.request_number) metaParts.push(`Folio: ${body.request_number}`);
    if (body.idempotent_replay) metaParts.push('Replay idempotente');

    appendMessage('assistant', replyText, metaParts.join(' · '), Boolean(body.safety_alert || res.status === 403));
  } catch {
    state.pendingRetryPayload = payload;
    showError('No se pudo conectar con el servidor local. Puedes reintentar sin duplicar tu mensaje.', true);
  } finally {
    setBusy(false);
  }
}

function resetSession() {
  state.sessionId = makeId('web_sess');
  state.pendingRetryPayload = null;
  els.sessionIdLabel.textContent = state.sessionId;
  els.messages.textContent = '';
  clearError();
  appendMessage(
    'assistant',
    'Hola, soy el asistente de posventa Mazda (prototipo académico). Puedo orientarte sobre mantenimiento preventivo, síntomas preliminares y registrar tu solicitud de cita. No emito diagnósticos definitivos.',
    'Sesión iniciada'
  );
}

els.form.addEventListener('submit', (ev) => {
  ev.preventDefault();
  const text = (els.input.value || '').trim();
  if (!text) {
    showError('Escribe un mensaje antes de enviar.', false);
    return;
  }
  const payload = buildPayload(text);
  els.input.value = '';
  void sendChatPayload(payload, false);
});

els.btnRetry.addEventListener('click', () => {
  if (!state.pendingRetryPayload) return;
  void sendChatPayload(state.pendingRetryPayload, true);
});

els.btnNewSession.addEventListener('click', () => {
  resetSession();
});

resetSession();
