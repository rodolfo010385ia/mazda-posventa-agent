#!/bin/sh
set -eu

escape_js_str() {
  printf '%s' "$1" | sed "s/\\\\/\\\\\\\\/g; s/'/\\\\'/g" | tr -d '\n\r'
}

API_BASE_ESC=$(escape_js_str "${WEB_API_BASE_URL:-}")
CHAT_URL_ESC=$(escape_js_str "${WEB_CHAT_WEBHOOK_URL:-}")
SUPA_URL_ESC=$(escape_js_str "${WEB_SUPABASE_URL:-}")
SUPA_ANON_ESC=$(escape_js_str "${WEB_SUPABASE_ANON_KEY:-}")

cat <<EOF > /usr/share/nginx/html/js/runtime-config.js
// Generado automáticamente al iniciar el contenedor Web (solo datos públicos; nunca secretos).
export const RUNTIME_CONFIG = {
  apiBaseUrl: '${API_BASE_ESC}',
  chatWebhookUrl: '${CHAT_URL_ESC}',
  supabaseUrl: '${SUPA_URL_ESC}',
  supabaseAnonKey: '${SUPA_ANON_ESC}'
};
EOF
