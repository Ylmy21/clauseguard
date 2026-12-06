// 安全约定：协议文本是不可信输入，一律用 textContent 渲染，杜绝 XSS。
const $ = (id) => document.getElementById(id);
const LABEL = { suspected_overreach: "疑似越权", optional: "可选", necessary: "必要" };
const ORDER = ["suspected_overreach", "optional", "necessary"];
let mode = "text";

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
  ["text", "url", "image"].forEach((m) => $("box-" + m).style.display = m === mode ? "" : "none");
}));

(async function loadCategories() {
  try {
    const cats = await (await fetch("/api/categories")).json();
    $("category").replaceChildren(...cats.map((c) => new Option(c, c)));
  } catch (e) {
    setStatus("类别加载失败：" + e, true);
  }
})();

function setStatus(msg, err) {
  $("status").textContent = msg || "";
  $("status").className = "status" + (err ? " err" : "");
}

// 匿名统计 ID：随机生成存 localStorage，不含任何个人数据（服务端只存当日哈希）
function ensureCid() {
  let cid = localStorage.getItem("clauseguard_cid");
  if (!cid) {
    cid = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2)) + "-" + Date.now();
    localStorage.setItem("clauseguard_cid", cid);
  }
  return cid;
}

$("go").addEventListener("click", async () => {
  const body = { mode, app_category: $("category").value, app_name: $("appname").value.trim(), client_id: ensureCid() };
  if (mode === "text") body.text = $("text").value;
  if (mode === "url") body.url = $("url").value.trim();
  if (mode === "image") {
    const f = $("file").files[0];
    if (!f) return setStatus("请先选择截图文件", true);
    if (f.size > 10 * 1024 * 1024) return setStatus("截图超过 10MB，请压缩后重试", true);
    body.image_base64 = (await fileToBase64(f)).split(",")[1];
  }
  $("go").disabled = true;
  setStatus("审查中……（本地模型首次加载可能较慢）");
  try {
    const resp = await fetch("/api/review", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const d = await resp.json().catch(() => ({}));
      throw (d.detail && (d.detail.hint || d.detail.message)) || ("HTTP " + resp.status);
    }
    render(await resp.json());
    setStatus("");
  } catch (e) {
    setStatus(String(e), true);
  } finally {
    $("go").disabled = false;
  }
});

