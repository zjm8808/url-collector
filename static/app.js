// 网址批量采集工具 - 前端逻辑
let collectedRows = []; // 全局结果，供导出使用

const $ = (id) => document.getElementById(id);

function parseKeywords(raw) {
  // 支持换行、逗号、空格、顿号分隔
  return raw
    .split(/[\n,，、;；\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setStatus(text, isErr = false) {
  const el = $("status");
  el.textContent = text;
  el.classList.toggle("err", isErr);
}

function renderTable(items) {
  const tbody = $("resultBody");
  tbody.innerHTML = "";
  if (collectedRows.length === 0) {
    tbody.innerHTML = '<tr class="empty"><td colspan="6">暂无结果，输入关键词后点击「开始采集」</td></tr>';
    return;
  }
  collectedRows.forEach((row, i) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${i + 1}</td>
      <td>${escapeHtml(row.keyword)}</td>
      <td>${escapeHtml(row.title)}</td>
      <td class="url"><a href="${escapeHtml(row.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(row.url)}</a></td>
      <td class="desc">${escapeHtml(row.description)}</td>
      <td><span class="tag">${escapeHtml(row.source)}</span></td>`;
    tbody.appendChild(tr);
  });
}

async function collect() {
  const keywords = parseKeywords($("keywords").value);
  if (keywords.length === 0) {
    setStatus("请先输入关键词", true);
    return;
  }

  const payload = {
    keywords,
    max_results: parseInt($("maxResults").value, 10) || 20,
    provider: $("provider").value,
    delay: parseFloat($("delay").value) || 0,
  };

  const btn = $("btnCollect");
  btn.disabled = true;
  setStatus(`正在采集 ${keywords.length} 个关键词，请稍候…`);

  try {
    const resp = await fetch("/api/collect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "请求失败");

    collectedRows = [];
    let failed = 0;
    for (const group of data.items) {
      if (!group.ok) {
        failed += 1;
        setStatus(`关键词「${group.keyword}」采集失败：${group.error}`, true);
      }
      for (const r of group.results) {
        collectedRows.push({ keyword: group.keyword, ...r });
      }
    }
    renderTable();
    $("summary").textContent = `共 ${data.total} 条结果` + (failed ? `，${failed} 个关键词失败` : "");
    $("btnExport").disabled = collectedRows.length === 0;
    setStatus(failed ? "部分关键词采集失败，请查看提示" : "采集完成");
  } catch (err) {
    setStatus("采集失败：" + err.message, true);
  } finally {
    btn.disabled = false;
  }
}

function exportCsv() {
  if (collectedRows.length === 0) return;
  const headers = ["序号", "关键词", "标题", "网址", "摘要", "来源"];
  const lines = [headers.join(",")];

  collectedRows.forEach((row, i) => {
    const cells = [i + 1, row.keyword, row.title, row.url, row.description, row.source];
    // CSV 字段转义：包裹双引号，内部双引号转义
    lines.push(
      cells.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")
    );
  });

  // 加 BOM，保证 Excel 打开中文不乱码
  const blob = new Blob(["\uFEFF" + lines.join("\n")], {
    type: "text/csv;charset=utf-8;",
  });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  a.download = `网址采集_${stamp}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function clearAll() {
  collectedRows = [];
  renderTable();
  $("summary").textContent = "";
  $("btnExport").disabled = true;
  setStatus("");
}

$("btnCollect").addEventListener("click", collect);
$("btnExport").addEventListener("click", exportCsv);
$("btnClear").addEventListener("click", clearAll);
