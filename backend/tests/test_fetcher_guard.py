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
