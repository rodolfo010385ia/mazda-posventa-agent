#!/usr/bin/env python3
"""Mock SMTP local aislado exclusivamente para pruebas QA (NTF-07 y NTF-08).

Características de seguridad y aislamiento:
- Escucha únicamente en 127.0.0.1 (o dirección local explícita).
- Sin capacidad de reenvío ni conexiones salientes a Internet.
- Sin credenciales reales ni almacenamiento de PII (solo hashes/tamaños).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

VALID_MODES = (
    "accept_250",
    "reject_450",
    "reject_451",
    "reject_550",
    "reject_554",
    "ambiguous_disconnect",
    "ambiguous_timeout",
)


class SmtpQaMockServer:
    """Servidor SMTP mínimo en memoria para simular rechazos 4xx/5xx y fallos ambiguos."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 11025,
        mode: str = "reject_550",
        hang_seconds: float = 12.0,
        log_path: Optional[Path] = None,
    ) -> None:
        if mode not in VALID_MODES:
            raise ValueError(f"Modo inválido: {mode}. Válidos: {VALID_MODES}")
        if host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            raise ValueError("El mock SMTP solo permite direcciones locales.")
        self.host = host
        self.port = port
        self.mode = mode
        self.hang_seconds = hang_seconds
        self.log_path = log_path
        self._sock: Optional[socket.socket] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.events: list[dict] = []

    def start(self) -> int:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _record_event(self, event: dict) -> None:
        with self._lock:
            self.events.append(event)
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while not self._stop_event.is_set():
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_client, args=(conn, addr), daemon=True)
            t.start()

    def _handle_client(self, conn: socket.socket, addr: tuple) -> None:
        conn.settimeout(5.0)
        in_data = False
        data_buf = bytearray()
        try:
            conn.sendall(b"220 mazda-posventa-smtp-qa-mock ESMTP ready\r\n")
            buf = b""
            while not self._stop_event.is_set():
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk

                while True:
                    if not in_data:
                        idx = buf.find(b"\r\n")
                        if idx == -1:
                            break
                        line = buf[:idx].decode("utf-8", errors="replace")
                        buf = buf[idx + 2 :]
                        upper = line.upper()
                        if upper.startswith("EHLO") or upper.startswith("HELO"):
                            conn.sendall(b"250-mazda-posventa-smtp-qa-mock\r\n250 SIZE 1048576\r\n")
                        elif upper.startswith("MAIL FROM:"):
                            conn.sendall(b"250 2.1.0 Originator ok\r\n")
                        elif upper.startswith("RCPT TO:"):
                            conn.sendall(b"250 2.1.5 Recipient ok\r\n")
                        elif upper == "DATA":
                            in_data = True
                            data_buf.clear()
                            conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                        elif upper == "RSET":
                            conn.sendall(b"250 2.0.0 Reset ok\r\n")
                        elif upper == "NOOP":
                            conn.sendall(b"250 2.0.0 Ok\r\n")
                        elif upper == "QUIT":
                            conn.sendall(b"221 2.0.0 Bye\r\n")
                            return
                        else:
                            conn.sendall(b"502 5.5.1 Command not implemented in QA mock\r\n")
                    else:
                        end_idx = buf.find(b"\r\n.\r\n")
                        if end_idx == -1:
                            if len(buf) > 5:
                                data_buf.extend(buf[:-5])
                                buf = buf[-5:]
                            break
                        data_buf.extend(buf[:end_idx])
                        buf = buf[end_idx + 5 :]
                        in_data = False
                        self._respond_after_data(conn, addr[0], bytes(data_buf))
                        if self.mode in ("ambiguous_disconnect", "ambiguous_timeout"):
                            return
        except (OSError, socket.timeout):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _respond_after_data(self, conn: socket.socket, peer_ip: str, raw_data: bytes) -> None:
        digest = hashlib.sha256(raw_data).hexdigest()[:16]
        base_event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mode": self.mode,
            "peer_ip": peer_ip,
            "bytes_received": len(raw_data),
            "payload_sha256_16": digest,
        }

        if self.mode == "reject_450":
            base_event["smtp_reply"] = "450 4.2.1 Temporary QA rejection after DATA"
            base_event["accepted_by_provider"] = False
            self._record_event(base_event)
            conn.sendall(b"450 4.2.1 Temporary QA rejection after DATA\r\n")
        elif self.mode == "reject_451":
            base_event["smtp_reply"] = "451 4.3.0 Requested action aborted: local QA error"
            base_event["accepted_by_provider"] = False
            self._record_event(base_event)
            conn.sendall(b"451 4.3.0 Requested action aborted: local QA error\r\n")
        elif self.mode == "reject_550":
            base_event["smtp_reply"] = "550 5.1.1 Permanent QA mailbox rejection"
            base_event["accepted_by_provider"] = False
            self._record_event(base_event)
            conn.sendall(b"550 5.1.1 Permanent QA mailbox rejection\r\n")
        elif self.mode == "reject_554":
            base_event["smtp_reply"] = "554 5.7.1 Permanent QA policy rejection"
            base_event["accepted_by_provider"] = False
            self._record_event(base_event)
            conn.sendall(b"554 5.7.1 Permanent QA policy rejection\r\n")
        elif self.mode == "ambiguous_disconnect":
            base_event["smtp_reply"] = None
            base_event["accepted_by_provider"] = True
            base_event["outcome"] = "accepted_then_disconnected_without_250"
            self._record_event(base_event)
            # Cierre abrupto sin enviar 250 OK tras recibir y almacenar el mensaje completo.
            return
        elif self.mode == "ambiguous_timeout":
            base_event["smtp_reply"] = None
            base_event["accepted_by_provider"] = True
            base_event["outcome"] = "accepted_then_silent_timeout_without_250"
            self._record_event(base_event)
            deadline = time.monotonic() + self.hang_seconds
            while not self._stop_event.is_set() and time.monotonic() < deadline:
                time.sleep(0.1)
        else:
            base_event["smtp_reply"] = "250 2.0.0 OK QA mock accepted"
            base_event["accepted_by_provider"] = True
            self._record_event(base_event)
            conn.sendall(b"250 2.0.0 OK QA mock accepted\r\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock SMTP local aislado para QA (NTF-07 / NTF-08).")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11025)
    parser.add_argument("--mode", choices=VALID_MODES, default="reject_550")
    parser.add_argument("--hang-seconds", type=float, default=12.0)
    parser.add_argument("--log-path", type=Path, default=None)
    args = parser.parse_args()

    srv = SmtpQaMockServer(
        host=args.host,
        port=args.port,
        mode=args.mode,
        hang_seconds=args.hang_seconds,
        log_path=args.log_path,
    )
    bound_port = srv.start()
    print(json.dumps({"status": "listening", "host": args.host, "port": bound_port, "mode": args.mode}))
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
