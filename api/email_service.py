"""Utilidad de envío de correo transaccional para confirmación de citas preventivas (sin secretos en código)."""

from __future__ import annotations

from email.message import EmailMessage
import hashlib
import html
import logging
import re
import secrets
import smtplib
from typing import Any
from urllib.parse import quote_plus

from api.config import Settings

logger = logging.getLogger("api.email_service")


def generate_confirmation_token() -> tuple[str, str]:
    """Devuelve (token_crudo_url_safe, sha256_hex) para enlace de un solo uso."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return raw_token, token_hash


def hash_confirmation_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def build_google_maps_url(
    *,
    address: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
) -> str:
    """Genera URL universal de Google Maps ('Cómo llegar') limpiando etiquetas sintéticas de demo."""
    clean_addr = re.sub(r"\b(fictici[oa]s?|demo|no\s+real)\b", "", str(address or ""), flags=re.IGNORECASE)
    clean_addr = re.sub(r"\s{2,}", " ", clean_addr).strip(" ,.-—")
    parts = [p.strip() for p in [clean_addr, f"C.P. {postal_code}" if postal_code else "", city or "", state or "", "México"] if p and p.strip()]
    destination = ", ".join(parts) if parts else "Mazda México"
    return f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(destination)}"


def format_vehicle_summary(veh: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """Devuelve ('Modelo - Año', 'VIN') listos para mostrar en correo y pantalla."""
    if not veh:
        return None, None
    model = str(veh.get("model") or "").strip()
    make = str(veh.get("make") or "Mazda").strip()
    year = veh.get("model_year")
    if model and not model.lower().startswith("mazda") and make:
        label = f"{make} {model}"
    else:
        label = model
    if label and year:
        summary = f"{label} - {year}"
    elif label:
        summary = label
    else:
        summary = None
    vin = str(veh.get("vin_demo") or veh.get("vin") or "").strip().upper() or None
    return summary, vin


def format_vehicle_plate(veh: dict[str, Any] | None) -> str | None:
    """Devuelve la placa normalizada si existe en el registro del vehículo."""
    if not veh:
        return None
    return str(veh.get("plate_demo") or veh.get("plate") or "").strip().upper() or None


def build_preventive_confirmation_email(
    *,
    to_email: str,
    from_email: str,
    customer_name: str,
    request_number: str,
    dealer_name: str,
    dealer_address: str,
    service_name: str,
    slot_date: str,
    slot_time: str,
    expires_at_label: str,
    confirm_url: str,
    is_reschedule: bool = False,
    previous_slot_label: str | None = None,
    vehicle_summary: str | None = None,
    vehicle_vin: str | None = None,
    vehicle_plate: str | None = None,
    google_maps_url: str | None = None,
) -> EmailMessage:
    """Construye el mensaje MIME (texto plano + HTML Mazda) con enlace, auto, mapa y advertencia de 1 hora."""
    msg = EmailMessage()
    msg["Subject"] = (
        f"Confirma cambio de horario ({slot_date} {slot_time} hrs) · Mazda ({request_number})"
        if is_reschedule
        else f"Confirma tu cita Mazda Posventa ({request_number}) — Vigencia 1 hora"
    )
    msg["From"] = from_email or "Mazda Posventa <no-reply@mazda-posventa.local>"
    msg["To"] = to_email

    intro_plain = (
        f"Recibimos tu solicitud de reagendamiento (Folio {request_number}).\n"
        + (f"Horario anterior: {previous_slot_label}\n" if previous_slot_label else "")
        if is_reschedule
        else f"Reservamos temporalmente tu horario de mantenimiento preventivo (Folio {request_number}).\n"
    )

    veh_plain = ""
    if vehicle_summary:
        veh_plain += f"- Vehículo: {vehicle_summary}\n"
    if vehicle_vin:
        veh_plain += f"- VIN: {vehicle_vin}\n"
    if vehicle_plate:
        veh_plain += f"- Placa: {vehicle_plate}\n"
    maps_plain = f"- Cómo llegar (Google Maps): {google_maps_url}\n" if google_maps_url else ""

    plain_body = (
        f"Hola {customer_name},\n\n"
        f"{intro_plain}\n"
        f"Detalle de la solicitud:\n"
        f"{veh_plain}"
        f"- Distribuidor: {dealer_name} ({dealer_address})\n"
        f"{maps_plain}"
        f"- Servicio: {service_name}\n"
        f"- {'Nuevo horario solicitado' if is_reschedule else 'Fecha y horario'}: {slot_date} a las {slot_time} hrs\n\n"
        f"IMPORTANTE: Solo dispones de 1 hora (hasta las {expires_at_label}) para confirmar tu cita. "
        f"Si no confirmas dentro de ese plazo, el horario se liberará automáticamente"
        + (" y se conservará tu cita anterior.\n\n" if is_reschedule else " y deberás generar una nueva cita.\n\n")
        + f"Confirma tu cita aquí:\n{confirm_url}\n\n"
        f"Mazda Posventa · Prototipo académico"
    )

    esc = html.escape
    header_title = "Confirma el cambio de horario de tu cita" if is_reschedule else "Confirma tu cita de mantenimiento"
    intro_html = (
        f"Apartamos temporalmente el nuevo horario solicitado para tu cita con folio <strong>{esc(request_number)}</strong>."
        + (f"<br><span style='color:#64748b;'>Horario anterior: {esc(previous_slot_label)}</span>" if previous_slot_label else "")
        if is_reschedule
        else f"Apartamos temporalmente el horario que solicitaste con folio <strong>{esc(request_number)}</strong>."
    )
    veh_html = ""
    if vehicle_summary:
        veh_html += f"<div><strong>Vehículo:</strong> {esc(vehicle_summary)}</div>"
    if vehicle_vin:
        veh_html += f"<div><strong>VIN:</strong> <code style='background:#e2e8f0;padding:1px 6px;border-radius:4px;font-size:12.5px;'>{esc(vehicle_vin)}</code></div>"
    if vehicle_plate:
        veh_html += f"<div><strong>Placa:</strong> <code style='background:#e2e8f0;padding:1px 6px;border-radius:4px;font-size:12.5px;'>{esc(vehicle_plate)}</code></div>"
    maps_html = (
        f"<div style='margin-top:4px;margin-bottom:4px;'>"
        f"<a href='{esc(google_maps_url)}' target='_blank' rel='noopener noreferrer' "
        f"style='color:#9e1b32;font-weight:600;text-decoration:underline;font-size:13px;'>"
        f"📍 Ver ubicación y cómo llegar en Google Maps →</a></div>"
        if google_maps_url
        else ""
    )

    html_body = f"""<!DOCTYPE html>
