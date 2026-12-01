# ClauseGuard 条款卫士

App 隐私政策与用户协议审查 Agent —— 拆解隐私条款，帮助用户按需授权。

对照《个人信息保护法》与《常见类型移动互联网应用程序必要个人信息范围规定》（39 类），
把协议中的权限条款标为 **必要 / 可选 / 疑似越权** 三类，每条结论附原文引文与通俗解释，
并给出 iOS / Android 关闭步骤、撤回同意与删除数据的申请草稿。

## 核心链路

```
提交（URL / 粘贴文本 / 截图）
 → 抓取（只读公开页、限流、超时提示改粘贴）
 → 截图 OCR（RapidOCR）
 → 脱敏（手机号 / 身份证 / 邮箱 / 银行卡，仅内存，不落盘）
 → 条款切片（每片带编号 S001…）
 → 规则命中（权限关键词词表）
 → LLM 判定（本地 Ollama Qwen；类别必要性 + 通俗解释 + 后果）
 → 引文核验（quote 必须逐字来自切片，否则拦截）★防幻觉兜底
 → 报告（三分类 + 原文 + 关闭步骤 + 申请草稿，只起草不代发）
 → 外发残留检查（报告全文不得含被脱敏的个人信息）
```

## 快速开始

```bash
cd clauseguard/backend
python -m venv .venv
source .venv/Scripts/activate      # Windows Git Bash；PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 本地模型（可选；不配 .env 时自动走 Mock 模式，无需模型即可跑通全流程）
ollama pull qwen2.5:7b
cp .env.example .env              # 默认指向本机 Ollama

python -m pytest                  # 单测：引文核验对抗样本、脱敏残留、风险条款、限流、端到端 Mock
uvicorn app.main:app --reload --port 8000
# 浏览器打开 http://localhost:8000
```

或者直接双击 `scripts/dev.bat`（Windows）/ 运行 `scripts/dev.sh`，一键完成上述步骤。

## 目录结构

| 目录 | 内容 | 对应分工（开题 PPT） |
|------|------|----------------------|
| `backend/app/pipeline/` | 审查流水线：抓取/OCR→脱敏→切片→规则→LLM/风险条款→核验→报告 | 后端开发 |
| `backend/app/data/regulations/` | 法规库：39 类规定（已核验）+ 权限词表 + 风险条款词表 | 法规库与评测 |
| `frontend/` | 报告页（纯 HTML/CSS/JS，无构建步骤，CSP 'self'） | 前端与推广 |
| `evaluation/` | 跑批/评分/对抗注入/压测脚本与样本 | 法规库与评测 |
| `deploy/` | docker-compose + Caddyfile（公网部署） | 后端开发 |
| `scripts/` | 一键启动（dev.bat / dev.sh） | 全组 |
| `.github/workflows/` | CI：push/PR 自动跑单测 | — |
| `docs/` | 决策记录、评测方案、伦理风险应对清单、部署方案、**不足与调试清单** | 全组 |

## 功能一览（v0.2）

- 权限审查：规则命中 + LLM 判定「必要 / 可选 / 疑似越权」，附逐字核验的原文引文与关闭步骤
- 风险条款：自动续费 / 第三方共享 / AI 训练 / 免责 / 未成年人 五类确定性识别，附法规依据
- 三种输入：粘贴文本 / 网页链接（限流 + SSRF 防护）/ 截图（本地 OCR + 脱敏）
- 申请草稿：撤回同意（PIPL §15）/ 删除数据（PIPL §47），只起草不代发
- 试用闭环：检测计数 `/api/stats`、误报上报 `/api/feedback`（不收集个人数据）
- 服务防护：按 IP 限流、输入上限、CSP 安全头、外发脱敏残留门禁
- 评测工具：召回/误报/引用准确率评分、5 条恶意注入对抗、5 万字压测

## 已定决策（详见 docs/决策记录.md）

- 后端 Python **FastAPI**，前端纯 HTML+JS。
- LLM 走**多供应商适配层**（OpenAI 兼容）：默认本地 Ollama `qwen2.5:7b`；
  同学调试可切 智谱 / DeepSeek / 通义 / Kimi 或任意兼容端点——
  `LLM_PROVIDER=zhipu` + `export ZHIPU_API_KEY=...` 即可，key 只在环境变量、不入库。
- **截图输入进 MVP**（RapidOCR + 脱敏 + 外发残留门禁）。
- 申请草稿**只生成、不代发**，由用户自行复制发送。
- 未配置 `.env` 时自动进入 **Mock 模式**：用规则启发式出结论，引文保证逐字可核验，
  方便在无模型环境下开发、测试与演示。

## 已知边界

> 完整的现状缺口（P0/P1/P2 分级、19 项待办）与**故障排查速查表**见
> [docs/不足与调试清单.md](docs/不足与调试清单.md)。最要紧的三件：
> 真模型链路未验证、长协议会撑爆上下文（需分批）、姓名脱敏缺失。

- 姓名脱敏尚未接 NER（当前为正则 + 词表），已在伦理清单中登记为待办。
- 39 类的 `necessary_personal_info` 已按官方原文核验（2026-12-01）；`necessary_permissions`
  权限映射是团队工程判断，需持续复核。
- 报告不构成法律意见（页面已标注适用范围声明）。

## 路线图（对齐开题排期）

- [ ] 9–10 周：法规库补全 39 类；真模型下跑通审查与引文核验
- [ ] 11–12 周：报告联动原文高亮；压力测试后内测（5–10 名学生）
- [ ] 13 周：开放网页、代码开源、3 分钟演示视频
- [ ] 14–16 周：按误报与试用反馈迭代规则与界面
