import { mountSessionPanel } from "./session-panel.mjs";

const root = document.getElementById("sessionPanelRoot");
if (root) {
  void mountSessionPanel(root, { mode: "page" });
}
