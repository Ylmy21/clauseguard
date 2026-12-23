// 安全约定：协议文本是不可信输入，一律用 textContent 渲染，杜绝 XSS。
const $ = (id) => document.getElementById(id);
const LABEL = { suspected_overreach: "疑似越权", optional: "可选", necessary: "必要" };
const ORDER = ["suspected_overreach", "optional", "necessary"];
let mode = "text";

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
  ["text", "url", "image"].forEach((m) =>
    $("box-" + m).classList.toggle("active", m === mode));
}));

(async function loadCategories() {
  try {
    const cats = await (await fetch("/api/categories")).json();
    $("category").replaceChildren(...cats.map((c) => new Option(c, c)));
  } catch (e) {
    setStatus("类别加载失败：" + e, true);
  }
})();

// 内测成效面板：实时使用数据（透明化展示，也是答辩的成效数字）
(async function loadStats() {
  try {
    const s = await (await fetch("/api/stats")).json();
    if (!s || !s.total_reviews) return;
    const bar = $("stats-bar");
    const items = [
      el("span", "chip n", "📊 内测数据（实时）"),
      el("span", "chip n", `${s.total_reviews} 次审查`),
      el("span", "chip g", `${s.total_uv || 0} 位独立用户`),
      el("span", "chip r", `拦截未核验结论 ${s.total_blocked || 0} 条`),
      el("span", "chip a", `自动脱敏 ${s.total_masked || 0} 处敏感信息`),
    ];
    const cats = Object.entries(s.categories || {}).sort((a, b) => b[1] - a[1]).slice(0, 5);
    if (cats.length) {
      items.push(el("span", "chip p",
        "热门类别：" + cats.map(([c, n]) => `${c} ${n}`).join(" · ")));
    }
    bar.replaceChildren(...items);
    bar.classList.remove("hidden");
  } catch (e) { /* 面板失败不影响主功能 */ }
})();

function setStatus(msg, err, busy) {
  const el = $("status");
  el.replaceChildren();
  if (busy) {
    const s = document.createElement("span");
    s.className = "spinner";
    el.append(s);
  }
  el.append(document.createTextNode(msg || ""));
  el.className = "status" + (err ? " err" : "");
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
    body.image_base64 = await croppedBase64(f);
  }
  $("go").disabled = true;
  setStatus("审查中……", false, true);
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

// ---------- 截图裁剪（只提交协议区域，其他窗口不进管线） ----------
let cropRect = null; // {x,y,w,h} 相对图片的百分比

function loadImage(src) {
  return new Promise((ok, no) => {
    const img = new Image();
    img.onload = () => ok(img);
    img.onerror = no;
    img.src = src;
  });
}

async function croppedBase64(file) {
  const img = await loadImage(URL.createObjectURL(file));
  if (!cropRect || cropRect.w < 0.02 || cropRect.h < 0.02) {
    return (await fileToBase64(file)).split(",")[1]; // 未框选：整图
  }
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(img.naturalWidth * cropRect.w));
  c.height = Math.max(1, Math.round(img.naturalHeight * cropRect.h));
  c.getContext("2d").drawImage(
    img,
    Math.round(img.naturalWidth * cropRect.x), Math.round(img.naturalHeight * cropRect.y),
    c.width, c.height,
    0, 0, c.width, c.height,
  );
  return c.toDataURL("image/png").split(",")[1];
}