function fileToBase64(file) {
  return new Promise((ok, no) => {
    const r = new FileReader();
    r.onload = () => ok(r.result);
    r.onerror = no;
    r.readAsDataURL(file);
  });
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

async function postFeedback(payload, btn) {
  try {
    const resp = await fetch("/api/feedback", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) throw "HTTP " + resp.status;
    if (btn) { btn.textContent = "已提交 ✓"; btn.disabled = true; }
  } catch (e) {
    if (btn) btn.textContent = "提交失败，稍后再试";
  }
}

$("feedback-send").addEventListener("click", () => {
  const t = $("feedback-text").value.trim();
  if (!t) return;
  postFeedback({ kind: "comment", comment: t }).then(() => {
    $("feedback-text").value = "";
    $("feedback-status").textContent = "已收到，感谢！";
  });
});

function permCard(f) {
  const card = el("div", "finding " + f.classification);
  const head = el("div");
  head.append(el("span", "badge " + f.classification, LABEL[f.classification]));
  head.append(el("span", "perm", f.permission));
  card.append(head);
  card.append(el("blockquote", null, `“${f.quote}”`));
  card.append(el("div", "sid", `出处：切片 ${f.slice_id}`));
  card.append(el("div", "", "解释：" + f.explanation));
  if (f.consequence) card.append(el("div", "", "可能后果：" + f.consequence));
  const steps = el("div", "steps");
  if (f.ios_steps) steps.append(el("div", "", "iOS：" + f.ios_steps));
  if (f.android_steps) steps.append(el("div", "", "Android：" + f.android_steps));
  if (steps.childNodes.length) card.append(steps);
  card.append(flagBtn(f));
  return card;
}

function riskCard(f) {
  const card = el("div", "finding risk_clause");
  const head = el("div");
  head.append(el("span", "badge risk_clause", "风险条款"));
  head.append(el("span", "perm", f.clause_type));
  card.append(head);
  card.append(el("blockquote", null, `“${f.quote}”`));
  card.append(el("div", "sid", `出处：切片 ${f.slice_id}`));
  card.append(el("div", "", "含义：" + f.explanation));
  if (f.advice) card.append(el("div", "", "建议：" + f.advice));
  if (f.law_refs && f.law_refs.length) card.append(el("div", "law", "法规依据：" + f.law_refs.join("；")));
  card.append(flagBtn(f));
  return card;
}

function flagBtn(f) {
  const btn = el("button", "flag", "⚠ 上报误报");
  btn.addEventListener("click", () => postFeedback({
    kind: "misreport",
    slice_id: f.slice_id,
    quote: (f.quote || "").slice(0, 500),
    permission: f.permission || f.clause_type,
  }, btn));
  return btn;
}

// 归一化（去空白）后在原文切片里高亮引文位置
function renderMarked(container, text, quotes) {
  const norm = (s) => s.replace(/\s+/g, "");
  const nText = norm(text);
  const ranges = [];
  for (const q of quotes) {
    const nq = norm(q);
    const i = nText.indexOf(nq);
    if (i < 0 || !nq) continue;
    const target = i + nq.length - 1; // 归一化末字符索引
    let ni = -1, s = -1, e = -1;
    for (let j = 0; j < text.length; j++) {
      if (!/\s/.test(text[j])) ni++;
      if (s < 0 && ni >= i) s = j;
      if (ni >= target) { e = j + 1; break; }
    }
    if (s >= 0 && e > s) ranges.push([s, e]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  let pos = 0;
  for (const [a, b] of ranges) {
    if (a < pos) continue;
    container.append(text.slice(pos, a));
    const m = document.createElement("mark");
    m.textContent = text.slice(a, b);
    container.append(m);
    pos = b;
  }
  container.append(text.slice(pos));
}

function render(rep) {
  const perms = rep.findings.filter((f) => f.kind === "permission");
  const risks = rep.findings.filter((f) => f.kind === "risk_clause");
  const counts = { suspected_overreach: 0, optional: 0, necessary: 0 };
  perms.forEach((f) => counts[f.classification] !== undefined && counts[f.classification]++);

  const chips = $("chips");
  chips.replaceChildren(
    el("span", "chip r", `疑似越权 ${counts.suspected_overreach}`),
    el("span", "chip a", `可选 ${counts.optional}`),
    el("span", "chip g", `必要 ${counts.necessary}`),
    el("span", "chip p", `风险条款 ${risks.length}`),
    el("span", "chip n", rep.blocked_count ? `拦截未展示 ${rep.blocked_count} 条（引文无法核验）` : "引文全部核验通过"),
    el("span", "chip n", `耗时 ${(rep.elapsed_ms / 1000).toFixed(1)}s`),
  );
  $("summary").textContent = rep.summary;

  const fs = $("findings");
  fs.replaceChildren();
  const sorted = [...perms].sort((a, b) => ORDER.indexOf(a.classification) - ORDER.indexOf(b.classification));
  if (!sorted.length) fs.append(el("p", "", "未命中权限相关条款。可尝试换个类别，或确认文本是否完整。"));
  sorted.forEach((f) => fs.append(permCard(f)));

  const rf = $("riskfindings");
  rf.replaceChildren();
  $("risk-title").style.display = risks.length ? "" : "none";
  risks.forEach((f) => rf.append(riskCard(f)));

  const quotesBySlice = {};
  rep.findings.forEach((f) => {
    (quotesBySlice[f.slice_id] = quotesBySlice[f.slice_id] || []).push(f.quote);
  });
  const ss = $("slices");
  ss.replaceChildren();
  rep.slices.forEach((s) => {
    const row = el("div", "slice");
    row.append(el("span", "sid", s.slice_id + "　"));
    const span = el("span");
    renderMarked(span, s.text, quotesBySlice[s.slice_id] || []);
    row.append(span);
    ss.append(row);
  });

  const dr = $("drafts");
  dr.querySelectorAll(".draftbox").forEach((n) => n.remove());
  const titles = { withdraw: "撤回同意申请", delete: "删除个人信息申请" };
  Object.entries(rep.drafts || {}).forEach(([k, v]) => {
    const box = el("div", "draftbox");
    box.append(el("label", "", titles[k] || k));
    const ta = el("textarea", "draft", v);
    const btn = el("button", "copy", "复制草稿");
    btn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(ta.value);
      btn.textContent = "已复制";
      setTimeout(() => (btn.textContent = "复制草稿"), 1500);
    });
    box.append(ta, btn);
    dr.append(box);
  });

  $("privacy").textContent = rep.privacy_note;
  $("report-card").style.display = "";
  $("report-card").scrollIntoView({ behavior: "smooth" });
}
