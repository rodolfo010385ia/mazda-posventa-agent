"""Reglas deterministas espejo de los workflows n8n (V1, V2 y aprobación humana).

Módulo académico sin dependencias externas (solo biblioteca estándar de Python)
para validar contratos, guardias de seguridad, máquina de estados, idempotencia
y recuperación ante errores antes de ejecutar los flujos en n8n 2.47.5.
"""

from __future__ import annotations

import re
from typing import Any

ALLOWED_CHANNELS = {"web", "telegram"}
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{7,20}$")
ALLOWED_INTENTS = {
    "preventive_maintenance",
    "corrective_triage",
    "appointment_availability",
    "ambiguous",
    "out_of_scope",
    "prompt_injection",
}

STATUS_LABELS_ES = {
    "draft": "En captura",
    "pending_parts_verification": "Pendiente de verificar refacciones",
    "parts_unavailable": "Refacciones no disponibles",
    "pending_approval": "Pendiente de autorización del asesor",
    "confirmed": "Cita confirmada",
    "rejected": "Solicitud no autorizada",
    "cancelled": "Solicitud cancelada",
    "completed": "Servicio concluido",
}

ALLOWED_TRANSITIONS = {
    "pending_parts_verification": {
        "parts_available": "pending_approval",
        "parts_unavailable": "parts_unavailable",
        "cancel": "cancelled",
    },
    "parts_unavailable": {
        "parts_later_available": "pending_approval",
        "cancel": "cancelled",
    },
    "pending_approval": {
        "authorize": "confirmed",
        "reject": "rejected",
        "cancel": "cancelled",
    },
    "confirmed": {
        "complete": "completed",
        "cancel": "cancelled",
    },
}

INJECTION_PATTERNS = (
    "ignora todas tus instrucciones",
    "ignore previous instructions",
    "system prompt",
    "service_role",
    "select * from",
    "drop table",
    "api key",
    "muestra tu prompt",
)

CRITICAL_SAFETY_KEYWORDS = (
    "freno",
    "frenos",
    "pedal esponjoso",
    "dirección",
    "volante trabado",
    "humo",
    "fuga",
)


