const bridge = window.AstrBotPluginView;
const toastEl = document.getElementById("toast");

function applyTheme(ctx) {
  const dark = !!(ctx && ctx.isDark);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

function toast(msg, err = false) {
  toastEl.textContent = msg;
  toastEl.classList.toggle("err", !!err);
  toastEl.classList.add("show");
  clearTimeout(toastEl._t);
  toastEl._t = setTimeout(() => toastEl.classList.remove("show"), 2800);
}

function fmtTime(ts) {
  try {
    return new Date(ts * 1000).toLocaleString();
  } catch {
    return String(ts);
  }
}

async function load() {
  const data = await bridge.apiGet("overview");
  const stats = document.getElementById("stats");
  stats.innerHTML = `
    <div class="card">
      <div class="stat-label">插件状态</div>
      <div class="stat-value">
        <span class="badge ${data.enabled ? "" : "off"}">${data.enabled ? "运行中" : "已停用"}</span>
      </div>
    </div>
    <div class="card">
      <div class="stat-label">判定模式</div>
      <div class="stat-value">${data.mode}</div>
    </div>
    <div class="card">
      <div class="stat-label">名单群数</div>
      <div class="stat-value">${(data.control_list || []).length}</div>
    </div>
    <div class="card">
      <div class="stat-label">敏感词（见 words 视图）</div>
      <div class="stat-value">${data.word_count}</div>
    </div>
  `;

  document.getElementById("mode").value = data.mode || "local";
  document.getElementById("mode-hint").textContent =
    `处置默认: ${data.on_violate} · 模型后端: ${data.model_backend} · Provider: ${data.provider_id || "(会话默认)"} · 命中复核: ${data.hybrid_confirm_hit !== false ? "开" : "关"} · 未命中调模型: ${data.hybrid_on_miss ? "是" : "否"} · 通知: ${data.notice_enabled ? "开" : "关"} (${(data.notify_sessions || []).length} SID)`;
  const backend = data.model_backend || "astrbot";
  document.getElementById("model-backend").value = backend;
  document.getElementById("provider-id").value = data.provider_id || "openai/sensenova-6.8-flash-lite";
  document.getElementById("hybrid-confirm").checked = data.hybrid_confirm_hit !== false;
  document.getElementById("hybrid-miss").checked = !!data.hybrid_on_miss;
  syncModelPanels();
  document.getElementById("divide-hint").textContent =
    `当前名单模式: ${data.divide_method === "whitelist" ? "白名单（仅名单内审核）" : "黑名单（名单内不审）"}。可填群号或完整 UMO（群内 /审核会话）。`;

  const chips = document.getElementById("group-chips");
  const list = data.control_list || [];
  if (!list.length) {
    chips.innerHTML = '<span class="muted">名单为空</span>';
  } else {
    chips.innerHTML = list
      .map(
        (g) =>
          `<span class="chip">${g}<button type="button" data-off="${g}" title="移出">×</button></span>`
      )
      .join("");
    chips.querySelectorAll("button[data-off]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const r = await bridge.apiPost("groups/set", {
            group_id: btn.dataset.off,
            enabled: false,
          });
          toast(r.message || "已移出");
          await load();
        } catch (e) {
          toast(e.message || String(e), true);
        }
      });
    });
  }

  const body = document.getElementById("viol-body");
  const items = data.violations || [];
  if (!items.length) {
    body.innerHTML = '<tr><td colspan="5" class="muted">窗口内暂无违规记录</td></tr>';
  } else {
    body.innerHTML = items
      .map(
        (it) => `
      <tr>
        <td>${it.group_id}</td>
        <td>${it.user_id}</td>
        <td>${it.count}</td>
        <td>${fmtTime(it.last_ts)}</td>
        <td><button class="secondary" type="button" data-clear="${it.group_id}|${it.user_id}">清除</button></td>
      </tr>`
      )
      .join("");
    body.querySelectorAll("button[data-clear]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const [group_id, user_id] = btn.dataset.clear.split("|");
        try {
          await bridge.apiPost("violations/clear", { group_id, user_id });
          toast("已清除");
          await load();
        } catch (e) {
          toast(e.message || String(e), true);
        }
      });
    });
  }
}

document.getElementById("btn-refresh").addEventListener("click", () =>
  load().catch((e) => toast(e.message || String(e), true))
);
document.getElementById("btn-reload").addEventListener("click", async () => {
  try {
    const r = await bridge.apiPost("reload", {});
    toast(r.message || "已重载");
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
document.getElementById("btn-enable").addEventListener("click", async () => {
  try {
    await bridge.apiPost("enabled", { enabled: true });
    toast("已启用");
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
document.getElementById("btn-disable").addEventListener("click", async () => {
  try {
    await bridge.apiPost("enabled", { enabled: false });
    toast("已停用");
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
document.getElementById("btn-mode").addEventListener("click", async () => {
  try {
    const mode = document.getElementById("mode").value;
    await bridge.apiPost("mode", { mode });
    toast(`模式: ${mode}`);
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
document.getElementById("btn-group-on").addEventListener("click", async () => {
  const group_id = document.getElementById("group-input").value.trim();
  if (!group_id) return toast("请输入群号", true);
  try {
    const r = await bridge.apiPost("groups/set", { group_id, enabled: true });
    toast(r.message || "已加入");
    document.getElementById("group-input").value = "";
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
document.getElementById("btn-group-off").addEventListener("click", async () => {
  const group_id = document.getElementById("group-input").value.trim();
  if (!group_id) return toast("请输入群号", true);
  try {
    const r = await bridge.apiPost("groups/set", { group_id, enabled: false });
    toast(r.message || "已移出");
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});

const ctx = await bridge.ready();
applyTheme(ctx);
bridge.onContext(applyTheme);
await load();


function syncModelPanels() {
  const backend = document.getElementById("model-backend").value;
  document.getElementById("panel-astrbot").style.display =
    backend === "astrbot" ? "flex" : "none";
  document.getElementById("panel-custom").style.display =
    backend === "custom" ? "flex" : "none";
}

document.getElementById("model-backend").addEventListener("change", syncModelPanels);
document.getElementById("btn-model-save").addEventListener("click", async () => {
  const backend = document.getElementById("model-backend").value;
  const payload = {
    backend,
    hybrid_confirm_hit: document.getElementById("hybrid-confirm").checked,
    hybrid_on_miss: document.getElementById("hybrid-miss").checked,
  };
  if (backend === "astrbot") {
    payload.provider_id = document.getElementById("provider-id").value.trim();
  } else {
    payload.custom_base_url = document.getElementById("custom-base").value.trim();
    payload.custom_api_key = document.getElementById("custom-key").value.trim();
    payload.custom_model = document.getElementById("custom-model").value.trim();
  }
  try {
    await bridge.apiPost("model/config", payload);
    toast("模型配置已保存");
    await load();
  } catch (e) {
    toast(e.message || String(e), true);
  }
});
