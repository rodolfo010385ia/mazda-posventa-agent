// Configuración pública de desarrollo local (nunca incluir service_role ni secretos privados).

export const DEFAULT_CONFIG = {
  supabaseUrl: 'http://127.0.0.1:54321',
  supabaseAnonKey: '',
  n8nApprovalWebhookUrl: 'http://localhost:5678/webhook/v1/mazda-posventa/approval'
};

const STORAGE_KEY = 'mazda_posventa_panel_config_v1';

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
      n8nApprovalWebhookUrl: typeof parsed.n8nApprovalWebhookUrl === 'string' && parsed.n8nApprovalWebhookUrl.trim()
        ? parsed.n8nApprovalWebhookUrl.trim()
        : DEFAULT_CONFIG.n8nApprovalWebhookUrl
    };
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

export function savePublicConfig(cfg) {
  const safe = {
    supabaseUrl: String(cfg.supabaseUrl || DEFAULT_CONFIG.supabaseUrl).trim().replace(/\/+$/, ''),
    supabaseAnonKey: String(cfg.supabaseAnonKey || '').trim(),
    n8nApprovalWebhookUrl: String(cfg.n8nApprovalWebhookUrl || DEFAULT_CONFIG.n8nApprovalWebhookUrl).trim()
  };
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(safe));
  return safe;
}
