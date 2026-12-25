import { mountSessionPanel } from "./session-panel.mjs";

const root = document.getElementById("homeSessionPanel");
if (root) {
  void mountSessionPanel(root, { mode: "rail" });
}
