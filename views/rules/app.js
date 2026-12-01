const bridge = window.AstrBotPluginView;
const toastEl = document.getElementById("toast");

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

function currentGroup() {
  return document.getElementById("group-id").value.trim();
}

async function loadKnownGroups() {
  const data = await bridge.apiGet("rules/groups");
  const box = document.getElementById("known-groups");
  const items = data.items || [];
  if (!items.length) {
    box.innerHTML = '<span class="muted">暂无已保存群规</span>';
    return;
  }
  box.innerHTML = items
    .map(
      (it) =>
        `<button class="tab" type="button" data-gid="${it.group_id}">${it.group_id} · ${it.rules_chars}字</button>`
    )
    .join("");
  box.querySelectorAll("button[data-gid]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.getElementById("group-id").value = btn.dataset.gid;
      await loadGroup();
    });
  });
}

async function loadGroup() {
  const group_id = currentGroup();
  if (!group_id) {
    toast("请填写群号", true);
    return;
  }
  const data = await bridge.apiGet("rules", { group_id });
  document.getElementById("rules-text").value = data.text || "";
  document.getElementById("rules-meta").textContent = `字数: ${data.chars || 0}`;
  renderWords(data.words || [], group_id);
}

function renderWords(words, group_id) {
  document.getElementById("words-meta").textContent =
    `当前展示: ${group_id ? "全局+群 " + group_id : "全局"} · 共 ${words.length} 条`;
  const box = document.getElementById("word-chips");
  if (!words.length) {
    box.innerHTML = '<span class="muted">暂无敏感词</span>';
    return;
  }
  box.innerHTML = words
    .slice(0, 200)
    .map(
      (w) =>
        `<span class="chip">${w}<button type="button" data-del="${encodeURIComponent(
          w
        )}">×</button></span>`
    )
    .join("");
  box.querySelectorAll("button[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const word = decodeURIComponent(btn.dataset.del);
      try {
        await bridge.apiPost("words/del", {
          group_id: currentGroup() || null,
          words: [word],
        });
        toast(`已删除 ${word}`);
        await loadGroup();
      } catch (e) {
        toast(e.message || String(e), true);
      }
    });
  });
}

document.getElementById("btn-refresh").addEventListener("click", async () => {
  try {
    await loadKnownGroups();
    if (currentGroup()) await loadGroup();
    toast("已刷新");
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-load").addEventListener("click", () =>
  loadGroup().catch((e) => toast(e.message || String(e), true))
);

document.getElementById("btn-save").addEventListener("click", async () => {
  const group_id = currentGroup();
  if (!group_id) return toast("请填写群号", true);
  try {
    const text = document.getElementById("rules-text").value;
    const r = await bridge.apiPost("rules/save", { group_id, text });
    toast(`已保存（${r.chars} 字）`);
    await loadKnownGroups();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

document.getElementById("btn-upload").addEventListener("click", async () => {
  const group_id = currentGroup();
  if (!group_id) return toast("请填写群号", true);
  const input = document.getElementById("file");
  const file = input.files && input.files[0];
  if (!file) return toast("请选择文件", true);
  try {
    const result = await bridge.upload(
      `rules/import/${encodeURIComponent(group_id)}`,
      file
    );
    toast(`导入成功（${result.chars || 0} 字）`);
    input.value = "";
    await loadGroup();
    await loadKnownGroups();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

async function addWords(globalOnly) {
  const raw = document.getElementById("word-input").value.trim();
  if (!raw) return toast("请输入敏感词", true);
  const words = raw.split(/[\s,，]+/).filter(Boolean);
  const group_id = globalOnly ? null : currentGroup() || null;
  try {
    const r = await bridge.apiPost("words/add", { group_id, words });
    toast(`新增 ${r.added} 条`);
    document.getElementById("word-input").value = "";
    if (currentGroup()) await loadGroup();
    else {
      const data = await bridge.apiGet("words", {});
      renderWords(data.words || [], null);
    }
  } catch (e) {
    toast(e.message || String(e), true);
  }
}

document.getElementById("btn-word-add").addEventListener("click", () => addWords(false));
document
  .getElementById("btn-word-add-global")
  .addEventListener("click", () => addWords(true));

const ctx = await bridge.ready();
applyTheme(ctx);
bridge.onContext(applyTheme);
await loadKnownGroups();
