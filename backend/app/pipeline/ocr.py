"""截图 OCR：RapidOCR（本地 onnxruntime）+ 自动主体区域聚焦。

用户未手动裁剪时的自动兜底（防聊天窗口等混入）：
1. 正文列聚类——行中心 x 与全图中位数偏差超过图宽 30% 的行丢弃
   （聊天窗口在屏幕另一侧；真·两栏正文两栏都近中位数，不会被误删）
2. 孤立行剔除——与前后行距均超过 4 倍中位行距的孤行丢弃
   （状态栏时间、悬浮通知等）
被丢弃的文本不进入后续任何环节（不脱敏、不外发）。自动聚焦为启发式，
无法保证覆盖全部混入场景，最终兜底是流水线的聊天时间戳整体拒绝。
"""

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


def _main_block(lines: list[tuple[str, float, float]], img_w: float) -> list[tuple[str, float, float]]:
    """lines: [(text, cx, cy)]。返回应保留的行。"""
    if len(lines) < 4 or img_w <= 0:
        return lines
    xs = sorted(l[1] for l in lines)
    med = xs[len(xs) // 2]
    keep = [l for l in lines if abs(l[1] - med) <= img_w * 0.30]
    if len(keep) < len(lines) * 0.4:
        return lines  # 聚类后所剩过少：疑似多栏正文，放弃自动裁剪
    # 孤立行剔除（按 y 排序，行距 > 4 倍中位行距且前后皆孤立）
    keep.sort(key=lambda l: l[2])
    if len(keep) >= 4:
        gaps = [keep[i + 1][2] - keep[i][2] for i in range(len(keep) - 1)]
        gaps.sort()
        med_gap = max(gaps[len(gaps) // 2], 1.0)
        result = []
        for i, l in enumerate(keep):
            up = (l[2] - keep[i - 1][2]) if i > 0 else med_gap
            down = (keep[i + 1][2] - l[2]) if i < len(keep) - 1 else med_gap
            if up > med_gap * 4 and down > med_gap * 4:
                continue  # 前后都空旷的孤行：状态栏/悬浮窗
            result.append(l)
        if len(result) >= len(keep) * 0.6:
            keep = result
    return keep


def extract_text(image_bytes: bytes, backend: str = "rapidocr") -> tuple[str, int]:
    """OCR + 自动主体聚焦。返回 (文本, 被丢弃的行数)。"""
    if backend != "rapidocr":
        raise OCRError(f"未知 OCR 后端：{backend}", hint="目前支持 rapidocr")
    result, _ = _get_engine()(image_bytes)
    rows = result or []
    lines: list[tuple[str, float, float]] = []
    img_w = 0.0
    for box, txt, _score in rows:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        cx, cy = sum(xs) / 4, sum(ys) / 4
        img_w = max(img_w, max(xs))
        lines.append((txt, cx, cy))
    kept = _main_block(lines, img_w)
    dropped = len(lines) - len(kept)
    return "\n".join(l[0] for l in kept), dropped
