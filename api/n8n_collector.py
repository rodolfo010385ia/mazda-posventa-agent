"""Colector de ejecuciones n8n para la Consola de auditoría (Fase 2, migración 028).

Lee ejecuciones terminadas con la API pública de n8n (llave de solo lectura) y las convierte en
eventos de `audit_events`: recorrido de nodos, mensaje recibido y respuesta enviada por el canal,
cada llamada a Gemini (prompt, respuesta, tokens, tiempo), la respuesta final del agente y cada
herramienta consultada. No modifica workflows. Las credenciales se ocultan en log_audit_event.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from api.observability import log_audit_event

logger = logging.getLogger("api.n8n_collector")

CHANNEL_REPLY_NODES = ("Formatear Respuesta Canal", "Formatear Error Orquestador", "Formatear Disponibilidad Canal", "Preparar Respuesta Rapida")
NORMALIZE_NODE = "Normalizar Contrato Multicanal"
REQ_NUMBER_RE = re.compile(r"REQ-[A-Z0-9]+-[A-Z0-9]{4,20}")


def n8n_settings() -> tuple[str, str]:
    base = os.getenv("N8N_API_BASE", "http://127.0.0.1:5678").strip().rstrip("/")
    return base, os.getenv("N8N_API_KEY", "").strip()


# ---------------------------------------------------------------------------
# Lectura de la estructura de una ejecución
# ---------------------------------------------------------------------------
def _ms_to_iso(ms: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(ms) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def _first_json(run: dict, key: str = "main", source: str = "data") -> Any:
    try:
        return (run.get(source) or {})[key][0][0]["json"]
    except (KeyError, IndexError, TypeError):
        return None


def _node_output(run_data: dict, name: str) -> Any:
    runs = run_data.get(name) or []
    return _first_json(runs[0]) if runs else None


def _find_request_number(value: Any, depth: int = 0) -> str | None:
    if depth > 6:
        return None
    if isinstance(value, str):
        m = REQ_NUMBER_RE.search(value)
        return m.group(0) if m else None
    if isinstance(value, dict):
        direct = value.get("request_number")
        if isinstance(direct, str) and REQ_NUMBER_RE.fullmatch(direct):
            return direct
        for v in value.values():
            found = _find_request_number(v, depth + 1)
            if found:
                return found
    if isinstance(value, list):
        for v in value[:20]:
            found = _find_request_number(v, depth + 1)
            if found:
                return found
    return None


def node_path(execution: dict) -> list[dict[str, Any]]:
    """Recorrido de nodos ordenado por inicio: nombre, tipo, inicio, ms, estado y error."""
    run_data = ((execution.get("data") or {}).get("resultData") or {}).get("runData") or {}
    types = {n.get("name"): n.get("type", "") for n in ((execution.get("workflowData") or {}).get("nodes") or [])}
    steps = []
    for name, runs in run_data.items():
        for i, run in enumerate(runs or []):
            err = run.get("error") or {}
            steps.append({
                "nodo": name,
                "tipo": str(types.get(name, "")).split(".")[-1],
                "ejecucion": i,
                "inicio": _ms_to_iso(run.get("startTime")),
                "inicio_ms": run.get("startTime") or 0,
                "ms": run.get("executionTime"),
                "estado": run.get("executionStatus") or ("error" if err else "success"),
                "error": (err.get("message") or "")[:300] if err else None,
            })
    # Con el mismo milisegundo, el disparador (webhook/trigger) va primero.
    steps.sort(key=lambda s: (s["inicio_ms"], 0 if s["tipo"].lower().endswith(("webhook", "trigger")) else 1, s["nodo"]))
    for s in steps:
        s.pop("inicio_ms", None)
    return steps


def _duration_ms(execution: dict) -> int | None:
    try:
        start = datetime.fromisoformat(str(execution["startedAt"]).replace("Z", "+00:00"))
        stop = datetime.fromisoformat(str(execution["stoppedAt"]).replace("Z", "+00:00"))
        return max(0, int((stop - start).total_seconds() * 1000))
    except (KeyError, ValueError, TypeError):
        return None


def parse_execution(execution: dict) -> list[dict[str, Any]]:
    """Convierte una ejecución de n8n en eventos para log_audit_event (sin escribir nada)."""
    exec_id = str(execution.get("id") or "")
    wf = execution.get("workflowData") or {}
    wf_name = str(wf.get("name") or execution.get("workflowId") or "workflow")
    result = (execution.get("data") or {}).get("resultData") or {}
    run_data = result.get("runData") or {}
    nodes = {n.get("name"): n for n in (wf.get("nodes") or [])}
    path = node_path(execution)
    failed = [s for s in path if s["estado"] not in ("success",)]
    status = str(execution.get("status") or "")

    normalized = (_node_output(run_data, NORMALIZE_NODE) or {}).get("normalized") or {}
    trigger = next((n for n in run_data if str((nodes.get(n) or {}).get("type", "")).lower().endswith(("webhook", "trigger"))), None)
    trigger = trigger or (path[0]["nodo"] if path else None)
    trigger_out = _node_output(run_data, trigger) if trigger else None
    trigger_body = trigger_out.get("body") if isinstance(trigger_out, dict) and "body" in trigger_out else trigger_out
    correlation_id = normalized.get("correlation_id")
    if not correlation_id and isinstance(trigger_body, dict):
        correlation_id = trigger_body.get("correlation_id")
    last_out = None
    for step in reversed(path):
        last_out = _node_output(run_data, step["nodo"])
        if last_out is not None:
            break
    request_number = None
    for name in CHANNEL_REPLY_NODES + ("Llamar FastAPI Draft V2.7", "Validar Decision y Reglas Negocio", "Responder Cliente"):
        request_number = _find_request_number(_node_output(run_data, name))
        if request_number:
            break

    base = {"n8n_execution_id": exec_id, "correlation_id": correlation_id, "request_number": request_number}
    events: list[dict[str, Any]] = []
    order = 0

    def add(**kw):
        nonlocal order
        meta = {"collector": "n8n", "orden": order, "workflow": wf_name, **(kw.pop("metadata", None) or {})}
        order += 1
        events.append({**base, **kw, "metadata": meta})

    add(
        component="n8n", direction="inbound", operation=f"flujo: {wf_name}",
        level="error" if status not in ("success", "") or failed else "info",
        duration_ms=_duration_ms(execution), occurred_at=execution.get("startedAt"),
        payload_in=trigger_body, payload_out=last_out,
        metadata={"estado": status, "modo": execution.get("mode"), "nodos": path,
                  "error_ejecucion": ((result.get("error") or {}).get("message") or None)},
        event_key=f"n8n:{exec_id}:flujo",
    )

    if normalized.get("message_text") is not None:
        channel = normalized.get("channel") if normalized.get("channel") in ("telegram", "web") else "web"
        sender = None
        if isinstance(trigger_body, dict) and isinstance(trigger_body.get("message"), dict):
            sender = trigger_body["message"].get("from")
        add(
            component=channel, direction="inbound", operation="mensaje recibido",
            occurred_at=normalized.get("received_at") or execution.get("startedAt"),
            payload_in={"text": normalized.get("message_text"), "session_id": normalized.get("session_id"),
                        "message_id": normalized.get("message_id"), "from": sender},
            event_key=f"n8n:{exec_id}:canal:in",
        )
        for name in CHANNEL_REPLY_NODES:
            reply = _node_output(run_data, name)
            if isinstance(reply, dict) and isinstance(reply.get("body"), dict):
                body = reply["body"]
                sent = _node_output(run_data, "Enviar Respuesta Telegram")
                add(
                    component=channel, direction="outbound", operation="respuesta enviada",
                    level="warning" if body.get("ok") is False else "info",
                    occurred_at=execution.get("stoppedAt"),
                    payload_in={"nodo": name},
                    payload_out={"text": body.get("message_es"), **body,
                                 "telegram_ok": sent.get("ok") if isinstance(sent, dict) else None},
                    metadata={"banderas": reply.get("telemetry_flags")},
                    event_key=f"n8n:{exec_id}:canal:out",
                )
                break

    for name, runs in run_data.items():
        ntype = str((nodes.get(name) or {}).get("type", ""))
        params = (nodes.get(name) or {}).get("parameters") or {}
        if "lmChat" in ntype:
            for i, run in enumerate(runs or []):
                req = _first_json(run, "ai_languageModel", "inputOverride") or {}
                res = _first_json(run, "ai_languageModel") or {}
                usage = res.get("tokenUsage") or {}
                gens = ((res.get("response") or {}).get("generations") or [[]])[0] or []
                text = "\n".join(str(g.get("text") or "") for g in gens if isinstance(g, dict)).strip()
                finish = ((gens[0] or {}).get("generationInfo") or {}) if gens and isinstance(gens[0], dict) else {}
                err = (run.get("error") or {}).get("message")
                add(
                    component="gemini", direction="outbound", operation=f"gemini.generate · {name}",
                    level="error" if err else "info",
                    duration_ms=run.get("executionTime"), occurred_at=_ms_to_iso(run.get("startTime")),
                    payload_in={"messages": req.get("messages"), "options": req.get("options")},
                    payload_out={"text": text or None, "finish": finish.get("finishMessage") or finish.get("finishReason"), "response": res.get("response"), "error": err},
                    metadata={"modelo": params.get("modelName"), "llamada": i + 1,
                              "prompt_tokens": int(usage.get("promptTokens") or 0),
                              "completion_tokens": int(usage.get("completionTokens") or 0),
                              "total_tokens": int(usage.get("totalTokens") or 0)},
                    event_key=f"n8n:{exec_id}:llm:{name}:{i}",
                )
        elif ntype.endswith("Tool") or "Tool" in ntype.split(".")[-1]:
            for i, run in enumerate(runs or []):
                err = (run.get("error") or {}).get("message")
                add(
                    component="gemini", direction="outbound", operation=f"herramienta: {name}",
                    level="error" if err else "info",
                    duration_ms=run.get("executionTime"), occurred_at=_ms_to_iso(run.get("startTime")),
                    payload_in=_first_json(run, "ai_tool", "inputOverride"),
                    payload_out=_first_json(run, "ai_tool") if not err else {"error": err},
                    event_key=f"n8n:{exec_id}:tool:{name}:{i}",
                )
        elif ntype.endswith(".agent"):
            run = (runs or [{}])[0]
            err = (run.get("error") or {}).get("message")
            add(
                component="gemini", direction="inbound", operation=f"agente: {name}",
                level="error" if err else "info",
                duration_ms=run.get("executionTime"), occurred_at=_ms_to_iso(run.get("startTime")),
                payload_in=(trigger_body or {}).get("message") if isinstance(trigger_body, dict) else None,
                payload_out=_first_json(run) if not err else {"error": err},
                event_key=f"n8n:{exec_id}:agente:{name}",
            )
    return events


# ---------------------------------------------------------------------------
# Recolección
# ---------------------------------------------------------------------------
async def _get(client: httpx.AsyncClient, base: str, key: str, path: str, params: dict | None = None) -> dict:
    resp = await client.get(f"{base}/api/v1/{path}", headers={"X-N8N-API-KEY": key, "Accept": "application/json"}, params=params)
    resp.raise_for_status()
    return resp.json()


async def _checkpoint(gateway: Any, last_id: int, error: str | None) -> None:
    """La función devuelve 204 sin cuerpo; cualquier error de lectura de la respuesta se ignora."""
    try:
        await gateway.rpc("audit_collector_checkpoint", payload={"p_source": "n8n", "p_last_execution_id": last_id, "p_error": error})
    except ValueError:
        pass


async def collect_once(gateway: Any, *, max_executions: int = 50, client: httpx.AsyncClient | None = None) -> dict[str, int]:
    """Una pasada: ejecuciones terminadas con id mayor al punto de control, de la más antigua a la más nueva."""
    base, key = n8n_settings()
    counts = {"leidas": 0, "eventos": 0, "omitidas": 0}
    if not key:
        return {**counts, "sin_llave": 1}
    rows = await gateway.rest_get("audit_collector_state", params={"select": "last_execution_id", "source": "eq.n8n", "limit": "1"})
    last_id = int((rows or [{}])[0].get("last_execution_id") or 0)

    own_client = client is None
    client = client or httpx.AsyncClient(timeout=20.0)
    try:
        pending: list[int] = []
        cursor = None
        while len(pending) < max_executions:
            params = {"limit": "100"}
            if cursor:
                params["cursor"] = cursor
            page = await _get(client, base, key, "executions", params)
            ids = [int(e["id"]) for e in page.get("data") or [] if str(e.get("id", "")).isdigit()]
            done = [i for i in ids if i > last_id]
            finished = {int(e["id"]) for e in page.get("data") or [] if e.get("status") not in ("running", "waiting", "new") and str(e.get("id", "")).isdigit()}
            pending.extend(i for i in done if i in finished)
            cursor = page.get("nextCursor")
            if not cursor or (ids and min(ids) <= last_id):
                break
        pending = sorted(set(pending))[:max_executions]
        newest = last_id
        for exec_id in pending:
            execution = await _get(client, base, key, f"executions/{exec_id}", {"includeData": "true"})
            counts["leidas"] += 1
            for ev in parse_execution(execution):
                if await log_audit_event(gateway, **ev):
                    counts["eventos"] += 1
                else:
                    counts["omitidas"] += 1
            newest = max(newest, exec_id)
        await _checkpoint(gateway, newest, None)
    except Exception as exc:  # noqa: BLE001 - el colector nunca debe tumbar al worker
        logger.warning("Colector n8n falló: %s", type(exc).__name__)
        try:
            await _checkpoint(gateway, 0, type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
        counts["error"] = 1
    finally:
        if own_client:
            await client.aclose()
    return counts
