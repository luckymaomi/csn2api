RUNTIME_CSS = """
.csn2api-runtime-strip{display:flex;min-height:42px;align-items:center;justify-content:space-between;gap:16px;padding:8px 14px;border:0;border-bottom:2px solid var(--soft-border);background:var(--soft-surface);color:var(--soft-muted);font:600 12px/1.4 \"Microsoft YaHei UI\",sans-serif;position:relative;z-index:10000}
.csn2api-runtime-strip>span{min-width:0;overflow-wrap:anywhere}
.csn2api-runtime-actions{display:flex;min-width:0;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap}
.csn2api-runtime-strip button,.csn2api-runtime-strip a{display:inline-flex;max-width:100%;min-height:30px;align-items:center;justify-content:center;padding:4px 12px;border:2px solid var(--soft-border);background:var(--soft-surface);color:var(--soft-ink);cursor:pointer;text-align:center;text-decoration:none;white-space:normal}
.csn2api-runtime-strip button:hover,.csn2api-runtime-strip a:hover{background:var(--soft-sky);color:var(--soft-on-pastel)}
.csn2api-lan-workbench .credential-panel{display:none!important}
@media(max-width:640px){.csn2api-runtime-strip{width:100%;min-width:0;align-items:stretch;flex-direction:column}.csn2api-runtime-actions{width:100%;justify-content:stretch}.csn2api-runtime-actions>*{min-width:0;flex:1 1 120px}}
""".strip()

RUNTIME_JS = """
(() => {
  const bar = document.createElement("div");
  bar.className = "csn2api-runtime-strip";
  bar.innerHTML = '<span data-lease-status>正在读取当前使用状态</span><span data-session-status hidden></span><div class="csn2api-runtime-actions"><a href="/session-manager/">统一会话管理</a><a href="/api-docs/" data-api-docs-link>API 文档</a><button type="button" data-lease-action>读取中</button></div>';
  document.body.prepend(bar);
  if (window.location.pathname.startsWith("/api-docs/")) bar.querySelector("[data-api-docs-link]")?.remove();
  const runtime = window.Csn2ApiRuntime || { mode: "lan" };
  if (window.location.pathname.startsWith("/apps/")) document.body.classList.add("csn2api-lan-workbench");
  const status = bar.querySelector("[data-lease-status]");
  const sessionStatus = bar.querySelector("[data-session-status]");
  const action = bar.querySelector("[data-lease-action]");
  let current = null;
  const requestJson = async (path, method = "GET") => {
    const response = await fetch(path, { method, cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `请求返回 HTTP ${response.status}`);
    return payload;
  };
  const render = (value) => {
    current = value;
    if (!value?.occupied) {
      status.textContent = "当前无人使用";
      action.textContent = "开始使用";
      action.dataset.mode = "takeover";
    } else if (value.youOwn) {
      status.textContent = `当前由你的 IP ${value.ownerIp} 使用`;
      action.textContent = value.busy ? "任务运行中" : "结束使用";
      action.dataset.mode = "release";
      action.disabled = value.busy === true;
    } else {
      status.textContent = `当前由 IP ${value.ownerIp} 使用`;
      action.textContent = "接管使用";
      action.dataset.mode = "takeover";
    }
    if (action.dataset.mode !== "release" || value.busy !== true) action.disabled = false;
  };
  const refresh = async () => render(await requestJson("/__runtime__/status"));
  const refreshSession = async () => {
    if (!runtime.systemId || !sessionStatus) return;
    const payload = await requestJson("/__runtime__/sessions");
    const system = (payload.systems || []).find((item) => item.id === runtime.systemId);
    const session = payload.sessions?.[runtime.systemId] || {};
    sessionStatus.hidden = false;
    sessionStatus.textContent = `${system?.shortName || system?.name || runtime.systemId} 登录${session.ready ? "已验证" : "未验证"}`;
  };
  action.addEventListener("click", async () => {
    try {
      const release = action.dataset.mode === "release";
      const path = release ? "/__runtime__/release" : "/__runtime__/takeover";
      render(await requestJson(path, "POST"));
      if (release) window.location.href = "/tool/";
    } catch (error) {
      status.textContent = error.message || String(error);
    }
  });
  const heartbeat = async () => {
    try {
      if (current?.youOwn) await requestJson("/__runtime__/heartbeat", "POST");
      await refresh();
      await refreshSession();
    } catch (_error) {}
  };
  void refresh();
  void refreshSession();
  window.setInterval(heartbeat, 15000);
})();
""".strip()

__all__ = ["RUNTIME_CSS", "RUNTIME_JS"]
