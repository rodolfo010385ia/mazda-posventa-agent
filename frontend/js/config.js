// Configuración pública de desarrollo local y runtime remoto (nunca incluir service_role ni secretos privados).

import { RUNTIME_CONFIG } from './runtime-config.js';

const runtimeApiBase = typeof RUNTIME_CONFIG.apiBaseUrl === 'string'
  ? RUNTIME_CONFIG.apiBaseUrl.trim().replace(/\/+$/, '')
  : '';

export const DEFAULT_CONFIG = {
  supabaseUrl: (typeof RUNTIME_CONFIG.supabaseUrl === 'string' && RUNTIME_CONFIG.supabaseUrl.trim())
    ? RUNTIME_CONFIG.supabaseUrl.trim().replace(/\/+$/, '')
    : 'http://127.0.0.1:54321',
  supabaseAnonKey: typeof RUNTIME_CONFIG.supabaseAnonKey === 'string'
    ? RUNTIME_CONFIG.supabaseAnonKey.trim()
    : '',
  apiBaseUrl: runtimeApiBase,
  chatWebhookUrl: (typeof RUNTIME_CONFIG.chatWebhookUrl === 'string' && RUNTIME_CONFIG.chatWebhookUrl.trim())
    ? RUNTIME_CONFIG.chatWebhookUrl.trim()
    : '/api/v1/chat',
  n8nApprovalWebhookUrl: (typeof RUNTIME_CONFIG.n8nApprovalWebhookUrl === 'string' && RUNTIME_CONFIG.n8nApprovalWebhookUrl.trim())
    ? RUNTIME_CONFIG.n8nApprovalWebhookUrl.trim()
    : (runtimeApiBase ? `${runtimeApiBase}/api/v1/approvals/decision` : '/api/v1/approvals/decision')
};

const STORAGE_KEY = 'mazda_posventa_panel_config_v1';

function normalizeApprovalUrl(value) {
  const url = typeof value === 'string' ? value.trim() : '';
  // Migra la ruta relativa guardada por versiones anteriores del Panel.
  if (!url || url === '/api/v1/approval') return DEFAULT_CONFIG.n8nApprovalWebhookUrl;
  return url;
}

export function loadPublicConfig() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_CONFIG };
    const parsed = JSON.parse(raw);
    return {
      supabaseUrl: typeof parsed.supabaseUrl === 'string' && parsed.supabaseUrl.trim()
        ? parsed.supabaseUrl.trim().replace(/\/+$/, '')
        : DEFAULT_CONFIG.supabaseUrl,
      supabaseAnonKey: typeof parsed.supabaseAnonKey === 'string'
        ? parsed.supabaseAnonKey.trim()
        : DEFAULT_CONFIG.supabaseAnonKey,
      apiBaseUrl: DEFAULT_CONFIG.apiBaseUrl,
      n8nApprovalWebhookUrl: normalizeApprovalUrl(parsed.n8nApprovalWebhookUrl)
    };
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

export function savePublicConfig(cfg) {
  const safe = {
    supabaseUrl: String(cfg.supabaseUrl || DEFAULT_CONFIG.supabaseUrl).trim().replace(/\/+$/, ''),
    supabaseAnonKey: String(cfg.supabaseAnonKey || '').trim(),
    apiBaseUrl: DEFAULT_CONFIG.apiBaseUrl,
    n8nApprovalWebhookUrl: normalizeApprovalUrl(cfg.n8nApprovalWebhookUrl)
  };
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(safe));
  return safe;
}
