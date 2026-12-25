"""Seed TTS 3.0 transports. Share the selected route between HTTP and WebSocket."""

import base64
import binascii
import http.client
import json
import re
import uuid

from tts_config import TTSError

CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"
FLUSHED = "TTS_STREAM_FINAL_REASON_FLUSHED"


def server_error(event, status="stream"):
    # Do not echo request text, headers, or raw provider messages.
    error = event.get("error") if isinstance(event, dict) else None
    info = []
    if isinstance(error, dict):
        for k in ("code", "type", "param", "request_id"):
            v = str(error.get(k) or "")
            if re.fullmatch(r"[A-Za-z0-9_.\[\]:-]{1,128}", v):
                info.append(f"{k}={v}")
    hint = {
        401: "检查语音密钥或代理 Token 和鉴权方式",
        403: "检查 TTS 3.0 及音色权限",
        429: "达到并发或额度限制",
    }.get(status, "检查音色、参数及服务状态")
    return TTSError(f"{status} {hint} " + " ".join(info))


def decode(line):
    try:
        event = json.loads(line)
    except (ValueError, UnicodeError):
        raise TTSError("响应不是有效 JSON") from None
    if not isinstance(event, dict) or not isinstance(event.get("event"), str):
        raise TTSError("缺少 event 字段")
    return event


def http_events(voice, body, headers, timeout, route):
    connection = (
        http.client.HTTPSConnection if route.scheme == "https" else http.client.HTTPConnection
    )
    conn = connection(route.authority, timeout=timeout)
    try:
        conn.request(
            "POST",
            route.path(voice),
            json.dumps(body, ensure_ascii=False).encode(),
            {**headers, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            try:
                event = json.loads(response.read(65536))
            except ValueError:
                event = {}
            raise server_error(event, response.status)
        for line in response:
            if line.strip():
                yield decode(line)
    finally:
        conn.close()


def ws_events(voice, body, headers, timeout, route):
    try:
        from websockets.exceptions import InvalidStatus
        from websockets.sync.client import ClientConnection, connect
    except (ImportError, TypeError):
        raise TTSError("WebSocket 需要 Python 3.11+ 和 websockets 15–17，或改用 HTTP") from None

    class FixedEndpoint(ClientConnection):
        def handshake(self, *args, **kwargs):
            try:
                return super().handshake(*args, **kwargs)
            except InvalidStatus as exc:
                # Some versions follow redirects and only strip standard auth headers.
                raise server_error({}, exc.response.status_code) from None

    # The input is one prepared script. Feed it incrementally without flushing
    # between fragments, so alignment stays on one timeline.
    params = dict(body)
    text = params.pop("text")
    with connect(
        route.websocket_url(voice),
        create_connection=FixedEndpoint,
        additional_headers=headers,
        open_timeout=timeout,
        close_timeout=5,
        max_size=16 * 1024 * 1024,
    ) as sock:
        sock.send(json.dumps({"event": "init", **params}, ensure_ascii=False))
        first = decode(sock.recv(timeout=timeout))
        yield first
        if first["event"] != "ready":
            raise TTSError("WebSocket 未返回 ready")
        for fragment in text.splitlines(keepends=True):
            if fragment:
                sock.send(json.dumps({"event": "text", "content": fragment}, ensure_ascii=False))
        sock.send(json.dumps({"event": "close"}))
        while True:
            yield decode(sock.recv(timeout=timeout))


def consume(events, write):
    alignments = []
    ready = False
    size = 0
    for event in events:
        kind = event["event"]
        if kind == "error":
            raise server_error(event)
        if kind == "ready":
            if ready:
                raise TTSError("重复的 ready")
            ready = True
        elif not ready:
            raise TTSError("缺少 ready")
        elif kind == "audio":
            try:
                data = base64.b64decode(event.get("audio"), validate=True)
            except (TypeError, ValueError, binascii.Error):
                raise TTSError("音频编码损坏") from None
            if data:
                write(data)
                size += len(data)
        elif kind == "alignment":
            alignments.append(event)
        elif kind == "final":
            if event.get("reason") == FLUSHED:
                continue
            if event.get("is_final") is not True or event.get("reason") != CLOSED:
                raise TTSError("合成未正常结束")
            if not size:
                raise TTSError("服务端未返回音频")
            return alignments
    raise TTSError("响应中断，缺少 final/CLOSED")


def request(voice, body, route, ws, timeout, write):
    request_id = str(uuid.uuid4())
    headers = {**route.headers(), "X-Request-Id": request_id}
    events = (ws_events if ws else http_events)(voice, body, headers, timeout, route)
    try:
        try:
            result = consume(events, write)
        finally:
            events.close()
    except Exception as exc:
        detail = str(exc) if isinstance(exc, TTSError) else type(exc).__name__
        raise TTSError(
            f"{detail.replace(route.secret, '***')} (client_request_id={request_id})"
        ) from None
    return result
