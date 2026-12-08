"""截图 OCR：RapidOCR（本地）+ 自动主体聚焦 + 识别区域可视化回显。

透明化设计（优于特征词猜测）：OCR 看到了什么区域，就画给用户看什么区域——
绿框 = 已审查的文本行；红框 = 自动聚焦丢弃的离群行（如侧栏聊天窗口）。
用户确认区域不对 → 重新裁剪。所见即所审，不依赖任何内容猜测。
"""

import base64
import io

from ..errors import OCRError

_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as e:
            raise OCRError(
                "未安装 rapidocr-onnxruntime",
                hint="在 backend/ 下执行 pip install rapidocr-onnxruntime",
            ) from e
        _engine = RapidOCR()
    return _engine


def _median(vals: list[float]) -> float:
    s = sorted(vals)
    return s[len(s) // 2] if s else 0.0


def _block_chars(block: list[dict]) -> int:
    return sum(len(l["text"]) for l in block)


def _x_filter(block: list[dict], img_w: float) -> list[dict]:
    """块内列过滤（左右并排窗口，y 向交错无空隙可切）。

    用「左边缘对齐」而非行中心：网页正文/聊天窗口各自的文字有一个共同的
    左缘起点，比长短不一的行中心稳得多。步骤：
    1) 行左边缘 x0 的密度峰 = 主窗口的左缘簇
    2) 峰窗外的行，仅当其中心也远离主块中心（异列强信号）才丢弃——
       居中标题/缩进条款因此保留，聊天窗口（左缘与中心都在另一侧）必丢
    """
    if len(block) < 3 or img_w <= 0:
        return block
    import bisect

    x0s = sorted(l["bbox"][0] for l in block)
    win = max(img_w * 0.10, 1.0)
    best_lo, best_cnt = x0s[0], 0
    for i, x in enumerate(x0s):
        j = bisect.bisect_right(x0s, x + win)
        if j - i > best_cnt:
            best_cnt, best_lo = j - i, x
    in_cluster = [l for l in block if best_lo - win * 0.5 <= l["bbox"][0] <= best_lo + win * 2.0]
    if len(in_cluster) < len(block) * 0.35:
        # 左缘不聚簇（罕见），退回中心中位法
        xs = sorted(l["cx"] for l in block)
        med = xs[len(xs) // 2]
        keep = [l for l in block if abs(l["cx"] - med) <= img_w * 0.28]
        return keep if len(keep) >= len(block) * 0.4 else block
    med_cx = _median([l["cx"] for l in in_cluster])
    keep = []
    for l in block:
        if best_lo - win * 0.5 <= l["bbox"][0] <= best_lo + win * 2.0:
            keep.append(l)
        elif abs(l["cx"] - med_cx) > img_w * 0.22:  # 异列强信号才丢
            continue
        else:
            keep.append(l)  # 居中标题/缩进条款等
    return keep


def _main_block(lines: list[dict], img_w: float, img_h: float) -> list[dict]:
    """窗口识别（两层）：

    1) y 向大空隙分块（上下排布的窗口，屏幕截图里窗口间有明显空白带）
    2) 块内 x 列过滤（左右并排的窗口，行在 y 向交错、无空隙可切）
    3) 跨块取舍：异列块丢、体量 < 主块 40% 的小块丢、其余保留（协议续章）
    4) 孤立行剔除（状态栏/悬浮通知）

    已知局限（如实披露）：与主块同列、上下紧邻且体量可观的块（如恰好占
    半屏的聊天窗口与协议续章）无内容信号可分——此时保留并交由识别区域
    回显（render_preview）让用户确认，不硬猜。
    """
    if len(lines) < 4 or img_w <= 0:
        return lines
    lines = sorted(lines, key=lambda l: l["cy"])
    heights = [l["bbox"][3] - l["bbox"][1] for l in lines]
    med_h = max(_median(heights), 1.0)
    gaps = [lines[i + 1]["cy"] - lines[i]["cy"] for i in range(len(lines) - 1)]
    thresh = max(_median(gaps) * 3.5, med_h * 3.0, img_h * 0.02)

    blocks, cur = [], [lines[0]]
    for i in range(1, len(lines)):
        if lines[i]["cy"] - lines[i - 1]["cy"] > thresh:
            blocks.append(cur)
            cur = []
        cur.append(lines[i])
    blocks.append(cur)

    blocks = [b for b in (_x_filter(b, img_w) for b in blocks) if b]
    if not blocks:
        return lines

    if len(blocks) > 1:
        main = max(blocks, key=_block_chars)
        main_cx = _median([l["cx"] for l in main])
        main_size = _block_chars(main)
        kept: list[dict] = []
        for b in blocks:
            cx = _median([l["cx"] for l in b])
            if b is main:
                kept += b
            elif abs(cx - main_cx) <= img_w * 0.20 and _block_chars(b) >= main_size * 0.40:
                kept += b  # 同列且体量可观：协议续章
        blocks = [sorted(kept, key=lambda l: l["cy"])] if kept else [main]

    keep = blocks[0]
    if len(keep) >= 4:
        gaps2 = [keep[i + 1]["cy"] - keep[i]["cy"] for i in range(len(keep) - 1)]
        med_gap = max(_median(gaps2), 1.0)
        result = []
        for i, l in enumerate(keep):
            up = (l["cy"] - keep[i - 1]["cy"]) if i > 0 else med_gap
            down = (keep[i + 1]["cy"] - l["cy"]) if i < len(keep) - 1 else med_gap
            if up > med_gap * 4 and down > med_gap * 4:
                continue
            result.append(l)
        if len(result) >= len(keep) * 0.6:
            keep = result
    return keep


def extract_text(image_bytes: bytes, backend: str = "rapidocr") -> tuple[str, dict]:
    """OCR + 自动主体聚焦。返回 (文本, 元信息)。

    元信息：{dropped: 丢弃行数, kept: 保留行 bbox 列表, dropped_boxes: 丢弃行 bbox,
             img_size: (w, h)}——用于前端回显「系统识别与审查的区域」。
    """
    if backend != "rapidocr":
        raise OCRError(f"未知 OCR 后端：{backend}", hint="目前支持 rapidocr")
    result, _ = _get_engine()(image_bytes)
    rows = result or []
    lines: list[dict] = []
    img_w = img_h = 0.0
    for box, txt, _score in rows:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        img_w = max(img_w, max(xs))
        img_h = max(img_h, max(ys))
        lines.append({
            "text": txt,
            "cx": sum(xs) / 4, "cy": sum(ys) / 4,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        })
    kept = _main_block(lines, img_w, img_h)
    kept_set = {id(l) for l in kept}
    meta = {
        "dropped": len(lines) - len(kept),
        "kept": [l["bbox"] for l in kept],
        "dropped_boxes": [l["bbox"] for l in lines if id(l) not in kept_set],
        "img_size": (img_w, img_h),
    }
    return "\n".join(l["text"] for l in kept), meta


def render_preview(image_bytes: bytes, meta: dict) -> str:
    """在提交图上叠加识别区域：绿框=已审查，红框=已忽略。返回 data URL。"""
    from PIL import Image, ImageDraw

    img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    w = max(3, img.width // 300)
    for b in meta.get("dropped_boxes") or []:
        d.rectangle(b, fill=(220, 40, 40, 55), outline=(220, 40, 40, 200), width=w)
    for b in meta.get("kept") or []:
        d.rectangle(b, outline=(26, 148, 65, 235), width=w)
    img = Image.alpha_composite(img, overlay)
    if img.width > 860:  # 控制 base64 体积
        img = img.resize((860, max(1, int(img.height * 860 / img.width))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
