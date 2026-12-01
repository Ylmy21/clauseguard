"""网页抓取：只读公开页面、按域名限流、超时降级为提示粘贴（对应开题的伦理承诺）。"""

import re
import time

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


def fetch(url: str, timeout: int = 10, interval: float = 3.0) -> str:
    """抓取隐私政策页面正文。失败/超时抛 FetchFailed，前端提示改用粘贴文本。"""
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
            headers={"User-Agent": "ClauseGuard/0.1 (course-project; read-only)"},
        )
        resp.raise_for_status()
    except Exception as e:  # 网络错误统一降级
        raise FetchFailed(f"网页抓取失败：{e}", hint="请改用「粘贴文本」方式提交协议内容。")
    return html_to_text(resp.text)