(function initCropper() {
  const file = $("file"), stage = $("crop-stage"), img = $("crop-img"), cv = $("crop-canvas");
  if (!file || !stage) return;
  let previewUrl = null;

  function fitCanvas() {
    const r = img.getBoundingClientRect(); // 布局稳定后量尺寸，canvas 与图严格对齐
    if (r.width > 0 && r.height > 0) {
      cv.width = Math.round(r.width);
      cv.height = Math.round(r.height);
    }
  }

  file.addEventListener("change", async () => {
    const f = file.files[0];
    if (!f) { $("crop-wrap").classList.remove("show"); cropRect = null; return; }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(f);
    img.onload = null;
    img.src = previewUrl;
    try {
      await img.decode(); // 等图片真正解码完成，再谈布局
    } catch (e) {
      setStatus("该图片格式无法预览（请另存为 PNG/JPG 后重试）", true);
      $("crop-wrap").classList.add("hidden");
      cropRect = null;
      return;
    }
    $("crop-wrap").classList.add("show");
    await new Promise((r) => requestAnimationFrame(r)); // 等容器显示后的布局
    fitCanvas();
    cropRect = null;
    drawCrop();
  });
  let drag = null;
  function drawCrop() {
    const ctx = cv.getContext("2d");
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (!cropRect) return;
    ctx.fillStyle = "rgba(0,0,0,0.45)";
    ctx.fillRect(0, 0, cv.width, cv.height);
    const x = cropRect.x * cv.width, y = cropRect.y * cv.height;
    const w = cropRect.w * cv.width, h = cropRect.h * cv.height;
    ctx.clearRect(x, y, w, h);
    ctx.strokeStyle = "#1f6feb";
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(x, y, w, h);
  }
  function pct(e) {
    const r = cv.getBoundingClientRect();
    return {
      x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
      y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
    };
  }
  cv.addEventListener("pointerdown", (e) => {
    cv.setPointerCapture(e.pointerId);
    drag = pct(e);
    cropRect = { x: drag.x, y: drag.y, w: 0, h: 0 };
    e.preventDefault();
  });
  cv.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const p = pct(e);
    cropRect = {
      x: Math.min(drag.x, p.x), y: Math.min(drag.y, p.y),
      w: Math.abs(p.x - drag.x), h: Math.abs(p.y - drag.y),
    };
    drawCrop();
  });
  cv.addEventListener("pointerup", () => { drag = null; });
  cv.addEventListener("dblclick", () => { cropRect = null; drawCrop(); });
  window.addEventListener("resize", () => {
    if ($("crop-wrap").classList.contains("show")) {
      fitCanvas();
      drawCrop();
    }
  });
})();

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

// 「查看原文」：展开切片区、滚动定位、闪烁高亮（开题承诺：三类权限均可点回原文）
function viewSource(sliceId) {
  const details = document.querySelector("#report-card details");
  const box = document.querySelector("#slices");
  if (!box) return;
  if (details) details.open = true;
  const target = box.querySelector(`[data-sid="${sliceId}"]`);
  if (!target) return;
  target.scrollIntoView({ behavior: "smooth", block: "center" });
  target.classList.remove("flash");
  void target.offsetWidth; // 重启动画
  target.classList.add("flash");
}

function actionsRow(f) {
  const row = el("div", "actions");
  const view = el("button", "copy", "查看原文");
  view.addEventListener("click", () => viewSource(f.slice_id));
  const flag = el("button", "flag", "⚠ 上报误报");
  flag.addEventListener("click", () => postFeedback({
    kind: "misreport",
    slice_id: f.slice_id,
    quote: (f.quote || "").slice(0, 500),
    permission: f.permission || f.clause_type,
  }, flag));
  row.append(view, flag);
  return row;
}

function sourceLine(f) {
  const line = el("div", "sid");
  line.append(document.createTextNode(`出处：切片 ${f.slice_id}　`));
  line.append(el("span", "verified", "✓ 引文已逐字核验"));
  return line;
}

function permCard(f) {
  const card = el("div", "finding " + f.classification);
  const head = el("div");
  head.append(el("span", "badge " + f.classification, LABEL[f.classification]));
  head.append(el("span", "perm", f.permission));
  card.append(head);
  card.append(el("blockquote", null, `“${f.quote}”`));
  card.append(sourceLine(f));
  card.append(el("div", "", "解释：" + f.explanation));
  if (f.consequence) card.append(el("div", "", "可能后果：" + f.consequence));
  const steps = el("div", "steps");
  if (f.ios_steps) steps.append(el("div", "", "iOS：" + f.ios_steps));
  if (f.android_steps) steps.append(el("div", "", "Android：" + f.android_steps));
  if (steps.childNodes.length) {
    steps.append(el("div", "sid", "（步骤可能随系统版本变化，以实际设置为准）"));
    card.append(steps);
  }
  card.append(actionsRow(f));
  return card;
}

function riskCard(f) {
  const card = el("div", "finding risk_clause");
  const head = el("div");
  head.append(el("span", "badge risk_clause", "风险条款"));
  head.append(el("span", "perm", f.clause_type));
  card.append(head);
  card.append(el("blockquote", null, `“${f.quote}”`));
  card.append(sourceLine(f));
  card.append(el("div", "", "含义：" + f.explanation));
  if (f.advice) card.append(el("div", "", "建议：" + f.advice));
  if (f.law_refs && f.law_refs.length) card.append(el("div", "law", "法规依据：" + f.law_refs.join("；")));
  card.append(actionsRow(f));
  return card;
}

