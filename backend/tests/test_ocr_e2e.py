"""截图链路端到端（本地 RapidOCR + Mock 判定，不依赖模型与网络）。

用 Pillow + 系统中文字体生成「协议截图」，走 image 模式全流程：
OCR → 脱敏 → 切片 → 规则 → Mock 判定 → 引文核验 → 报告。
CI 不装 rapidocr，自动跳过。
"""

import base64
import io
import os

import pytest

pytest.importorskip("rapidocr_onnxruntime", reason="CI 未安装 rapidocr")

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",      # Windows 微软雅黑
    r"C:\Windows\Fonts\simsun.ttc",    # Windows 宋体
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",  # CI 兜底（中文会画不出来，跳过）
]


def _make_png(lines: list[str]) -> bytes | None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        pytest.skip("Pillow 未安装")
    font_path = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
    if font_path is None or "dejavu" in str(font_path):
        pytest.skip("无中文字体环境")
    font = ImageFont.truetype(font_path, 28)
    img = Image.new("RGB", (1100, 60 + 44 * len(lines)), "white")
    d = ImageDraw.Draw(img)
    y = 20
    for ln in lines:
        d.text((20, y), ln, fill="black", font=font)
        y += 44
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_screenshot_end_to_end():
    png = _make_png(
        [
            "启用滤镜前，须允许读取通讯录。",
            "会员到期后将自动续费。",
            "客服电话 13812345678。",
        ]
    )
    from app.core.config import Settings
    from app.pipeline import run_review
    from app.schemas import ReviewRequest

    req = ReviewRequest(
        mode="image",
        image_base64=base64.b64encode(png).decode("ascii"),
        app_category="拍摄美化",
        app_name="截图示例",
    )
    rep = run_review(req, Settings(llm_provider="mock"))
    perms = {f.permission for f in rep.findings if f.kind == "permission"}
    risks = {f.clause_type for f in rep.findings if f.kind == "risk_clause"}
    assert "通讯录" in perms, f"OCR 结果应命中通讯录：slices={rep.slices}"
    assert "自动续费" in risks
    assert "13812345678" not in rep.model_dump_json()  # 截图里的手机号已脱敏


def test_auto_crop_drops_side_window_text():
    """用户未手动裁剪时：右侧混入的聊天窗口文本被自动聚焦丢弃，不进管线。"""
    from PIL import Image, ImageDraw, ImageFont

    font_path = next((p for p in FONT_CANDIDATES if os.path.exists(p) and "dejavu" not in p), None)
    if not font_path:
        pytest.skip("无中文字体环境")
    font = ImageFont.truetype(font_path, 28)
    img = Image.new("RGB", (1600, 640), "white")
    d = ImageDraw.Draw(img)
    policy_lines = [
        "启用滤镜前，须允许读取通讯录。",
        "我们可能将设备信息与第三方共享。",
        "你上传的照片可能用于模型训练。",
        "会员到期后将自动续费按月扣款。",
        "为提供拍摄功能需要调用相机权限。",
        "我们会收集设备型号用于服务保障。",
        "你可以随时关闭相应的授权权限。",
        "本政策适用于客户端与小程序。",
    ]
    y = 20
    for ln in policy_lines:
        d.text((30, y), ln, fill="black", font=font)
        y += 70
    chat_lines = ["幸福一家人", "昨天17:36", "宋：欢迎踊跃报名", "王老师准备材料"]
    y = 60
    for ln in chat_lines:
        d.text((950, y), ln, fill="black", font=font)
        y += 90

    from app.pipeline.ocr import extract_text

    import io as _io

    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    text, meta = extract_text(buf.getvalue())
    assert "须允许读取通讯录" in text
    assert "宋：欢迎踊跃报名" not in text, "侧栏聊天文本应被自动聚焦丢弃"
    assert meta["dropped"] >= 3
    # 回显图：有丢弃时应能渲染出红框预览
    from app.pipeline.ocr import render_preview
    data_url = render_preview(buf.getvalue(), meta)
    assert data_url.startswith("data:image/jpeg;base64,")
    assert len(data_url) > 10000
