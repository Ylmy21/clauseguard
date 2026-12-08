"""截图 OCR：RapidOCR + 版面模型窗口识别 + 识别区域可视化回显。

窗口识别的主方案是**版面分析模型**（rapid-layout，CDLA 数据集的 onnx 模型，
与 RapidOCR 同为 onnxruntime 栈）：按视觉特征检测 text/title/header 等区域，
不依赖窗口怎么摆放——左右并排、上下排布、多窗口均适用。
规则法（y 分块 + 左边缘聚类）保留为模型不可用时的降级路径。

透明化设计：OCR 看到了什么区域，就画给用户看——绿框 = 已审查，红框 = 已忽略。
"""

import base64
import io

from ..errors import OCRError

_engine = None
_layout_engine = None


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


# ---------------- 版面模型（主方案） ----------------


def _layout_regions(image_bytes: bytes):
    """返回 [(bbox, cls)]，仅 text/title 类、按面积降序；模型不可用返回 []。"""
    global _layout_engine
    try:
        if _layout_engine is None:
            from rapid_layout import RapidLayout

            _layout_engine = RapidLayout()
        out = _layout_engine(image_bytes)
    except Exception:
        return []
    regions = []
    for box, cls, score in zip(out.boxes, out.class_names or [], out.scores or []):
        if cls in ("text", "title") and (score or 0) > 0.3:
            x0, y0, x1, y1 = box
            regions.append(((x0, y0, x1, y1), cls))
    regions.sort(key=lambda r: (r[0][2] - r[0][0]) * (r[0][3] - r[0][1]), reverse=True)
    return regions


def _x_overlap(a, b) -> float:
    """两框水平投影重叠比例（相对较窄者）。"""
    w = min(a[2], b[2]) - max(a[0], b[0])
    return max(0.0, w) / max(1.0, min(a[2] - a[0], b[2] - b[0]))


def _y_gap(a, b) -> float:
    return max(0.0, max(a[1] - b[3], b[1] - a[3]))


def _filter_by_layout(lines: list[dict], regions: list, img_h: float = 0.0) -> list[dict] | None:
    """按版面区域过滤。

    主区域 = 面积最大的 text 块，迭代并入满足「x 投影重合 ≥80% 且纵向紧邻
    （间隙 ≤ 主块高 50% 或图高 3%）」的其他 text 块——同窗口正文常被模型按
    章节切成多段（实测四段 x∈[790,1714]、间隙 60-80px 全部并入）；隔了半屏
    的同列窗口（如上协议下聊天）因纵向不邻接而排除。聊天窗口通常被检为
    figure（深色侧栏+头像），天然不进 text 集。title 块单独收编。
    其余整块排除（红框回显可见）——「宁少审、不外泄」。
    覆盖率过低时返回 None（规则法兜底）。
    """
    if not regions:
        return None
    main = regions[0][0]
    texts = [r for r in regions if r[1] == "text"]
    merged_ids = {id(main)}
    changed = True
    while changed:
        changed = False
        for r in texts:
            if id(r) in merged_ids:
                continue
            b = r[0]
            if _x_overlap(b, main) >= 0.80 and _y_gap(b, main) <= max(
                (main[3] - main[1]) * 0.5, img_h * 0.03, 30.0
            ):
                main = (
                    min(main[0], b[0]), min(main[1], b[1]),
                    max(main[2], b[2]), max(main[3], b[3]),
                )
                merged_ids.add(id(r))
                changed = True
    mx0, my0, mx1, my1 = main
    pad_x = (mx1 - mx0) * 0.12
    pad_y = (my1 - my0) * 0.12 + 20
    titles = [r for r in regions if r[1] == "title"]
    kept = []
    for l in lines:
        cx, cy = l["cx"], l["cy"]
        if mx0 - pad_x <= cx <= mx1 + pad_x and my0 - pad_y <= cy <= my1 + pad_y:
            kept.append(l)
            continue
        for (x0, y0, x1, y1), _cls in titles:
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                kept.append(l)
                break
    if len(kept) < len(lines) * 0.35:
        return None
    return sorted(kept, key=lambda l: l["cy"])


# ---------------- 规则法（降级路径） ----------------


def _block_chars(block: list[dict]) -> int:
    return sum(len(l["text"]) for l in block)


def _x_filter(block: list[dict], img_w: float) -> list[dict]:
    """规则列过滤：左边缘密度峰聚簇（详见 docstring 历史）。"""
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
        xs = sorted(l["cx"] for l in block)
        med = xs[len(xs) // 2]
        keep = [l for l in block if abs(l["cx"] - med) <= img_w * 0.28]
        return keep if len(keep) >= len(block) * 0.4 else block
    med_cx = _median([l["cx"] for l in in_cluster])
    keep = []
    for l in block:
        if best_lo - win * 0.5 <= l["bbox"][0] <= best_lo + win * 2.0:
            keep.append(l)
        elif abs(l["cx"] - med_cx) > img_w * 0.22:
            continue
        else:
            keep.append(l)
    return keep


def _drop_isolated(keep: list[dict]) -> list[dict]:
    if len(keep) < 4:
        return keep
    gaps = [keep[i + 1]["cy"] - keep[i]["cy"] for i in range(len(keep) - 1)]
    med_gap = max(_median(gaps), 1.0)
    result = []
    for i, l in enumerate(keep):
        up = (l["cy"] - keep[i - 1]["cy"]) if i > 0 else med_gap
        down = (keep[i + 1]["cy"] - l["cy"]) if i < len(keep) - 1 else med_gap
        if up > med_gap * 4 and down > med_gap * 4:
            continue
        result.append(l)
    return result if len(result) >= len(keep) * 0.6 else keep


def _main_block(lines: list[dict], img_w: float, img_h: float) -> list[dict]:
    """规则法窗口识别（模型不可用的降级路径）：y 大空隙分块 + 块内左缘列过滤
    + 跨块同列/体量取舍。已知局限：同列上下紧邻的大块无内容信号可分。"""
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
        kept = []
        for b in blocks:
            cx = _median([l["cx"] for l in b])
            if b is main:
                kept += b
            elif abs(cx - main_cx) <= img_w * 0.20 and _block_chars(b) >= main_size * 0.40:
                kept += b
        blocks = [sorted(kept, key=lambda l: l["cy"])] if kept else [main]

    return _drop_isolated(blocks[0])


# ---------------- 主入口 ----------------


def extract_text(image_bytes: bytes, backend: str = "rapidocr") -> tuple[str, dict]:
    """OCR + 窗口识别。返回 (文本, 元信息{dropped, kept, dropped_boxes, img_size, method})。"""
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

    kept = _filter_by_layout(lines, _layout_regions(image_bytes), img_h)
    method = "layout-model"
    if kept is None:
        kept = _main_block(lines, img_w, img_h)
        method = "rules"

    kept_set = {id(l) for l in kept}
    meta = {
        "dropped": len(lines) - len(kept),
        "kept": [l["bbox"] for l in kept],
        "dropped_boxes": [l["bbox"] for l in lines if id(l) not in kept_set],
        "img_size": (img_w, img_h),
        "method": method,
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
    if img.width > 860:
        img = img.resize((860, max(1, int(img.height * 860 / img.width))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
