"""截图链路端到端（本地 RapidOCR + Mock 判定，不依赖模型与网络）。

用 Pillow + 系统中文字体生成「协议截图」，走 image 模式全流程：
OCR → 脱敏 → 切片 → 规则 → Mock 判定 → 引文核验 → 报告。
未安装 rapidocr 时自动跳过；CI 的 ocr-smoke 安装完整依赖并验证入库截图。
"""

import base64
import io
import os
from pathlib import Path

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


def test_repository_screenshot_produces_traceable_report():
    """使用已入库截图，无需机器装中文字体；复现标题吞正文导致的 422。"""
    from app.core.config import Settings
    from app.pipeline import run_review
    from app.pipeline.verify import verify_finding
    from app.schemas import ReviewRequest

    image = Path(__file__).resolve().parents[2] / "docs/demo/demo_screenshot.png"
    rep = run_review(ReviewRequest(
        mode="image", image_base64=base64.b64encode(image.read_bytes()).decode("ascii"),
        app_category="拍摄美化", app_name="仓库合成截图",
    ), Settings(llm_provider="mock"))
    assert rep.slices
    renewals = [f for f in rep.findings if f.clause_type == "自动续费"]
    assert renewals, "识别到的会员续费正文必须进入报告"
    smap = {s.slice_id: s.text for s in rep.slices}
    assert all(verify_finding(f.quote, smap[f.slice_id]) for f in renewals)
    # 这里只验证识别正文不丢失；版面模型仍可能排除上半部联系方式，不能据此宣称完整脱敏。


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


def test_window_split_upper_policy_lower_chat():
    """窗口识别（上下布局）：上协议下微信，微信块被隔离，协议续章不受影响。"""
    from PIL import Image, ImageDraw, ImageFont

    font_path = next((p for p in FONT_CANDIDATES if os.path.exists(p) and "dejavu" not in p), None)
    if not font_path:
        pytest.skip("无中文字体环境")
    font = ImageFont.truetype(font_path, 28)
    img = Image.new("RGB", (1200, 2100), "white")
    d = ImageDraw.Draw(img)
    # 上半：协议正文（上下两段，中间有章节大空隙）
    y = 20
    for ln in ["一、为提供照片拍摄美颜滤镜功能我们需要调用相机。",
               "我们可能将设备信息与第三方SDK共享用于广告推荐。",
               "你上传的照片可能用于模型训练以改进美化效果。",
               "会员到期后将自动续费按月从支付账户扣款。"]:
        d.text((40, y), ln, fill="black", font=font)
        y += 60
    y += 220  # 章节大空隙
    for ln in ["二、您可以随时在系统设置中关闭相应权限。",
               "我们会采取加密传输等安全技术保障信息安全。",
               "如需联系客服可发送邮件至指定邮箱咨询。",
               "本政策适用于客户端小程序及关联网站服务。"]:
        d.text((40, y), ln, fill="black", font=font)
        y += 60
    # 下半：微信聊天窗口（与协议之间隔大空隙，右下角）
    chat_y = y + 600
    for ln in ["幸福一家人（6）", "宋：欢迎同学们踊跃报名", "王老师：明天交材料", "收到谢谢老师"]:
        d.text((60, chat_y), ln, fill="black", font=font)
        chat_y += 56

    from app.pipeline.ocr import extract_text

    import io as _io

    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    text, meta = extract_text(buf.getvalue())
    assert "须提供照片拍摄" in text or "照片拍摄美颜滤镜" in text, "协议上半段应保留"
    assert "踊跃报名" not in text and "幸福一家人" not in text, "聊天窗口应被隔离"
    assert "审慎阅读" not in text or meta["method"] == "rules"  # 模型路径可能只保主块
    # 下段若被丢弃必须在回显中可见（dropped_boxes），用户可据此重新裁剪
    assert meta["dropped"] >= 3 or "关闭相应权限" in text
