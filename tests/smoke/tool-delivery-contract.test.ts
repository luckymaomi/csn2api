import { existsSync, readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { loadToolsData } from "../helpers/browser-context";
import { resolveFromDist } from "../helpers/paths";

const tools = loadToolsData() || [];

describe("registered tool delivery contract", () => {
  it("covers every registered tool", () => {
    expect(tools.length).toBeGreaterThan(0);
  });

  it.each(tools)("publishes a start_all landing page without single-tool ZIP for $entry", (tool) => {
    const builtLandingPath = resolveFromDist("tool", "app", tool.entry, "index.html");
    const archivePath = resolveFromDist("exports", `${tool.entry}.zip`);

    expect(existsSync(builtLandingPath), `${tool.entry} 缺少详情入口页`).toBe(true);
    const html = readFileSync(builtLandingPath, "utf8");
    expect(html, `${tool.entry} 仍宣传下载独立应用`).not.toContain("下载独立应用");
    expect(html, `${tool.entry} 仍挂 ZIP 链接`).not.toContain(`exports/${tool.entry}.zip`);
    expect(html, `${tool.entry} 应指向 start_all`).toContain("start_all.py");
    expect(existsSync(archivePath), `${tool.entry} 不应再产出独立应用 ZIP`).toBe(false);
  });
});
