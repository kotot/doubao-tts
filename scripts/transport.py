"""One synchronous Ark request. Never forward API credentials to media hosts."""

import http.client as http
import ipaddress
import json
import os
import re
import socket
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import quality
from seed_config import SeedError
from inputs import MB


def encode(body):
    data = json.dumps(body, ensure_ascii=False).encode()
    if len(data) > 128 * MB:
        raise SeedError("请求超过 128 MB，请将音频改为 URL")
    return data


def generate(route, data, timeout):
    cls = http.HTTPSConnection if route.scheme == "https" else http.HTTPConnection
    conn = cls(route.authority, timeout=timeout)
    try:
        conn.request(
            "POST",
            route.prefix,
            body=data,
            headers={"Content-Type": "application/json", **route.headers()},
        )
        response = conn.getresponse()
        if response.status != 200:
            detail = {
                400: "检查素材规格、参数与模型权限",
                401: "检查密钥",
                403: "检查网关或模型权限",
                404: "检查接口路径及模型",
                429: "检查配额及频率",
            }.get(response.status, "请查看方舟或网关日志")
            raise SeedError(f"生成失败 HTTP {response.status}，{detail}")
        reply = json.loads(response.read(8 * MB))
        if (
            not isinstance(reply, dict)
            or reply.get("error")
            or not isinstance(reply.get("content"), dict)
        ):
            raise SeedError("响应缺少生成结果，请检查网关返回及用量")
        return reply
    finally:
        conn.close()


class PublicHTTPS(http.HTTPSConnection):
    def connect(self):
        # Resolve once and connect to that IP, keeping the hostname for TLS.
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for addr in addresses:
            ip = ipaddress.ip_address(addr[4][0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                raise SeedError("拒绝非公网下载地址")
        for _, _, _, _, addr in addresses:
            try:
                sock = socket.create_connection((addr[0], addr[1]), self.timeout)
            except OSError:
                continue
            with sock:
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            return
        raise SeedError("产物服务器连接失败")


def download(url, dest):
    if not isinstance(url, str):
        raise SeedError("产物地址缺失")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.port not in (443, None)
        or re.search(r"[\s\\#\x00-\x1f]", url)
    ):
        raise SeedError("产物需要公网 HTTPS 地址")
    conn = PublicHTTPS(parsed.hostname, timeout=180)
    limit = (8 if dest.suffix in (".jsonl", ".srt") else 1536) * MB
    tmp = None
    try:
        conn.request("GET", parsed.path + ("?" + parsed.query if parsed.query else ""))
        res = conn.getresponse()
        if res.status != 200 or "text/html" in res.getheader("Content-Type", "").lower():
            raise SeedError("下载失败或返回错误页面")
        size = 0
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
            tmp = Path(out.name)
            while True:
                chunk = res.read(MB)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise SeedError("产物超过本地下载限制")
                out.write(chunk)
        if not size or size != int(res.getheader("Content-Length", str(size))):
            raise SeedError("产物为空或下载不完整")
        os.link(tmp, dest)
    finally:
        conn.close()
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def artifacts(reply, body, video):
    content = reply["content"]
    tracks = content.get("audios") or []
    if not tracks or not isinstance(tracks, list):
        raise SeedError("响应中缺少音轨，请先检查方舟用量")
    ext = body["output_format"]
    if ext == "ogg_opus":
        ext = "ogg"
    for n, item in enumerate(tracks, 1):
        kind = item.get("type")
        if kind not in ("speaker", "sfx", "bgm", "composite"):
            kind = "audio"
        yield f"{n:02d}-{kind}.{ext}", item.get("url")
    for name in body.get("include", []):
        if name == "video_url":
            url = content.get(name)
            suffix = Path(urlsplit(url or "").path).suffix.lower()
            if suffix not in (".mov", ".mp4"):
                suffix = ".mov" if urlsplit(video).path.lower().endswith(".mov") else ".mp4"
            yield "video" + suffix, url
        else:
            key, fmt = name.split(".")
            yield (
                name,
                next(
                    (
                        item.get("url")
                        for item in content.get(key) or []
                        if item.get("format") == fmt
                    ),
                    None,
                ),
            )


def save(reply, body, video, folder, context=None):
    saved, failed = [], []
    for filename, url in artifacts(reply, body, video):
        try:
            download(url, folder / filename)
            saved.append(filename)
        except (OSError, ValueError, http.HTTPException, SeedError):
            failed.append(filename)
    report = dict(model=body["model"], directory=str(folder.resolve()), files=saved, missing=failed)
    context = context or {}
    if "plan" in context:
        report["plan"] = context["plan"]
    usage = reply.get("usage")
    if isinstance(usage, dict):
        report["usage"] = {
            k: usage[k]
            for k in ("duration_ms", "final_duration_ms")
            if type(usage.get(k)) is int and usage[k] >= 0
        }
    report["quality"] = quality.generated(
        folder, saved, context.get("expected"), context.get("duration"), context.get("local_srt")
    )
    if body.get("dubbing_config", {}).get("custom_subtitle"):
        report["subtitle"] = "沿用输入 SRT"
    with (folder / "result.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report
