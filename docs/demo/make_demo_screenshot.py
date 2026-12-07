"""生成演示截图 docs/demo/demo_screenshot.png（可复现）。

画面为协议片段，故意包含手机号与「联系人：张伟」，用于演示截图模式 +
本地脱敏（伦理加分点）。运行：backend venv 里 python docs/demo/make_demo_screenshot.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LINES = [
    "五、联系我们",
    "如你对本政策有任何疑问，可联系客服：",
    "客服电话 13812345678",
    "或联系运营专员联系人：张伟",
    "我们将在十五个工作日内回复。",
    "",
    "三、会员服务",
    "免费试用期结束后将自动续费，",
    "按月从你的支付账户扣款。",
]

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def main():
    out = Path(__file__).resolve().parent / "demo_screenshot.png"
    font_path = next((p for p in FONT_CANDIDATES if Path(p).exists()), None)
    if not font_path:
        raise SystemExit("未找到中文字体，请在有中文字体的环境运行")
    font = ImageFont.truetype(font_path, 30)
    line_h = 52
    img = Image.new("RGB", (760, 80 + line_h * len(LINES)), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 760, 8], fill="#1f6feb")  # 顶部蓝条，模拟应用截图观感
    y = 50
    for ln in LINES:
        d.text((36, y), ln, fill="black", font=font)
        y += line_h
    img.save(out)
    print(f"written -> {out}")


if __name__ == "__main__":
    main()
