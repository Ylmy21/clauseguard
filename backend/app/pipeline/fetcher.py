"""网页抓取：只读公开页面、按域名限流、超时降级为提示粘贴（对应开题的伦理承诺）。

SSRF 防护：仅允许 http/https，且解析出的所有地址不得为内网/回环/链路本地。
已知局限：仅校验初始 URL，重定向目标未逐跳校验（TODO，见伦理清单）。
"""

import ipaddress
import re
import socket
import time
from urllib.parse import urlparse

import httpx

from ..errors import FetchFailed

_last_fetch: dict[str, float] = {}

_TAG = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_HTML = re.compile(r"<[^>]+>")
_BLANK = re.compile(r"\n{3,}")


def html_to_text(html: str) -> str:
    html = _TAG.sub(" ", html)
    html = _HTML.sub("\n", html)
    for a, b in [
        ("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"),
        ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"),
    ]:
        html = html.replace(a, b)
    return _BLANK.sub("\n\n", html).strip()


def assert_public_url(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise FetchFailed("仅支持 http/https 链接", hint="请提交以 http:// 或 https:// 开头的链接。")
    host = p.hostname or ""
    if not host:
        raise FetchFailed("链接缺少主机名", hint="请检查链接是否完整。")
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception as e:
        raise FetchFailed(f"域名解析失败：{e}", hint="请检查链接，或改用粘贴文本。")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise FetchFailed(
                "拒绝访问非公开地址", hint="本工具只读取公开网页，不支持内网或本机地址。"
            )


def fetch(url: str, timeout: int = 10, interval: float = 3.0) -> str:
    """抓取隐私政策页面正文。失败/超时抛 FetchFailed，前端提示改用粘贴文本。"""
    assert_public_url(url)
    try:
        domain = url.split("//", 1)[-1].split("/", 1)[0]
    except Exception:
        domain = url
    wait = interval - (time.monotonic() - _last_fetch.get(domain, 0.0))
    if wait > 0:
        time.sleep(wait)  # 同域名限流
    _last_fetch[domain] = time.monotonic()
    try:
        resp = httpx.get(
            url,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "ClauseGuard/0.2 (course-project; read-only)"},
        )
        resp.raise_for_status()
    except Exception as e:  # 网络错误统一降级
        raise FetchFailed(f"网页抓取失败：{e}", hint="请改用「粘贴文本」方式提交协议内容。")
    return html_to_text(resp.text)
