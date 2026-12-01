"""流水线异常：都带一个给前端展示的 hint。"""


class PipelineError(Exception):
    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


class FetchFailed(PipelineError):
    """抓取失败/超时 → 提示改用粘贴文本（开题：超时改用粘贴）。"""


class OCRError(PipelineError):
    """OCR 引擎不可用或识别失败。"""


class RedactionLeak(PipelineError):
    """外发内容中检出未被脱敏的个人信息 —— 直接阻断，不允许该报告离开服务端。"""
