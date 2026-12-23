// 管理面板：口令存 sessionStorage（仅本机浏览器），请求带 X-Admin-Token。
const $ = (id) => document.getElementById(id);

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

async function load() {
  const token = $("token").value.trim() || sessionStorage.getItem("cg_admin") || "";
  if (!token) { $("msg").textContent = "请输入口令"; return; }
  sessionStorage.setItem("cg_admin", token);
  $("msg").textContent = "加载中…";
  try {
    const resp = await fetch("/api/admin/overview", { headers: { "X-Admin-Token": token } });
    if (resp.status === 403) { $("msg").textContent = "口令错误（或服务端未配置 ADMIN_TOKEN）"; return; }
    if (!resp.ok) throw "HTTP " + resp.status;
    render(await resp.json());
    $("msg").textContent = "";
  } catch (e) {
    $("msg").textContent = "加载失败：" + e;
  }
}

$("load").addEventListener("click", load);
$("token").addEventListener("keydown", (e) => { if (e.key === "Enter") load(); });

function fmtTime(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleDateString("zh-CN") + " " + d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function render(d) {
  const s = d.stats;
  $("login-card").style.display = "none";
  $("data-card").style.display = "";
  $("chips").replaceChildren(
    el("span", "chip n", `总审查 ${s.total_reviews} 次`),
    el("span", "chip g", `独立用户 ${s.total_uv} 位（按日哈希累计）`),
    el("span", "chip a", `结论 ${s.total_findings} 条`),
    el("span", "chip r", `拦截未核验 ${s.total_blocked} 条`),
    el("span", "chip a", `脱敏 ${s.total_masked || 0} 处`),
    el("span", "chip n", `首次使用 ${fmtTime(s.first_at)}`),
  );

  const maxR = Math.max(1, ...d.daily_trend.map((t) => t.reviews));
  const trend = $("trend");
  trend.replaceChildren();
  d.daily_trend.forEach((t) => {
    const row = el("div", "trow");
    row.append(el("span", "tdate", t.date));
    const bar = el("div", "tbar");
    bar.style.width = Math.max(4, Math.round((t.reviews / maxR) * 100)) + "%";
    bar.textContent = "　";
    row.append(bar);
    row.append(el("span", "tnum", `${t.reviews} 次 · ${t.uv} 人`));
    trend.append(row);
  });

  const cats = $("cats");
  cats.replaceChildren();
  const entries = Object.entries(s.categories || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) cats.append(el("p", "sid", "暂无类别数据（新字段自启用后累计）"));
  else entries.forEach(([c, n]) => cats.append(el("span", "chip p", `${c} ${n}`)));

  const fb = $("feedback-list");
  fb.replaceChildren();
  if (!d.feedback.length) fb.append(el("p", "sid", "暂无反馈"));
  d.feedback.forEach((f) => {
    const row = el("div", "finding optional");
    const head = el("div");
    head.append(el("span", "badge optional", f.kind === "misreport" ? "误报上报" : "意见反馈"));
    head.append(el("span", "perm", f.permission || f.comment?.slice(0, 20) || ""));
    row.append(head);
    if (f.comment) row.append(el("div", "", "内容：" + f.comment));
    if (f.quote) row.append(el("blockquote", null, "“" + f.quote + "”"));
    row.append(el("div", "sid", fmtTime(f.ts) + (f.slice_id ? " · 切片 " + f.slice_id : "")));
    fb.append(row);
  });

  const cap = d.captures || {};
  $("captures").textContent = cap.total_rows
    ? `已留存 ${cap.total_rows} 条审查样本（${cap.total_kb} KB，按天：` +
      Object.entries(cap.days).map(([d2, n]) => `${d2} ${n}`).join("、") + "）"
    : "无留存（EVAL_CAPTURE 未开启或尚无数据）";
  $("refreshed").textContent = "刷新时间：" + fmtTime(d.generated_at) + "（重新加载获取最新）";
}
