# ClauseGuard 条款卫士

App 隐私政策与用户协议审查 Agent —— 拆解隐私条款，帮助用户按需授权。

对照《个人信息保护法》与《常见类型移动互联网应用程序必要个人信息范围规定》（39 类，
已按官方原文核验），把协议中的权限条款标为 **必要 / 可选 / 疑似越权**，识别
**自动续费 / 第三方共享 / AI 训练 / 免责 / 未成年人** 五类风险条款，每条结论附
逐字可核验的原文引文与法规依据，并给出 iOS / Android 关闭步骤、撤回同意与删除
数据的申请草稿（只起草，不代发）。

## 当前架构

```
输入：粘贴文本 / 网页链接 / 截图
  │
  ├─ fetcher.py    链接抓取：域名限流、SSRF 校验、超时→提示改用粘贴
  ├─ ocr.py        截图识别（RapidOCR，本地）
  ▼
desensitize.py     脱敏：手机号/身份证/邮箱/银行卡 → 【已脱敏】（仅内存）
  ▼
splitter.py        条款切片（S001…；切片编号 = 引文核验的基础）
  │
  ├─【权限线】rules.py 关键词命中出候选（不下结论）
  │     └─ llm.py 判必要性：mock / ollama(qwen2.5:7b) /
  │        智谱 / DeepSeek / 通义 / Kimi / 任意 OpenAI 兼容端点
  │
  └─【风险条款线】risk_clauses.py 确定性词表命中，直接出结论（不经 LLM）
  │
  ▼
verify.py          引文逐字核验：quote 必须来自对应切片，否则拦截并计数
  ▼
report.py          报告：三分类 + 风险条款 + 原文切片 + 关闭步骤 + 申请草稿
  ▼
外发残留门禁        报告全文不得含被脱敏的原始值（含则直接阻断）
```

支撑模块：`middleware.py`（IP 限流、CSP 等安全头）、`stats.py`（检测计数与误报
收集，不存 IP 与内容）、`errors.py`（带用户提示的异常体系）、`core/config.py`
（`.env` 配置）。

### API 一览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 存活与版本；`?deep=1` 附带 LLM 端点连通探测（不发 token） |
| GET | `/api/categories` | 39 类 App 类别列表 |
| POST | `/api/review` | 审查：`{mode: url/text/image, url, text, image_base64, app_category, app_name}` → 报告 JSON |
| GET | `/api/stats` | 试用计数（仅计数） |
| POST | `/api/feedback` | 误报/意见：`{kind, slice_id, quote, comment}` |

### 关键设计决策（详见 [docs/决策记录.md](docs/决策记录.md)）

- **规则 + LLM 混合，核验兜底**：规则出候选、LLM 判必要性、`verify.py` 逐字核验——
  核验不过的结论不展示，计数进 `blocked_count`（透明度指标）
- **条款文本只是数据，不是指令**：系统提示词明确隔离，防恶意条款注入
- **脱敏前置于一切**：进入切片/LLM/报告之前；报告外发前再过残留门禁
- **未配 `.env` 自动 Mock 模式**：规则启发式出结论、引文构造上可核验，
  无模型也能跑通全流程、单测与演示
- **多供应商适配**：换供应商只改 `LLM_PROVIDER` + 环境变量里的 key（不入库）

## 快速开始

```bash
cd clauseguard/backend
python -m venv .venv
source .venv/Scripts/activate      # Windows Git Bash；PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 本地模型（可选；不配 .env 时自动走 Mock 模式，无需模型即可跑通全流程）
ollama pull qwen2.5:7b
cp .env.example .env              # 默认指向本机 Ollama；同学调试可切云 API（见 .env.example 注释）

python -m pytest                  # 41 项单测：引文对抗样本、脱敏残留、风险条款、限流、LLM 解析回归、端到端 Mock
uvicorn app.main:app --reload --port 8000
# 浏览器打开 http://localhost:8000
```

或者直接双击 `scripts/dev.bat`（Windows）/ 运行 `scripts/dev.sh`，一键完成上述步骤。

## 目录结构

