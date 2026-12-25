/** Mount unified-session UI into a prepared panel shell. */

import {
  activatePoolSlot,
  clearSystemSession,
  fetchCredentialBundle,
  fetchSessionSnapshot,
  importCredentialBundle,
  removePoolSlot,
  setPoolLocked,
  verifySystemCredentials,
} from "./session-api.mjs";
import { renderStatus } from "./session-status.mjs";
import { getSystemSectionTemplate } from "./session-template.mjs";

/**
 * @param {HTMLElement} root panel shell with toolbar / list hooks
 * @param {{ mode?: "rail" | "page" }} [options]
 */
export async function mountSessionPanel(root, options = {}) {
  const mode = options.mode === "page" ? "page" : "rail";
  const list = root.querySelector("[data-system-list]");
  const fileInput = root.querySelector("[data-bundle-file]");
  const importButton = root.querySelector('[data-action-global="import"]');
  const exportButton = root.querySelector('[data-action-global="export"]');
  if (!(list instanceof HTMLElement)) {
    throw new Error("会话面板缺少列表容器");
  }

  const template = await getSystemSectionTemplate();
  root.dataset.mode = mode;

  const states = new Map();
  const pools = new Map();
  const timers = new Map();
  let toastTimer = 0;
  let toastHideTimer = 0;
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

  function markExpanded(panel) {
    panel.classList.add("is-expanded");
    panel.querySelector("[data-toggle]")?.setAttribute("aria-expanded", "true");
  }

  function applyPoolResult(result) {
    for (const [systemId, status] of Object.entries(result.sessions || {})) {
      states.set(systemId, status);
    }
    if (Object.prototype.hasOwnProperty.call(result, "pools")) {
      const nextPools = result.pools || {};
      for (const systemId of [...pools.keys()]) {
        if (!Object.prototype.hasOwnProperty.call(nextPools, systemId)) pools.delete(systemId);
      }
      for (const [systemId, pool] of Object.entries(nextPools)) {
        pools.set(systemId, pool);
      }
    }
    for (const panel of list.querySelectorAll(".system-section")) {
      const systemId = panel.dataset.systemId;
      renderStatus(panel, timers, states.get(systemId));
      renderSlots(panel, pools.get(systemId));
    }
  }

  function slotIdentityLabel(slot) {
    const identity = slot?.identity || {};
    const name = String(identity.name || identity.displayName || "").trim();
    const employee = String(identity.employeeId || identity.empId || "").trim();
    if (name && employee) return `${name}(${employee})`;
    if (name || employee) return name || employee;
    return String(slot?.label || "未命名凭据");
  }

  function renderSlots(panel, pool) {
    const rail = panel.querySelector("[data-slot-list]");
    const hint = panel.querySelector("[data-slot-hint]");
    if (!(rail instanceof HTMLElement)) return;
    const slots = Array.isArray(pool?.slots) ? pool.slots : [];
    rail.replaceChildren();
    if (!slots.length) {
      rail.hidden = true;
      if (hint instanceof HTMLElement) hint.hidden = true;
      return;
    }
    rail.hidden = false;
    if (hint instanceof HTMLElement) {
      hint.hidden = !(slots.length >= 2 && !pool?.locked);
    }

    for (const slot of slots) {
      const chip = document.createElement("div");
      chip.className = "slot-chip";
      if (slot.active) chip.classList.add("is-active");
      if (slot.locked) chip.classList.add("is-locked");
      chip.dataset.slotId = String(slot.slotId || "");

      const label = document.createElement("button");
      label.type = "button";
      label.className = "slot-chip-main";
      label.dataset.action = "slot-activate";
      label.dataset.slotId = String(slot.slotId || "");
      label.textContent = slotIdentityLabel(slot);
      if (slot.active) label.title = "当前生效";
      else label.title = "切换为当前生效";

      chip.append(label);

      if (slot.active) {
        const lock = document.createElement("button");
        lock.type = "button";
        lock.className = "slot-chip-lock";
        lock.dataset.action = pool?.locked ? "slot-unlock" : "slot-lock";
        lock.textContent = pool?.locked ? "已锁定" : "锁定";
        lock.title = pool?.locked
          ? "解锁后空闲时可轮询保活／切换账号"
          : "锁定后才能在多账号下执行任务";
        chip.append(lock);
      }

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "slot-chip-remove";
      remove.dataset.action = "slot-remove";
      remove.dataset.slotId = String(slot.slotId || "");
      remove.textContent = "×";
      remove.title = "删除此凭据";
      chip.append(remove);

      rail.append(chip);
    }
  }

  function renderSystem(system, status, pool) {
    const fragment = template.content.cloneNode(true);
    const panel = fragment.querySelector(".system-section");
    const systemId = String(system.id || "");
    panel.dataset.systemId = systemId;
    panel.querySelector("[data-system-name]").textContent = String(system.name || systemId);

    const input = panel.querySelector("[data-credentials]");
    input.id = `credentials-${systemId}`;
    input.placeholder = String(system.credentialPlaceholder || "粘贴完整 Cookie Header 或 Copy as cURL");
    input.rows = mode === "rail" ? 5 : 7;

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

    markExpanded(panel);
    list.append(fragment);
    states.set(systemId, status || { ready: false });
    if (pool) pools.set(systemId, pool);
    renderStatus(panel, timers, states.get(systemId));
    renderSlots(panel, pools.get(systemId));
  }

  function renderAll(systems, sessions, poolMap) {
    list.replaceChildren();
    for (const system of systems) {
      renderSystem(system, sessions?.[system.id], poolMap?.[system.id]);
    }
  }

  function refreshStatus() {
    for (const panel of list.querySelectorAll(".system-section")) {
      renderStatus(panel, timers, states.get(panel.dataset.systemId));
    }
  }

  async function loadStatuses() {
    const payload = await fetchSessionSnapshot();
    pools.clear();
    for (const [systemId, pool] of Object.entries(payload.pools || {})) {
      pools.set(systemId, pool);
    }
    if (!list.childElementCount) {
      renderAll(payload.systems || [], payload.sessions || {}, payload.pools || {});
    } else {
      for (const [systemId, status] of Object.entries(payload.sessions || {})) {
        states.set(systemId, status);
      }
      for (const panel of list.querySelectorAll(".system-section")) {
        const systemId = panel.dataset.systemId;
        renderStatus(panel, timers, states.get(systemId));
        renderSlots(panel, pools.get(systemId));
      }
    }
  }

  async function verify(panel) {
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
      input.value = "";
      applyPoolResult(result);
      if (failed) throw new Error(failed.error || "账号注入失败");
      showNotice(`${panel.querySelector("[data-system-name]").textContent} 账号已注入`);
    } catch (error) {
      showNotice(error.message || String(error), true);
    } finally {
      button.disabled = false;
    }
  }

  async function clearSession(panel) {
    try {
      const result = await clearSystemSession(panel.dataset.systemId);
      panel.querySelector("[data-credentials]").value = "";
      pools.delete(panel.dataset.systemId);
      applyPoolResult({
        sessions: result.sessions || {},
        pools: result.pools || {},
      });
      showNotice(`${panel.querySelector("[data-system-name]").textContent} 会话已清除`);
    } catch (error) {
      showNotice(error.message || String(error), true);
    }
  }

  async function copyCredential(panel) {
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
    try {
      const result = await importCredentialBundle(JSON.parse(await file.text()));
      applyPoolResult(result);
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
    const panel = button.closest(".system-section");
    if (!panel) return;
    const systemId = panel.dataset.systemId;
    const action = button.dataset.action;
    try {
      if (action === "verify") await verify(panel);
      else if (action === "clear") await clearSession(panel);
      else if (action === "copy") await copyCredential(panel);
      else if (action === "paste") {
        try {
          panel.querySelector("[data-credentials]").value = await navigator.clipboard.readText();
          panel.querySelector("[data-credentials]").focus();
        } catch {
          showNotice("无法读取剪贴板，请在输入框中粘贴", true);
        }
      } else if (action === "slot-activate") {
        const result = await activatePoolSlot(systemId, button.dataset.slotId);
        applyPoolResult(result);
        showNotice("已切换当前生效账号");
      } else if (action === "slot-lock") {
        const result = await setPoolLocked(systemId, true);
        applyPoolResult(result);
        showNotice("已锁定当前账号");
      } else if (action === "slot-unlock") {
        const result = await setPoolLocked(systemId, false);
        applyPoolResult(result);
        showNotice("已解锁，空闲时可轮询保活");
      } else if (action === "slot-remove") {
        const result = await removePoolSlot(systemId, button.dataset.slotId);
        applyPoolResult(result);
        showNotice("已删除凭据");
      }
    } catch (error) {
      showNotice(error.message || String(error), true);
    }
  });

  importButton?.addEventListener("click", () => fileInput?.click());
  exportButton?.addEventListener("click", () => {
    void exportBundle();
  });
  fileInput?.addEventListener("change", () => {
    if (fileInput.files?.[0]) void importBundle(fileInput.files[0]);
  });

  void loadStatuses().catch((error) => showNotice(error.message || String(error), true));
  window.setInterval(() => {
    refreshStatus();
    void loadStatuses().catch(() => {});
  }, 5000);
  window.setInterval(refreshStatus, 1000);
}
