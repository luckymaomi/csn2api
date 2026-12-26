/** start_index 静态预览：界面与 start_all 同款，操作一律「仅供展示」。 */

export const DISPLAY_ONLY_MESSAGE = "仅供展示";

/** @type {HTMLElement | null} */
let toast = null;
let toastTimer = 0;
let toastHideTimer = 0;

export function isLanRuntime() {
  return window.Csn2ApiRuntime?.mode === "lan";
}

export function isDisplayOnly() {
  return !isLanRuntime();
}

function ensureToast() {
  if (toast instanceof HTMLElement) return toast;
  toast = document.createElement("div");
  toast.className = "session-toast";
  toast.setAttribute("role", "status");
  toast.setAttribute("aria-live", "polite");
  document.body.append(toast);
  return toast;
}

export function showDisplayOnlyNotice() {
  const node = ensureToast();
  node.textContent = DISPLAY_ONLY_MESSAGE;
  node.dataset.state = "info";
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
  }, 1600);
}

/** 从静态 catalog 取系统清单，供账号池预览渲染。 */
export async function loadDisplaySystems() {
  const response = await fetch("./app/api-docs/catalog/index.json", { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`无法加载系统目录（HTTP ${response.status}）`);
  }
  const catalog = await response.json();
  const systems = Array.isArray(catalog?.systems) ? catalog.systems : [];
  if (!systems.length) {
    throw new Error("系统目录为空");
  }
  return systems;
}
