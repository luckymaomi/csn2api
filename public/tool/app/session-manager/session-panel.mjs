/** Mount account-pool UI into the homepage session rail. */

import {
  isDisplayOnly,
  loadDisplaySystems,
  showDisplayOnlyNotice,
} from "./display-only.mjs";
import {
  clearSystemSession,
  fetchCredentialBundle,
  fetchSessionSnapshot,
  importCredentialBundle,
  verifySystemCredentials,
} from "./session-api.mjs";
import { countdownFor, renderStatus } from "./session-status.mjs";
import { getSystemSectionTemplate } from "./session-template.mjs";

/**
 * @param {HTMLElement} root panel shell with toolbar / list hooks
 */
export async function mountSessionPanel(root) {
  const list = root.querySelector("[data-system-list]");
  const fileInput = root.querySelector("[data-bundle-file]");
  const importButton = root.querySelector('[data-action-global="import"]');
  const exportButton = root.querySelector('[data-action-global="export"]');
  if (!(list instanceof HTMLElement)) {
    throw new Error("会话面板缺少列表容器");
  }

  const displayOnly = isDisplayOnly();
  const template = await getSystemSectionTemplate();
  root.dataset.mode = "rail";
  if (displayOnly) {
    root.dataset.displayOnly = "true";
    document.body.classList.add("is-display-only");
  }

  const states = new Map();
  const timers = new Map();
  /** Armed after seeing a positive countdown; fires one status sync when it hits 0. */
  const expiryArmed = new Map();
  let toastTimer = 0;
  let toastHideTimer = 0;
  let expirySyncQueued = false;
  /** @type {HTMLElement | null} */
  let toast = null;

  function ensureToast() {
    if (toast instanceof HTMLElement) return toast;
    toast = document.createElement("div");
    toast.className = "session-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    document.body.append(toast);
    return toast;
  }

  function showNotice(message, error = false) {
    const node = ensureToast();
    node.textContent = message;
    node.dataset.state = error ? "error" : "info";
    node.hidden = false;
    window.clearTimeout(toastTimer);
    window.clearTimeout(toastHideTimer);
    node.classList.remove("is-visible");
    void node.offsetWidth;
    node.classList.add("is-visible");
    toastTimer = window.setTimeout(() => {
      node.classList.remove("is-visible");
      toastHideTimer = window.setTimeout(() => {
        node.hidden = true;
      }, 180);
    }, 1800);
  }

  function markDisplayControls(scope) {
    if (!displayOnly) return;
    for (const control of scope.querySelectorAll("button, textarea, input[type='file']")) {
      control.setAttribute("aria-disabled", "true");
      if (control instanceof HTMLTextAreaElement) {
        control.readOnly = true;
      }
    }
  }

  function renderSystem(system, status) {
    const fragment = template.content.cloneNode(true);
    const panel = fragment.querySelector(".system-section");
    const systemId = String(system.id || "");
    panel.dataset.systemId = systemId;
    panel.querySelector("[data-system-name]").textContent = String(system.name || systemId);

    const input = panel.querySelector("[data-credentials]");
    input.id = `credentials-${systemId}`;
    input.placeholder = String(system.credentialPlaceholder || "粘贴完整 Cookie Header 或 Copy as cURL");
    input.rows = 5;

    const steps = panel.querySelector("[data-credential-steps]");
    steps.replaceChildren();
    for (const step of system.credentialSteps || []) {
      const item = document.createElement("li");
      item.textContent = String(step);
      steps.append(item);
    }
    const note = panel.querySelector("[data-credential-note]");
    const noteText = String(system.credentialNote || "").trim();
    if (note instanceof HTMLElement) {
      note.textContent = noteText;
      note.hidden = !noteText;
    }

    list.append(fragment);
    states.set(systemId, status || { ready: false });
    const mounted = list.querySelector(`.system-section[data-system-id="${CSS.escape(systemId)}"]`);
    if (mounted instanceof HTMLElement) {
      markDisplayControls(mounted);
      renderStatus(mounted, timers, states.get(systemId));
    }
  }

  function renderAll(systems, sessions) {
    list.replaceChildren();
    for (const system of systems) renderSystem(system, sessions?.[system.id]);
    markDisplayControls(root);
  }

  function refreshStatus() {
    let shouldSync = false;
    for (const panel of list.querySelectorAll(".system-section")) {
      const systemId = panel.dataset.systemId;
      const status = states.get(systemId);
      renderStatus(panel, timers, status);
      if (displayOnly) continue;
      const countdown = countdownFor(timers, systemId, status);
      if (countdown && countdown.remaining > 0.5) {
        expiryArmed.set(systemId, true);
      } else if (expiryArmed.get(systemId)) {
        expiryArmed.set(systemId, false);
        shouldSync = true;
      }
    }
    if (shouldSync) void syncAfterExpiry();
  }

  async function syncAfterExpiry() {
    if (displayOnly || expirySyncQueued) return;
    expirySyncQueued = true;
    try {
      await loadStatuses();
    } catch {
      /* keep local paint; next arm/expiry can retry */
    } finally {
      window.setTimeout(() => {
        expirySyncQueued = false;
      }, 1200);
    }
  }

  async function loadStatuses() {
    if (displayOnly) {
      const systems = await loadDisplaySystems();
      renderAll(systems, {});
      return;
    }
    const payload = await fetchSessionSnapshot();
    if (!list.childElementCount) renderAll(payload.systems || [], payload.sessions || {});
    else {
      for (const [systemId, status] of Object.entries(payload.sessions || {})) {
        states.set(systemId, status);
      }
      refreshStatus();
    }
  }

  async function verify(panel) {
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    const input = panel.querySelector("[data-credentials]");
    const credentials = input.value.trim();
    if (!credentials) {
      showNotice("请粘贴 Cookie Header 或完整 Copy as cURL", true);
      input.focus();
      return;
    }
    const button = panel.querySelector('[data-action="verify"]');
    button.disabled = true;
    try {
      const result = await verifySystemCredentials(panel.dataset.systemId, credentials);
      const failed = (result.failed || []).find((item) => item.systemId === panel.dataset.systemId);
      states.set(panel.dataset.systemId, result.sessions?.[panel.dataset.systemId] || { ready: false });
      input.value = "";
      renderStatus(panel, timers, states.get(panel.dataset.systemId));
      if (failed) throw new Error(failed.error || "账号注入失败");
      showNotice(`${panel.querySelector("[data-system-name]").textContent} 账号已注入`);
    } catch (error) {
      showNotice(error.message || String(error), true);
    } finally {
      button.disabled = false;
    }
  }

  async function clearSession(panel) {
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    try {
      const systemId = panel.dataset.systemId;
      const result = await clearSystemSession(systemId);
      states.set(systemId, result.sessions?.[systemId] || { ready: false });
      expiryArmed.delete(systemId);
      panel.querySelector("[data-credentials]").value = "";
      renderStatus(panel, timers, states.get(systemId));
      showNotice(`${panel.querySelector("[data-system-name]").textContent} 会话已清除`);
    } catch (error) {
      showNotice(error.message || String(error), true);
    }
  }

  async function copyCredential(panel) {
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    try {
      const bundle = await fetchCredentialBundle();
      const credential = bundle.systems.find((item) => item.systemId === panel.dataset.systemId)?.credentials;
      if (!credential) throw new Error("当前入口没有可复制的有效 Cookie");
      await navigator.clipboard.writeText(credential);
      showNotice("Cookie 已复制到剪贴板");
    } catch (error) {
      showNotice(error.message || "复制失败，请检查剪贴板权限", true);
    }
  }

  async function importBundle(file) {
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    try {
      const result = await importCredentialBundle(JSON.parse(await file.text()));
      for (const [systemId, status] of Object.entries(result.sessions || {})) states.set(systemId, status);
      refreshStatus();
      const failed = result.failed || [];
      showNotice(
        failed.length
          ? `已导入 ${result.imported?.length || 0} 个入口，${failed.length} 个失败：${failed
              .map((item) => item.systemId)
              .join("、")}`
          : `已导入 ${result.imported?.length || 0} 个入口 Cookie`,
        failed.length > 0,
      );
    } catch (error) {
      showNotice(error.message || "Cookie 文件无法读取", true);
    } finally {
      if (fileInput) fileInput.value = "";
    }
  }

  async function exportBundle() {
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    try {
      const bundle = await fetchCredentialBundle();
      const file = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(file);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `csn2api-cookies-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      showNotice(`已导出 ${bundle.systems.length} 个入口 Cookie`);
    } catch (error) {
      showNotice(error.message || String(error), true);
    }
  }

  list.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    event.preventDefault();
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    const panel = button.closest(".system-section");
    if (button.dataset.action === "verify") await verify(panel);
    else if (button.dataset.action === "clear") await clearSession(panel);
    else if (button.dataset.action === "copy") await copyCredential(panel);
    else if (button.dataset.action === "paste") {
      try {
        panel.querySelector("[data-credentials]").value = await navigator.clipboard.readText();
        panel.querySelector("[data-credentials]").focus();
      } catch {
        showNotice("无法读取剪贴板，请在输入框中粘贴", true);
      }
    }
  });

  importButton?.addEventListener("click", (event) => {
    event.preventDefault();
    if (displayOnly) {
      showDisplayOnlyNotice();
      return;
    }
    fileInput?.click();
  });
  exportButton?.addEventListener("click", () => {
    void exportBundle();
  });
  fileInput?.addEventListener("change", () => {
    if (displayOnly) {
      showDisplayOnlyNotice();
      if (fileInput) fileInput.value = "";
      return;
    }
    if (fileInput.files?.[0]) void importBundle(fileInput.files[0]);
  });

  void loadStatuses().catch((error) => showNotice(error.message || String(error), true));
  window.setInterval(refreshStatus, 1000);
}
