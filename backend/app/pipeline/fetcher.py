"""网页抓取：只读公开页面、按域名限流、超时降级为提示粘贴（对应开题的伦理承诺）。

SSRF 防护：仅允许 http/https；**重定向逐跳校验**（手动跟随，每一跳都过
内网/回环检查，防 302 绕过）。最多跟随 5 跳。
"""

import ipaddress
import re
import socket
import time
from urllib.parse import urljoin, urlparse

import httpx

from ..errors import FetchFailed

_last_fetch: dict[str, float] = {}

# 页面噪声标签：导航/页脚/页头/侧栏/表单按钮等，剥离后再抽正文（P0-4 部分）
_TAG = re.compile(
    r"<(script|style|noscript|nav|footer|header|aside|form|button|template)"
    r"[^>]*>.*?</\1>",
    re.S | re.I,
)
_HTML = re.compile(r"<[^>]+>")
_BLANK = re.compile(r"\n{3,}")
_REDIRECT_CODES = (301, 302, 303, 307, 308)
MAX_HOPS = 5


def html_to_text(html: str) -> str:
    html = _TAG.sub(" ", html)
    html = _HTML.sub("\n", html)
    for a, b in [
        ("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"),
        ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"),
        ("&ldquo;", "“"), ("&rdquo;", "”"),
        ("&lsquo;", "‘"), ("&rsquo;", "’"),
        ("&mdash;", "—"), ("&hellip;", "…"),
        ("&middot;", "·"), ("&copy;", "©"),
    ]:
        html = html.replace(a, b)
    # 导航/语言切换等无标点短行（table 布局页面常见）：连续 ≥3 行成块才整块丢弃，
    # 避免误删正文里的单个短行（正文条款均有句读，单行短句保留）
    lines = html.split("\n")
    kept: list[str] = []
    run: list[str] = []
    for ln in lines + ["x" * 20]:  # 哨兵行，冲刷末尾的短行块
        if _NOISE_LINE.match(ln.strip()):
            run.append(ln)
        else:
            if len(run) < 3:
                kept.extend(run)
            run = []
        if not _NOISE_LINE.match(ln.strip()):
            kept.append(ln)
    kept.pop()  # 去掉哨兵
    return _BLANK.sub("\n\n", "\n".join(kept)).strip()


# 纯中英字母/空格、无标点、短于 8 字的行（如「公众平台」「English」）。
# 不含数字：裸编号行（如 "1.2"）是章节上下文的来源，不丢。
_NOISE_LINE = re.compile(r"^[一-鿿A-Za-z ]{1,7}$")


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


def next_url(resp: "httpx.Response", current: str) -> str | None:
    """返回重定向目标（相对地址基于 current 解析）；非重定向返回 None。"""
    if resp.status_code not in _REDIRECT_CODES:
        return None
    loc = resp.headers.get("location")
    if not loc:
        return None
    return str(urljoin(current, loc))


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

    current = url
    for _ in range(MAX_HOPS):
        try:
            resp = httpx.get(
                current,
                timeout=timeout,
                follow_redirects=False,  # 手动跟随：每跳都过 SSRF 校验
                headers={"User-Agent": "ClauseGuard/0.3 (course-project; read-only)"},
            )
        except Exception as e:
            raise FetchFailed(f"网页抓取失败：{e}", hint="请改用「粘贴文本」方式提交协议内容。")
        nxt = next_url(resp, current)
        if nxt is None:
            if resp.status_code >= 400:
                raise FetchFailed(
                    f"目标页返回 HTTP {resp.status_code}", hint="链接可能失效，请改用粘贴文本。"
                )
            return html_to_text(resp.text)
        assert_public_url(nxt)  # 逐跳校验
        current = nxt
    raise FetchFailed(f"重定向超过 {MAX_HOPS} 跳", hint="请直接提交最终页面链接，或改用粘贴文本。")
