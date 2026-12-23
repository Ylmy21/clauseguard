from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# 把 .env 里的所有键（含 ZHIPU_API_KEY 等厂商 key）注入环境变量，
# 否则 pydantic-settings 只读已声明字段，llm.resolve_endpoint 读不到厂商 key。
load_dotenv(BACKEND_DIR / ".env")


class Settings(BaseSettings):
    """LLM_PROVIDER=mock 时不调用任何模型（开发/测试/演示用）。"""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # mock | ollama | zhipu | deepseek | dashscope | moonshot | openai_compatible
    llm_provider: str = "mock"
    llm_base_url: str = ""  # 留空用预设；openai_compatible 必填
    llm_model: str = ""  # 留空用预设
    llm_api_key: str = ""  # 留空则从对应供应商的环境变量读取
    ocr_backend: str = "rapidocr"
    fetch_timeout: int = 10
    fetch_interval: float = 3.0
    rate_limit_per_minute: int = 20  # 0 关闭限流
    log_level: str = "INFO"  # DEBUG 可看各阶段明细
    # 内测调优留存：开启后每次审查把「脱敏后切片 + 结论」追加写入
    # backend/data/captures/（本地 jsonl），供误报分析与规则迭代。
    # 正式试用/公开环境保持关闭。留存的是脱敏后内容，隐私红线不破。
    eval_capture: bool = False
    docs_enabled: bool = False  # /docs 与 /openapi.json 开关（对外部署保持关闭）
    # 后台管理口令：留空则管理面板完全禁用；设值后请求须带 X-Admin-Token 头
    admin_token: str = ""


settings = Settings()