// 归一化（去空白）后在原文切片里高亮引文位置 + 权限关键词加粗
function renderMarked(container, text, quotes, boldWords) {
  const norm = (s) => s.replace(/\s+/g, "");
  const nText = norm(text);
  const ranges = []; // [start, end, isQuote]
  for (const q of quotes) {
    const nq = norm(q);
    const i = nText.indexOf(nq);
    if (i < 0 || !nq) continue;
    const target = i + nq.length - 1;
    let ni = -1, s = -1, e = -1;
    for (let j = 0; j < text.length; j++) {
      if (!/\s/.test(text[j])) ni++;
      if (s < 0 && ni >= i) s = j;
      if (ni >= target) { e = j + 1; break; }
    }
    if (s >= 0 && e > s) ranges.push([s, e, true]);
  }
  for (const w of boldWords || []) {
    if (!w) continue;
    let from = 0;
    for (;;) {
      const a = text.indexOf(w, from);
      if (a < 0) break;
      ranges.push([a, a + w.length, false]);
      from = a + w.length;
    }
  }
  ranges.sort((a, b) => a[0] - b[0] || (b[2] ? 1 : 0) - (a[2] ? 1 : 0));
  let pos = 0;
  for (const r of ranges) {
    const [a, b, isQuote] = r;
    if (a < pos) continue; // 重叠区间：先到者（引文优先）胜
    container.append(text.slice(pos, a));
    const node = isQuote ? document.createElement("mark") : document.createElement("b");
    node.textContent = text.slice(a, b);
    container.append(node);
    pos = b;
  }
  container.append(text.slice(pos));
}

function render(rep) {
  if (rep.category_hint) {
    $("category-hint").textContent = "⚠ " + rep.category_hint;
    $("category-hint").classList.remove("hidden");
  } else {
    $("category-hint").classList.add("hidden");
  }
  if (rep.ocr_preview) { // 所见即所审：回显系统识别的区域
    $("ocr-preview").src = rep.ocr_preview;
    $("ocr-preview-box").classList.remove("hidden");
  } else {
    $("ocr-preview-box").classList.add("hidden");
  }
  const perms = rep.findings.filter((f) => f.kind === "permission");
  const risks = rep.findings.filter((f) => f.kind === "risk_clause");
  const counts = { suspected_overreach: 0, optional: 0, necessary: 0 };
  perms.forEach((f) => counts[f.classification] !== undefined && counts[f.classification]++);

  const chips = $("chips");
  const chipList = [
    el("span", "chip r", `疑似越权 ${counts.suspected_overreach}`),
    el("span", "chip a", `可选 ${counts.optional}`),
    el("span", "chip g", `必要 ${counts.necessary}`),
    el("span", "chip p", `风险条款 ${risks.length}`),
    rep.masked_count ? el("span", "chip g", `已自动脱敏 ${rep.masked_count} 处`) : null,
    el("span", "chip n", rep.blocked_count ? `拦截未展示 ${rep.blocked_count} 条（引文无法核验）` : "引文全部核验通过"),
    rep.engine ? el("span", "chip n", `判定引擎：${rep.engine}`) : null,
    el("span", "chip n", `耗时 ${(rep.elapsed_ms / 1000).toFixed(1)}s`),
  ].filter(Boolean);
  chips.replaceChildren(...chipList);
  $("summary").textContent = rep.summary;

  const fs = $("findings");
  fs.replaceChildren();
  const sorted = [...perms].sort((a, b) => ORDER.indexOf(a.classification) - ORDER.indexOf(b.classification));
  if (!sorted.length) fs.append(el("p", "", "未命中权限相关条款。可尝试换个类别，或确认文本是否完整。"));
  sorted.forEach((f) => fs.append(permCard(f)));

  const rf = $("riskfindings");
  rf.replaceChildren();
  $("risk-title").classList.toggle("hidden", !risks.length);
  risks.forEach((f) => rf.append(riskCard(f)));

  const quotesBySlice = {};
  rep.findings.forEach((f) => {
    (quotesBySlice[f.slice_id] = quotesBySlice[f.slice_id] || []).push(f.quote);
  });
  const ss = $("slices");
  ss.replaceChildren();
  rep.slices.forEach((s) => {
    const row = el("div", "slice");
    row.dataset.sid = s.slice_id;
    const head = el("div", "sid", (s.context ? s.context + "　·　" : "") + s.slice_id);
    row.append(head);
    const span = el("span");
    renderMarked(span, s.text, quotesBySlice[s.slice_id] || [], rep.highlight_keywords);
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
  $("report-card").classList.remove("hidden");
  $("report-card").scrollIntoView({ behavior: "smooth" });
}
