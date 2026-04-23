from __future__ import annotations

import json
import re
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple


@dataclass
class RFIDEvent:
    kind: str  # "status" | "tag" | "error"
    timestamp: float
    raw: str
    tag: Optional[Dict[str, Any]] = None
    source: Optional[Tuple[str, int]] = None


class RFIDReader:
    def __init__(
        self,
        server_ip: str,
        server_port: int = 11001,
        listen_port: int = 11000,
        recv_timeout_s: float = 0.05,
        stale_after_s: float = 1.5,
        diagnostic_mode: bool = False,
        diagnostic_interval_s: float = 2.0,
    ) -> None:
        self.server_addr = (server_ip, server_port)
        self.listen_port = listen_port
        self.recv_timeout_s = recv_timeout_s
        self.stale_after_s = stale_after_s
        self.diagnostic_mode = diagnostic_mode
        self.diagnostic_interval_s = diagnostic_interval_s

        self._sock: Optional[socket.socket] = None
        self._running = False
        self._recv_thread: Optional[threading.Thread] = None

        self._events: Deque[RFIDEvent] = deque()
        self._events_lock = threading.Lock()

        self._latest_tags: Dict[str, Dict[str, Any]] = {}
        self._tags_lock = threading.Lock()
        self._received_packets = 0
        self._last_recv_ts = 0.0
        self._last_diag_ts = 0.0

    def start(self) -> None:
        """初始化 socket、启动接收循环（线程或协程）。"""
        if self._running:
            return

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(self.recv_timeout_s)
            sock.bind(("0.0.0.0", self.listen_port))
            self._sock = sock
        except OSError as exc:
            raise RuntimeError(
                f"[RFID] Failed to init UDP socket on :{self.listen_port}: {exc}"
            ) from exc

        self._running = True
        self._recv_thread = threading.Thread(
            target=self._recv_loop,
            name="RFIDReader-RecvLoop",
            daemon=True,
        )
        self._recv_thread.start()

        if self.diagnostic_mode:
            bound = self._sock.getsockname() if self._sock is not None else ("?", "?")
            print(f"[RFID][Diag] UDP listen bound on {bound}, target={self.server_addr}")

        # 启动时尝试多种命令格式，兼容不同服务端协议实现
        self._bootstrap_start_reading()

    def stop(self, send_stop: bool = True) -> None:
        """停止接收循环并释放资源；可选发送 StopReading。"""
        if not self._running:
            return

        if send_stop:
            try:
                self.stop_reading()
            except Exception:
                pass

        self._running = False

        if self._recv_thread is not None:
            self._recv_thread.join(timeout=0.5)
            self._recv_thread = None

        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def send_command(self, command: str) -> None:
        """发送原始命令到 RFID Server（ASCII）。"""
        if self._sock is None:
            raise RuntimeError("[RFID] socket is not started, call start() first")

        payload = command.encode("ascii", errors="ignore")
        self._sock.sendto(payload, self.server_addr)
        if self.diagnostic_mode:
            print(
                f"[RFID] CMD -> {repr(command)} bytes={len(payload)} via {self._sock.getsockname()}"
            )
        else:
            print(f"[RFID] CMD -> {command}")

    def start_reading(self) -> None:
        """发送 StartReading。"""
        self.send_command("StartReading")

    def stop_reading(self) -> None:
        """发送 StopReading。"""
        self.send_command("StopReading")

    def poll_events(self, max_items: int = 50) -> List[RFIDEvent]:
        """非阻塞取出累计事件，供 main.py 每帧消费。"""
        if max_items <= 0:
            return []

        out: List[RFIDEvent] = []
        with self._events_lock:
            for _ in range(min(max_items, len(self._events))):
                out.append(self._events.popleft())
        return out

    def get_latest_tag_state(self) -> Dict[str, Dict[str, Any]]:
        """返回按 EpcName 聚合的最近有效标签状态（含 last_seen 时间戳）。"""
        with self._tags_lock:
            return {epc: data.copy() for epc, data in self._latest_tags.items()}

    def is_tag_stale(self, epc: str, now: Optional[float] = None) -> bool:
        """判断标签是否超时失效。"""
        check_time = time.time() if now is None else now
        with self._tags_lock:
            tag = self._latest_tags.get(epc)
            if tag is None:
                return True
            last_seen = float(tag.get("last_seen", 0.0))
        return (check_time - last_seen) > self.stale_after_s

    def _send_with_retry(
        self, command: str, retries: int = 3, retry_interval_s: float = 0.2
    ) -> None:
        for attempt in range(1, retries + 1):
            try:
                self.send_command(command)
                return
            except Exception as exc:
                msg = f"[RFID] send '{command}' failed ({attempt}/{retries}): {exc}"
                print(msg)
                self._push_event(RFIDEvent(kind="error", timestamp=time.time(), raw=msg))
                if attempt < retries:
                    time.sleep(retry_interval_s)

    def _recv_loop(self) -> None:
        while self._running and self._sock is not None:
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                self._emit_no_data_diagnostic()
                continue
            except OSError as exc:
                if not self._running:
                    break
                msg = f"[RFID] UDP receive error: {exc}"
                print(msg)
                self._push_event(RFIDEvent(kind="error", timestamp=time.time(), raw=msg))
                continue

            raw = data.decode("utf-8", errors="replace").strip()
            if not raw:
                continue

            self._received_packets += 1
            self._last_recv_ts = time.time()
            self._handle_packet(raw, addr)

    def _handle_packet(self, raw: str, source: Tuple[str, int]) -> None:
        now = time.time()
        parsed_json = self._try_parse_json(raw)

        if isinstance(parsed_json, dict) and parsed_json.get("EpcName"):
            epc = str(parsed_json["EpcName"])
            tag_state = dict(parsed_json)
            tag_state["last_seen"] = now

            with self._tags_lock:
                self._latest_tags[epc] = tag_state

            print(f"[RFID] TAG <- {raw}")
            self._push_event(
                RFIDEvent(
                    kind="tag",
                    timestamp=now,
                    raw=raw,
                    tag=tag_state,
                    source=source,
                )
            )
            return

        # 兼容部分 RFID Server 的纯文本标签格式（非 JSON）
        text_tag = self._try_parse_text_tag(raw)
        if text_tag is not None:
            epc = text_tag["EpcName"]
            text_tag["last_seen"] = now
            with self._tags_lock:
                self._latest_tags[epc] = text_tag
            print(f"[RFID] TAG <- {raw}")
            self._push_event(
                RFIDEvent(
                    kind="tag",
                    timestamp=now,
                    raw=raw,
                    tag=text_tag,
                    source=source,
                )
            )
            return

        # 非标签消息统一作为状态文本，保留原始内容便于调试
        print(f"[RFID] STATUS <- {raw}")
        self._push_event(
            RFIDEvent(kind="status", timestamp=now, raw=raw, tag=None, source=source)
        )

    def _try_parse_json(self, raw: str) -> Optional[Any]:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def _try_parse_text_tag(self, raw: str) -> Optional[Dict[str, Any]]:
        text = raw.strip()
        if not text:
            return None

        # 常见状态消息关键字，直接排除，避免误识别
        lower_text = text.lower()
        status_keywords = [
            "startreading",
            "stopreading",
            "reading started",
            "reading stopped",
            "connecting",
            "connected",
            "disconnected",
            "true",
            "false",
        ]
        if any(keyword in lower_text for keyword in status_keywords):
            return None

        # 示例兼容：
        # 1) "Tag Read: 1020"
        # 2) "1020 tag sended to 127.0.0.1:11000"
        # 3) "EPC:0008"
        m = re.search(r"(?:tag\s*read|epc)\s*[:=]\s*([0-9A-Fa-f]{4,32})", text, re.I)
        if m:
            epc = m.group(1).upper()
            return {"EpcName": epc, "raw_text": text}

        m = re.search(r"\b([0-9A-Fa-f]{4,32})\b\s*tag\b", text, re.I)
        if m:
            epc = m.group(1).upper()
            return {"EpcName": epc, "raw_text": text}

        # 如果整个 payload 仅是 EPC 值，也视为标签
        if re.fullmatch(r"[0-9A-Fa-f]{4,32}", text):
            return {"EpcName": text.upper(), "raw_text": text}

        return None

    def _push_event(self, event: RFIDEvent) -> None:
        with self._events_lock:
            self._events.append(event)

    def get_diagnostics(self) -> Dict[str, Any]:
        now = time.time()
        age = None
        if self._last_recv_ts > 0:
            age = now - self._last_recv_ts
        return {
            "running": self._running,
            "listen_port": self.listen_port,
            "server_addr": self.server_addr,
            "received_packets": self._received_packets,
            "last_recv_age_s": age,
        }

    def _bootstrap_start_reading(self) -> None:
        variants = ["StartReading", "StartReading\n", "StartReading\r\n"]
        for cmd in variants:
            self._send_with_retry(cmd, retries=1, retry_interval_s=0.05)
            time.sleep(0.05)

    def _emit_no_data_diagnostic(self) -> None:
        if not self.diagnostic_mode:
            return
        now = time.time()
        if now - self._last_diag_ts < self.diagnostic_interval_s:
            return
        self._last_diag_ts = now
        if self._last_recv_ts == 0.0:
            print(
                f"[RFID][Diag] no UDP packet yet. listen=:{self.listen_port}, target={self.server_addr}"
            )
        else:
            age = now - self._last_recv_ts
            print(
                f"[RFID][Diag] no new packet for {age:.2f}s. received_packets={self._received_packets}"
            )