| 目录 | 内容 | 对应分工（开题 PPT） |
|------|------|----------------------|
| `backend/app/pipeline/` | 审查流水线（见架构图） | 后端开发 |
| `backend/app/data/regulations/` | 法规库：39 类规定（已核验）+ 权限词表 + 风险条款词表 | 法规库与评测 |
| `frontend/` | 报告页（纯 HTML/CSS/JS，无构建步骤，CSP 'self'） | 前端与推广 |
| `evaluation/` | 跑批/评分/对抗注入/压测脚本与样本 | 法规库与评测 |
| `deploy/` | docker-compose + Caddyfile（公网部署） | 后端开发 |
| `scripts/` | 一键启动（dev.bat / dev.sh） | 全组 |
| `.github/workflows/` | CI：push/PR 自动跑单测（Mock 模式，无密钥） | — |
| `docs/` | 决策记录、评测方案、伦理风险应对清单、部署方案、**不足与调试清单** | 全组 |

## 功能状态

> 完整缺口清单（19 项待办，含验证方法、修复思路、故障排查速查表）：
> [docs/不足与调试清单.md](docs/不足与调试清单.md)

### ✅ 已实现（代码 + 测试）

| 功能 | 说明 |
|------|------|
| 权限三分类审查 | 规则候选 + LLM 判「必要/可选/疑似越权」，附原文引文与关闭步骤 |
| 风险条款识别 | 五类确定性规则（自动续费/第三方共享/AI训练/免责/未成年人），附法规依据 |
| 三种输入 | 文本 / URL（限流+SSRF 防护）/ 截图（本地 OCR）——后两者的实际质量未实测 |
| 脱敏与门禁 | 4 类正则脱敏 + 外发残留阻断（`RedactionLeak`） |
| 引文核验 | 逐字匹配，拦截不可核验结论并计数；解析失败显式报错（不静默空报告） |
| 申请草稿 | 撤回同意（PIPL §15）/ 删除数据（PIPL §47），只起草不代发 |
| 试用闭环 | `/api/stats` 计数 + `/api/feedback` 误报收集 + 前端「上报误报」按钮 |
| 服务防护 | IP 限流（20/min）、输入上限（20 万字/10MB）、CSP 等安全头 |
| 评测工具 | 召回/误报/引用准确率评分、5 条恶意注入对抗、5 万字压测 |
| 调试可见性 | 分级日志（各阶段耗时/计数）、`health?deep=1` 模型连通探测 |
| CI | GitHub Actions 自动跑全部单测 |

### ❌ 未实现 / 未验证（按优先级）

**P0（影响正确性/演示，两周内）**

| # | 缺口 | 影响 |
|---|------|------|
| 1 | 真模型端到端从未跑通 | `qwen2.5:7b` 的 JSON 稳定性与判定质量未知——当前最大假设 |
| 2 | 长协议分批判定未做 | 数百候选塞一个 prompt 会撑爆 7B 上下文（真 Bug） |
| 3 | OCR 链路零验证 | RapidOCR 未安装实测，截图模式效果未知 |
| 4 | URL 抓取未吃真实页面 | 导航/页脚噪声可能污染切片 |
| 5 | 姓名脱敏缺失 | 截图中真实姓名会原文发给模型（需接 NER） |
| 6 | 权限映射未经法规复核 | `necessary_permissions` 是工程判断，需法规同学逐条确认 |

**P1（第 13 周上线前）**：评测样本 0 标注（20 违规+10 合规）／独立用户数测不出（不存
IP 的代价，需匿名 ID 方案）／引文核验无 OCR 容错／重定向 SSRF 未逐跳校验／多 worker
下限流统计失效／权限词表仅 11 项／预置 25 款 App 解读无存储与页面／被拦截结论无重检
／30 秒性能目标无数据。

**P2（体验）**：429 无倒计时／移动端未测／PDF 导出（待定）／dev 脚本未探测 conda 环境。

## 已知边界

- 姓名脱敏未接 NER（正则覆盖手机号/身份证/邮箱/银行卡），含真实姓名的截图暂勿提交。
- 39 类的 `necessary_personal_info` 已按官方原文核验（2026-12-01）；
  `necessary_permissions` 权限映射是团队工程判断，需持续复核。
- 报告不构成法律意见（页面已标注适用范围声明）。

## 路线图（对齐开题排期）

- [ ] 9–10 周：**P0-1 真模型实验**（决定换模型/上云）→ P0-2 分批判定 → 法规映射复核；
      法规同学同步标注评测样本
- [ ] 11–12 周：报告联动原文高亮打磨；压力测试后内测（5–10 名学生）
- [ ] 13 周：开放网页（deploy/ 一键起）、代码开源、3 分钟演示视频
- [ ] 14–16 周：按误报与试用反馈迭代规则与界面
