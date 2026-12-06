"""SSRF 防护：拒绝内网/回环/非 http(s) 地址。"""

import pytest

from app.errors import FetchFailed
from app.pipeline.fetcher import assert_public_url, html_to_text


def test_localhost_rejected():
    with pytest.raises(FetchFailed):
        assert_public_url("http://127.0.0.1:8000/privacy")


def test_private_ip_rejected():
    with pytest.raises(FetchFailed):
        assert_public_url("http://192.168.1.1/privacy")


def test_bad_scheme_rejected():
    with pytest.raises(FetchFailed):
        assert_public_url("file:///C:/windows/win.ini")


def test_html_to_text_strips_tags():
    html = "<html><script>bad()</script><style>x</style><p>你好&nbsp;世界</p></html>"
    text = html_to_text(html)
    assert "你好 世界" in text
    assert "bad" not in text and "x" not in text.strip()


def test_html_to_text_strips_noise_regions():
    # 导航/页脚/页头噪声不进正文（P0-4）
    html = (
        "<html><nav><a>首页</a><a>关于我们</a></nav>"
        "<header>网站LOGO 消息通知</header>"
        "<main><p>启用滤镜前，须允许读取通讯录。</p></main>"
        "<footer>Copyright © 2026 备案号 京ICP证</footer></html>"
    )
    text = html_to_text(html)
    assert "通讯录" in text
    assert "首页" not in text and "Copyright" not in text and "备案号" not in text


def test_next_url_resolves_relative_redirect():
    from types import SimpleNamespace

    from app.pipeline.fetcher import next_url

    resp = SimpleNamespace(status_code=302, headers={"location": "/privacy/full"})
    assert next_url(resp, "https://a.com/x/y") == "https://a.com/privacy/full"
    resp200 = SimpleNamespace(status_code=200, headers={})
    assert next_url(resp200, "https://a.com/x") is None
    resp302_noloc = SimpleNamespace(status_code=302, headers={})
    assert next_url(resp302_noloc, "https://a.com/x") is None
