from typing import Literal, Optional

from pydantic import BaseModel, Field

Classification = Literal["necessary", "optional", "suspected_overreach"]


class ReviewRequest(BaseModel):
    mode: Literal["url", "text", "image"]
    url: Optional[str] = None
    text: Optional[str] = None
    image_base64: Optional[str] = None  # 截图（PNG/JPG）的 base64
    app_category: str = Field(..., description="App 类别，如 拍摄美化")
    app_name: str = ""


class Slice(BaseModel):
    slice_id: str  # S001…
    text: str


class Candidate(BaseModel):
    slice: Slice
    permission: str  # 命中的权限名，如 通讯录


class Finding(BaseModel):
    permission: str
    classification: Classification
    slice_id: str
    quote: str  # 必须逐字来自该切片，核验不过不上报
    explanation: str  # 面向非技术用户的通俗解释
    consequence: str = ""  # 后果：SDK 共享 / AI 训练 / 自动续费 / 免责…
    risk: str = ""  # 由权限词表补充
    ios_steps: str = ""
    android_steps: str = ""


class Report(BaseModel):
    app_name: str
    app_category: str
    summary: str
    findings: list[Finding]
    slices: list[Slice] = []  # 原文切片：前端展示原文、评测脚本独立复核引文
    blocked_count: int = 0  # 因引文无法核验被拦截的结论数（透明度指标）
    elapsed_ms: int
    input_chars: int
    drafts: dict[str, str] = {}  # withdraw / delete 申请草稿
    privacy_note: str = "提交内容已脱敏处理；本报告仅为技术参考，不构成法律意见。"