<html lang="es">
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#1c222b;">
  <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #d8dde6;border-radius:12px;overflow:hidden;">
    <div style="background:#14181f;color:#ffffff;padding:18px 22px;border-bottom:3px solid #9e1b32;">
      <div style="font-size:11px;letter-spacing:0.14em;color:#cbd5e1;font-weight:700;">MAZDA POSVENTA</div>
      <h1 style="margin:4px 0 0;font-size:18px;font-weight:600;">{header_title}</h1>
    </div>
    <div style="padding:22px;">
      <p style="margin:0 0 12px;">Hola <strong>{esc(customer_name)}</strong>,</p>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.5;">
        {intro_html}
      </p>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:14px;font-size:13.5px;line-height:1.6;margin-bottom:16px;">
        {veh_html}
        <div><strong>Distribuidor:</strong> {esc(dealer_name)}</div>
        <div><strong>Ubicación:</strong> {esc(dealer_address)}</div>
        {maps_html}
        <div><strong>Servicio:</strong> {esc(service_name)}</div>
        <div><strong>Fecha y horario:</strong> {esc(slot_date)} · {esc(slot_time)} hrs</div>
      </div>
      <div style="background:#fffbeb;border:1px solid #d97706;border-radius:8px;padding:12px 14px;color:#78350f;font-size:13px;line-height:1.5;margin-bottom:18px;">
        <strong>Importante — Vigencia de 1 hora:</strong> solo dispones de <strong>1 hora</strong> (hasta las <strong>{esc(expires_at_label)}</strong>) para confirmar tu cita.
        Si no la confirmas dentro de ese tiempo, el espacio se liberará automáticamente y será necesario generar una nueva cita.
      </div>
      <div style="text-align:center;margin:20px 0;">
        <a href="{esc(confirm_url)}" style="display:inline-block;background:#9e1b32;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:12px 24px;border-radius:8px;">
          Confirmar mi cita ahora
        </a>
      </div>
      <p style="margin:0;font-size:11.5px;color:#64748b;word-break:break-all;">
        Si el botón no abre, copia este enlace en tu navegador: {esc(confirm_url)}
      </p>
    </div>
  </div>
</body>
</html>"""

    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def send_smtp_email_sync(settings: Settings, message: EmailMessage) -> tuple[str, str | None]:
    """Envía un correo vía SMTP síncrono con timeout acotado. Devuelve (status, error)."""
    if not settings.smtp_host:
        return "skipped", "SMTP_HOST no configurado en este ambiente."

    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as client:
                if settings.smtp_user and settings.smtp_password:
                    client.login(settings.smtp_user, settings.smtp_password)
                client.send_message(message)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as client:
                if settings.smtp_use_tls:
                    client.starttls()
                if settings.smtp_user and settings.smtp_password:
                    client.login(settings.smtp_user, settings.smtp_password)
                client.send_message(message)
        return "sent", None
    except Exception as exc:
        logger.warning("Fallo controlado al enviar correo SMTP: %s", type(exc).__name__)
        return "failed", f"{type(exc).__name__}: {str(exc)[:180]}"
