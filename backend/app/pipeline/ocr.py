"""截图 OCR：RapidOCR（本地 onnxruntime，免装 Paddle）。识别结果随后进入脱敏。"""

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


def extract_text(image_bytes: bytes, backend: str = "rapidocr") -> str:
    if backend != "rapidocr":
        raise OCRError(f"未知 OCR 后端：{backend}", hint="目前支持 rapidocr")
    result, _ = _get_engine()(image_bytes)
    lines = [row[1] for row in (result or [])]
    return "\n".join(lines)
