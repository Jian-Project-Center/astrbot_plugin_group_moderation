const bridge = window.AstrBotPluginView;
const toastEl = document.getElementById("toast");

let state = {
  detail: { global_words: [], group_words: [], words: [], global_count: 0, group_count: 0, count: 0 },
  presets: [],
};

function applyTheme(ctx) {
  document.documentElement.dataset.theme = ctx && ctx.isDark ? "dark" : "light";
}

function toast(msg, err = false) {
  toastEl.textContent = msg;
  toastEl.classList.toggle("err", !!err);
  toastEl.classList.add("show");
  clearTimeout(toastEl._t);
  toastEl._t = setTimeout(() => toastEl.classList.remove("show"), 2800);
}

function scopeMode() {
  const el = document.querySelector('input[name="scope"]:checked');
  return el ? el.value : "global";
}

function currentGroupId() {
  if (scopeMode() !== "group") return null;
  const gid = document.getElementById("group-id").value.trim();
  return gid || null;
}

function writeGroupId() {
  return currentGroupId();
}

function syncScopeUi() {
  const group = scopeMode() === "group";
  const input = document.getElementById("group-id");
  input.disabled = !group;
  document.getElementById("scope-meta").textContent = group
    ? "写入指定群的 sensitive_words.txt；列表默认只看群级词（可切换合并）。"
    : "写入插件全局 sensitive_words.txt；所有群默认都会命中。";
}

async function loadPresets() {
  const data = await bridge.apiGet("words/presets");
  state.presets = data.items || [];
  const box = document.getElementById("preset-box");
  box.innerHTML = state.presets
    .map(
      (p) => `
      <label class="preset-card" data-id="${p.id}">
        <div class="row" style="justify-content:space-between;margin-bottom:6px">
          <h3>${p.title}</h3>
          <input type="checkbox" data-preset="${p.id}" ${p.default ? "checked" : ""} />
        </div>
        <p>${p.desc}</p>
        <div class="count">${p.count} 条</div>
      </label>`
    )
    .join("");
  box.querySelectorAll(".preset-card").forEach((card) => {
    const cb = card.querySelector('input[type="checkbox"]');
    const sync = () => card.classList.toggle("active", cb.checked);
    sync();
    card.addEventListener("click", (e) => {
      if (e.target.tagName === "INPUT") {
        sync();
        return;
      }
      cb.checked = !cb.checked;
      sync();
    });
  });
}

async function loadWords() {
  const gid = document.getElementById("group-id").value.trim();
  const q = gid ? { group_id: gid } : {};
  state.detail = await bridge.apiGet("words", q);
  document.getElementById("stat-global").textContent = `全局 ${state.detail.global_count || 0}`;
  document.getElementById("stat-group").textContent = `群级 ${state.detail.group_count || 0}`;
  document.getElementById("stat-merged").textContent = `合并 ${state.detail.count || 0}`;
  renderWords();
}

function activeWordList() {
  const mode = document.getElementById("list-mode").value;
  if (mode === "merged") return state.detail.words || [];
  if (scopeMode() === "group") return state.detail.group_words || [];
  return state.detail.global_words || [];
}

function renderWords() {
  const filter = document.getElementById("filter").value.trim().toLowerCase();
  let words = activeWordList();
  if (filter) words = words.filter((w) => w.toLowerCase().includes(filter));
  document.getElementById("words-meta").textContent = `展示 ${words.length} / 源 ${activeWordList().length} 条`;
  const box = document.getElementById("word-chips");
  if (!words.length) {
    box.innerHTML = '<span class="muted">暂无词条</span>';
    return;
  }
  box.innerHTML = words
    .slice(0, 500)
    .map(
      (w) =>
        `<span class="chip">${escapeHtml(w)}<button type="button" data-del="${encodeURIComponent(
          w
        )}">×</button></span>`
    )
    .join("");
  if (words.length > 500) {
    box.insertAdjacentHTML("beforeend", `<span class="muted">仅显示前 500 条</span>`);
  }
  box.querySelectorAll("button[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const word = decodeURIComponent(btn.dataset.del);
      try {
        await bridge.apiPost("words/del", {
          group_id: writeGroupId(),
          words: [word],
        });
        toast(`已删除 ${word}`);
        await loadWords();
      } catch (e) {
        toast(e.message || String(e), true);
      }
    });
  });
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function selectedPresetIds() {
  return [...document.querySelectorAll('input[data-preset]:checked')].map((el) => el.dataset.preset);
}

