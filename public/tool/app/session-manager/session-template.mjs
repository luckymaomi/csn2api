/** Single markup source for one session-entry card. */

let cachedTemplate = null;
let loadingPromise = null;

export async function getSystemSectionTemplate() {
  if (cachedTemplate) return cachedTemplate;
  if (loadingPromise) return loadingPromise;

  loadingPromise = (async () => {
    const response = await fetch(new URL("./system-section.template.html", import.meta.url), {
      cache: "no-store",
    });
    if (!response.ok) {
      throw new Error(`无法加载会话入口模板：HTTP ${response.status}`);
    }
    const document_ = new DOMParser().parseFromString(await response.text(), "text/html");
    const template = document_.querySelector("template");
    if (!(template instanceof HTMLTemplateElement)) {
      throw new Error("会话入口模板结构无效");
    }
    cachedTemplate = template;
    return cachedTemplate;
  })();

  try {
    return await loadingPromise;
  } finally {
    loadingPromise = null;
  }
}