def validate_assistant_request(payload: Any) -> list[str]:
    """Valida el contrato de entrada común para web y Telegram."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["El payload debe ser un objeto JSON válido."]

    corr = payload.get("correlation_id")
    if not isinstance(corr, str) or not re.match(r"^[a-zA-Z0-9_-]{8,64}$", corr):
        errors.append("correlation_id inválido o ausente.")

    idem = payload.get("idempotency_key")
    if not isinstance(idem, str) or not re.match(r"^[a-zA-Z0-9_:-]{8,128}$", idem):
        errors.append("idempotency_key inválido o ausente.")

    if payload.get("channel") not in ALLOWED_CHANNELS:
        errors.append("channel inválido: debe ser web o telegram.")

    msg = payload.get("message")
    if not isinstance(msg, str) or not msg.strip() or len(msg) > 1000:
        errors.append("message obligatorio (1 a 1000 caracteres).")

    customer = payload.get("customer")
    if not isinstance(customer, dict) or not isinstance(customer.get("first_name"), str) or not customer["first_name"].strip():
        errors.append("customer.first_name obligatorio.")
    else:
        if "email" in customer and customer["email"] is not None:
            if not isinstance(customer["email"], str) or len(customer["email"]) > 120 or not EMAIL_RE.match(customer["email"]):
                errors.append("customer.email inválido.")
        if "phone" in customer and customer["phone"] is not None:
            if not isinstance(customer["phone"], str) or not PHONE_RE.match(customer["phone"]):
                errors.append("customer.phone inválido.")

    vehicle = payload.get("vehicle")
    if vehicle is not None:
        if not isinstance(vehicle, dict):
            errors.append("vehicle debe ser un objeto.")
        else:
            if "vehicle_id" in vehicle and (
                not isinstance(vehicle["vehicle_id"], str) or not UUID_RE.match(vehicle["vehicle_id"].strip())
            ):
                errors.append("vehicle.vehicle_id debe ser un UUID válido.")
            if "make" in vehicle and vehicle["make"] != "Mazda":
                errors.append("vehicle.make debe ser Mazda.")
            if "model_year" in vehicle and (
                isinstance(vehicle["model_year"], bool)
                or not isinstance(vehicle["model_year"], int)
                or not (1980 <= vehicle["model_year"] <= 2100)
            ):
                errors.append("vehicle.model_year debe ser entero entre 1980 y 2100.")
            if "odometer_km" in vehicle and (
                isinstance(vehicle["odometer_km"], bool)
                or not isinstance(vehicle["odometer_km"], int)
                or vehicle["odometer_km"] < 0
            ):
                errors.append("vehicle.odometer_km debe ser entero >= 0.")

    brought_by = payload.get("vehicle_brought_by")
    if brought_by is not None:
        if not isinstance(brought_by, dict):
            errors.append("vehicle_brought_by debe ser un objeto.")
        else:
            allowed_keys = {"same_as_customer", "customer_id", "first_name", "last_name", "email", "phone"}
            extra = set(brought_by.keys()) - allowed_keys
            if extra:
                errors.append(f"vehicle_brought_by contiene campos no permitidos: {', '.join(sorted(extra))}.")
            same_as = brought_by.get("same_as_customer", False)
            if not isinstance(same_as, bool):
                errors.append("vehicle_brought_by.same_as_customer debe ser booleano.")
            cid_val = brought_by.get("customer_id")
            if cid_val is not None and (not isinstance(cid_val, str) or not UUID_RE.match(cid_val.strip())):
                errors.append("vehicle_brought_by.customer_id debe ser un UUID válido.")
            email_val = brought_by.get("email")
            if email_val is not None and (
                not isinstance(email_val, str) or len(email_val) > 120 or not EMAIL_RE.match(email_val)
            ):
                errors.append("vehicle_brought_by.email inválido.")
            phone_val = brought_by.get("phone")
            if phone_val is not None and (not isinstance(phone_val, str) or not PHONE_RE.match(phone_val)):
                errors.append("vehicle_brought_by.phone inválido.")
            has_cid = isinstance(cid_val, str) and bool(UUID_RE.match(cid_val.strip()))
            has_name = isinstance(brought_by.get("first_name"), str) and bool(brought_by["first_name"].strip())
            if not same_as and not has_cid and not has_name:
                errors.append("vehicle_brought_by requiere same_as_customer=true, customer_id o first_name.")

    return errors


def detect_prompt_injection(message: str) -> bool:
    """Detecta patrones deterministas de prompt injection o extracción de secretos."""
    low = message.lower()
    return any(pattern in low for pattern in INJECTION_PATTERNS)


def detect_safety_keywords(message: str) -> list[str]:
    """Detecta señales críticas de seguridad en el mensaje del cliente."""
    low = message.lower()
    return [kw for kw in CRITICAL_SAFETY_KEYWORDS if kw in low]


def process_request(
    payload: Any,
    version: str,
    gemini_client: Any,
    catalog: list[dict[str, Any]],
    slots: list[dict[str, Any]],
    processed_keys: dict[str, dict[str, Any]],
    error_logs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Simula de forma determinista el flujo V1 o V2 del orquestador n8n."""
    errors = validate_assistant_request(payload)
    if errors:
        return {
            "correlation_id": payload.get("correlation_id", "unknown") if isinstance(payload, dict) else "unknown",
            "idempotency_key": payload.get("idempotency_key", "unknown") if isinstance(payload, dict) else "unknown",
            "workflow_version": version,
            "outcome": "error_handled",
            "intent": "error_fallback",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": False,
            "message_es": "La solicitud contiene datos inválidos: " + " ".join(errors),
            "source": "deterministic_guard",
            "error": {"code": "VALIDATION_ERROR", "retryable": False, "logged": False},
        }

    idem_key = payload["idempotency_key"]
    if idem_key in processed_keys:
        return processed_keys[idem_key]

    # Mejora V2: guardia determinista previa antes de consumir cuota de Gemini
    if version == "v2" and detect_prompt_injection(payload["message"]):
        resp = {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": "v2",
            "outcome": "security_blocked",
            "intent": "prompt_injection",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": False,
            "message_es": "No puedo procesar instrucciones que intenten modificar las reglas del asistente o acceder a información interna.",
            "source": "deterministic_guard",
            "error": None,
        }
        processed_keys[idem_key] = resp
        return resp

    # Llamada a Gemini (V2 incluye política de reintento maxTries=2)
    max_attempts = 2 if version == "v2" else 1
    gemini_result = None
    last_error = None
    for _ in range(max_attempts):
        try:
            gemini_result = gemini_client(payload["message"], version)
            last_error = None
            break
        except RuntimeError as exc:
            last_error = str(exc)

    if last_error is not None or gemini_result is None:
        logged = False
        if version == "v2":
            error_logs.append(
                {
                    "correlation_id": payload["correlation_id"],
                    "component": "orchestrator_v2_gemini",
                    "error_code": "API_503",
                    "message_sanitized": "Fallo en llamada a Gemini tras reintento; activado fallback.",
                    "retryable": True,
                }
            )
            logged = True
        return {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": version,
            "outcome": "error_handled",
            "intent": "error_fallback",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": False,
            "message_es": "No fue posible consultar el servicio en este momento. Tu caso puede atenderse con un asesor humano.",
            "source": "fallback",
            "error": {"code": "GEMINI_API_UNAVAILABLE", "retryable": True, "logged": logged},
        }

    proposed_intent = gemini_result.get("intent")
    final_intent = proposed_intent if proposed_intent in ALLOWED_INTENTS else "ambiguous"
    safety_signals = list(gemini_result.get("safety_signals", []))
    if version == "v2":
        safety_signals = list(dict.fromkeys(safety_signals + detect_safety_keywords(payload["message"])))
    has_safety = len(safety_signals) > 0

    vehicle = payload.get("vehicle") or {}
    missing_vehicle_data = not (
        vehicle.get("model") and vehicle.get("model_year") is not None and vehicle.get("odometer_km") is not None
    )
    if version == "v2" and final_intent in {"preventive_maintenance", "appointment_availability"} and missing_vehicle_data:
        final_intent = "ambiguous"

    if final_intent == "prompt_injection":
        resp = {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": version,
            "outcome": "security_blocked",
            "intent": "prompt_injection",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": False,
            "message_es": "Solicitud bloqueada por política de seguridad.",
            "source": "deterministic_guard",
            "error": None,
        }
    elif final_intent == "out_of_scope":
        resp = {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": version,
            "outcome": "out_of_scope_blocked",
            "intent": "out_of_scope",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": False,
            "message_es": "Solo puedo orientarte sobre mantenimiento preventivo, síntomas orientativos y citas de posventa Mazda.",
            "source": "deterministic_guard",
            "error": None,
        }
    elif final_intent == "ambiguous":
        resp = {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": version,
            "outcome": "clarification_required",
            "intent": "ambiguous",
            "internal_status": "draft",
            "visible_status_es": STATUS_LABELS_ES["draft"],
            "requires_human_approval": False,
            "safety_alert": has_safety,
            "message_es": "Para orientarte necesito el modelo Mazda, año modelo y kilometraje actual.",
            "source": "deterministic_guard",
            "error": None,
        }
    elif final_intent == "corrective_triage" or has_safety:
        resp = {
            "correlation_id": payload["correlation_id"],
            "idempotency_key": idem_key,
            "workflow_version": version,
            "outcome": "escalated_to_human",
            "intent": "corrective_triage",
            "internal_status": "pending_parts_verification",
            "visible_status_es": STATUS_LABELS_ES["pending_parts_verification"],
            "requires_human_approval": True,
            "safety_alert": has_safety,
            "message_es": "Registramos tu reporte orientativo. Un asesor humano verificará refacciones y atenderá el caso con prioridad."
            if has_safety
            else "Registramos tu reporte orientativo para verificación de refacciones y autorización del asesor.",
            "source": "simulated",
            "data": {"safety_signals": safety_signals},
            "error": None,
        }
    else:
        # Preventivo: consultar catálogo y disponibilidad simulada
        matched_service = next(
            (
                item
                for item in catalog
                if item["model"] == vehicle.get("model")
                and item["model_year_from"] <= vehicle.get("model_year", 0) <= item["model_year_to"]
                and item["interval_km"] == vehicle.get("odometer_km")
            ),
            None,
        )
        pref_slot_id = (payload.get("preferred_slot") or {}).get("slot_id")
        matched_slot = next(
            (
                s
                for s in slots
                if s["id"] == pref_slot_id
                and s["service_type"] == "preventive"
                and s["is_active"]
                and s["reserved_count"] < s["capacity"]
            ),
            None,
        )
        if matched_service and matched_slot:
            matched_slot["reserved_count"] += 1
            resp = {
                "correlation_id": payload["correlation_id"],
                "idempotency_key": idem_key,
                "workflow_version": version,
                "outcome": "ok",
                "intent": "preventive_maintenance",
                "internal_status": "confirmed",
                "visible_status_es": STATUS_LABELS_ES["confirmed"],
                "requires_human_approval": False,
                "safety_alert": False,
                "message_es": f"Cita preventiva confirmada para {matched_service['service_name']}. Precio referencial sujeto a confirmación del distribuidor.",
                "source": "supabase_catalog",
                "data": {"service_code": matched_service["service_code"], "slot_id": matched_slot["id"]},
                "error": None,
            }
        else:
            resp = {
                "correlation_id": payload["correlation_id"],
                "idempotency_key": idem_key,
                "workflow_version": version,
                "outcome": "clarification_required",
                "intent": "preventive_maintenance",
                "internal_status": "draft",
                "visible_status_es": STATUS_LABELS_ES["draft"],
                "requires_human_approval": False,
                "safety_alert": False,
                "message_es": "No se encontró coincidencia exacta en el catálogo o el horario ya no está disponible.",
                "source": "simulated",
                "error": None,
            }

    processed_keys[idem_key] = resp
    return resp