function ensureScope() {
  if (scopeMode() === "group" && !currentGroupId()) {
    toast("请填写群号", true);
    return false;
  }
  return true;
}

document.querySelectorAll('input[name="scope"]').forEach((el) => {
  el.addEventListener("change", () => {
    syncScopeUi();
    renderWords();
  });
});
document.getElementById("group-id").addEventListener("change", () => loadWords().catch((e) => toast(e.message || String(e), true)));
document.getElementById("filter").addEventListener("input", renderWords);
document.getElementById("list-mode").addEventListener("change", renderWords);

document.getElementById("btn-refresh").addEventListener("click", async () => {
  try {
    await loadPresets();
    await loadWords();
    toast("已刷新");
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-reload").addEventListener("click", async () => {
  try {
    await bridge.apiPost("reload", {});
    toast("已重载缓存");
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-import-preset").addEventListener("click", async () => {
  if (!ensureScope()) return;
  const ids = selectedPresetIds();
  if (!ids.length) return toast("请先勾选预设", true);
  try {
    const r = await bridge.apiPost("words/import_preset", {
      group_id: writeGroupId(),
      preset_ids: ids,
    });
    toast(`导入完成：新增 ${r.added} / 预设合计 ${r.total_in_presets}`);
    await loadWords();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-import-default").addEventListener("click", async () => {
  if (!ensureScope()) return;
  try {
    const r = await bridge.apiPost("words/import_preset", {
      group_id: writeGroupId(),
      preset_ids: ["ads", "gambling", "scam", "illegal", "adult", "abuse", "quake", "en", "violence"],
    });
    toast(`默认包已导入：新增 ${r.added}`);
    await loadWords();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-add").addEventListener("click", async () => {
  if (!ensureScope()) return;
  const text = document.getElementById("word-text").value;
  if (!text.trim()) return toast("请先填写词条", true);
  try {
    const r = await bridge.apiPost("words/add", {
      group_id: writeGroupId(),
      text,
    });
    toast(`已追加 ${r.added} 条`);
    document.getElementById("word-text").value = "";
    await loadWords();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-replace").addEventListener("click", async () => {
  if (!ensureScope()) return;
  const text = document.getElementById("word-text").value;
  if (!confirm("确认用输入框内容覆盖当前范围的词库？此操作不可撤销。")) return;
  try {
    const r = await bridge.apiPost("words/replace", {
      group_id: writeGroupId(),
      text,
    });
    toast(`已覆盖，现有 ${r.count} 条`);
    await loadWords();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-clear-box").addEventListener("click", () => {
  document.getElementById("word-text").value = "";
});

document.getElementById("btn-del-filtered").addEventListener("click", async () => {
  if (!ensureScope()) return;
  const filter = document.getElementById("filter").value.trim().toLowerCase();
  let words = activeWordList();
  if (filter) words = words.filter((w) => w.toLowerCase().includes(filter));
  if (!words.length) return toast("没有可删词条", true);
  if (!confirm(`确认删除当前列表中的 ${words.length} 条？`)) return;
  try {
    const r = await bridge.apiPost("words/del", {
      group_id: writeGroupId(),
      words,
    });
    toast(`已删除 ${r.removed} 条`);
    await loadWords();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

const ctx = await bridge.ready();
applyTheme(ctx);
bridge.onContext(applyTheme);
syncScopeUi();
await loadPresets();
await loadWords();
