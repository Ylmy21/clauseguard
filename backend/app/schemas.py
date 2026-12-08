from typing import Literal, Optional

from pydantic import BaseModel, Field

Classification = Literal["necessary", "optional", "suspected_overreach"]
FindingKind = Literal["permission", "risk_clause"]


class ReviewRequest(BaseModel):
    mode: Literal["url", "text", "image"]
    url: Optional[str] = None
    text: Optional[str] = None
    image_base64: Optional[str] = None  # 截图（PNG/JPG）的 base64
    app_category: str = Field(..., description="App 类别，如 拍摄美化")
    app_name: str = ""
    client_id: Optional[str] = Field(
        None, max_length=64,
        description="前端生成的匿名随机 ID（localStorage），仅用于按日去重统计，不含任何个人数据",
    )


class Slice(BaseModel):
    slice_id: str  # S001…
    text: str
    context: str = ""  # 章节上下文路径，如「一、【游戏账号】 > 2.1」


class Candidate(BaseModel):
    slice: Slice
    permission: str  # 命中的权限名，如 通讯录


class Finding(BaseModel):
    kind: FindingKind = "permission"
    permission: str = ""  # kind=permission 时有效
    clause_type: str = ""  # kind=risk_clause 时有效：自动续费/第三方共享/AI训练…
    classification: Optional[Classification] = None  # kind=permission 时有效
    slice_id: str
    quote: str  # 必须逐字来自该切片，核验不过不上报
    explanation: str  # 面向非技术用户的通俗解释
    consequence: str = ""  # 后果：SDK 共享 / AI 训练 / 自动续费 / 免责…
    risk: str = ""  # 由权限词表补充
    advice: str = ""  # 风险条款的应对建议
    law_refs: list[str] = []  # 法规依据（报告展示，供用户核查）
    ios_steps: str = ""
    android_steps: str = ""


class FeedbackRequest(BaseModel):
    kind: Literal["misreport", "comment"] = "comment"
    slice_id: str = ""
    quote: str = Field("", max_length=500)
    permission: str = ""
    comment: str = Field("", max_length=2000)


class Report(BaseModel):
    app_name: str
    app_category: str
    summary: str
    findings: list[Finding]
    slices: list[Slice] = []  # 原文切片：前端展示原文、评测脚本独立复核引文
    blocked_count: int = 0  # 因引文无法核验被拦截的结论数（透明度指标）
    engine: str = ""  # 判定引擎标识（如 glm-5.3 / mock 模板），页面如实展示
    masked_count: int = 0  # 提交内容中被自动脱敏的敏感信息条数
    category_hint: str = ""  # 所选类别与文本特征不符时的提示（如「文本更像『网络游戏』类」）
    ocr_preview: str = ""  # 截图模式的识别区域回显（data URL）：绿框=已审查，红框=已忽略
    highlight_keywords: list[str] = []  # 命中权限的关键词（切片展示时加粗）
    elapsed_ms: int
    input_chars: int
    drafts: dict[str, str] = {}  # withdraw / delete 申请草稿
    privacy_note: str = "提交内容已脱敏处理；本报告仅为技术参考，不构成法律意见。"