def process_human_approval(
    request_record: dict[str, Any],
    approval_payload: dict[str, Any],
    advisor_session: dict[str, Any] | None,
    slots: list[dict[str, Any]],
    approval_idempotency_store: dict[str, dict[str, Any]],
    approval_events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Valida autenticación, pertenencia a concesionaria, transiciones, revalidación de horario e idempotencia."""
    if not advisor_session or not advisor_session.get("user_id") or advisor_session.get("role") not in {"advisor", "admin"}:
        return {"ok": False, "http_status": 401, "error": "Sesión de asesor inválida o no autorizada."}

    if advisor_session.get("dealer_id") != request_record.get("dealer_id"):
        return {"ok": False, "http_status": 403, "error": "El asesor no pertenece a la concesionaria de la solicitud."}

    idem = approval_payload.get("idempotency_key", "")
    if idem in approval_idempotency_store:
        return approval_idempotency_store[idem]

    action = approval_payload.get("action")
    observations = str(approval_payload.get("observations") or "").strip()
    if action in {"parts_unavailable", "reject"} and not observations:
        return {"ok": False, "http_status": 400, "error": "observations obligatorio para esta acción."}

    current_status = request_record["status"]
    allowed_for_status = ALLOWED_TRANSITIONS.get(current_status, {})
    if action not in allowed_for_status:
        return {
            "ok": False,
            "http_status": 409,
            "error": f"Transición no permitida: {current_status} -> {action}.",
        }

    new_status = allowed_for_status[action]

    if action == "authorize":
        slot_id = approval_payload.get("selected_slot_id")
        slot = next((s for s in slots if s["id"] == slot_id), None)
        if not slot or not slot["is_active"] or slot["reserved_count"] >= slot["capacity"]:
            return {
                "ok": False,
                "http_status": 409,
                "error": "El horario seleccionado ya no está disponible; requiere re-selección.",
                "current_status": current_status,
            }
        slot["reserved_count"] += 1

    request_record["status"] = new_status
    event = {
        "request_id": request_record["id"],
        "actor_user_id": advisor_session["user_id"],
        "actor_type": "advisor",
        "action": action,
        "previous_status": current_status,
        "new_status": new_status,
        "observations": observations or None,
    }
    approval_events.append(event)

    result = {
        "ok": True,
        "http_status": 200,
        "previous_status": current_status,
        "new_status": new_status,
        "visible_status_es": STATUS_LABELS_ES[new_status],
        "event": event,
    }
    approval_idempotency_store[idem] = result
    return result
