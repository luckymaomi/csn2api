import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { describe, expect, it } from "vitest";
import { resolveFromRoot } from "../../helpers/paths";
import { isRuntimeGeneratedPath } from "../../../scripts/tool-exports.mjs";

describe("菊芳熟练检查 delivery", () => {
  it("publishes the app, catalog and read-only pc/list workflow", () => {
    const root = resolveFromRoot("public/tool/app/http-caac-pc-check-helper");
    const page = readFileSync(`${root}/web/index.html`, "utf8");
    const browser = readFileSync(`${root}/web/app.mjs`, "utf8");
    const resultTable = readFileSync(`${root}/web/results_table.mjs`, "utf8");
    const styles = readFileSync(`${root}/web/styles.css`, "utf8");
    const server = readFileSync(`${root}/caac_pc_check/server.py`, "utf8");
    const app = readFileSync(`${root}/caac_pc_check/portal_client.py`, "utf8");
    const protocol = readFileSync(resolveFromRoot("public/tool/app/_shared/caac_protocol/check_list.py"), "utf8");
    const apiAdapter = readFileSync(resolveFromRoot(
      "public/tool/app/api-docs/api_docs/systems/caac/adapter.py"
    ), "utf8");
    const catalog = readFileSync(resolveFromRoot("public/tool/app/api-docs/catalog/caac-pc-check.json"), "utf8");
    const toolsData = readFileSync(resolveFromRoot("src/tool/tools-data.ts"), "utf8");

    expect(toolsData).toContain("http-caac-pc-check-helper");
    expect(page).toContain("机长 PC-PIC");
    expect(page).toContain("副驾驶 PC-CP");
    expect(page).toContain('type="checkbox"');
    expect(page).toContain("scopeHint");
    expect(page).toContain("下载结果 Excel");
    expect(page).toContain("复制凭据");
    expect(browser).toContain("updateScopeSelection");
    expect(browser).toContain("./results_table.mjs");
    expect(browser).toContain("./api/download");
    expect(styles).toContain(".scope-option.is-selected");
    expect(styles).toMatch(/\.result-viewport\s*\{[^}]*height:\s*460px;[^}]*overflow:\s*auto;/s);
    expect(resultTable).toContain('querySelector("tbody tr:last-child")');
    expect(server).toContain('"/results_table.mjs"');
    expect(server).toContain("/api/download");
    expect(app).toContain("CaacCheckListClient");
    expect(app).toContain("fetch_export_rows");
    expect(protocol).toContain('PC_LIST_PATH = "/yzzzm/check/pc/list"');
    expect(apiAdapter).toContain("http-caac-pc-check-helper");
    expect(apiAdapter).toContain("caac-pc-check.pc-list");
    expect(catalog).toContain("/yzzzm/check/pc/list");
    expect(catalog).toContain("PC-PIC");
  });

  it("limits long result cells to 100 Unicode characters in the browser only", async () => {
    const root = resolveFromRoot("public/tool/app/http-caac-pc-check-helper");
    const module = await import(pathToFileURL(`${root}/web/results_table.mjs`).href) as {
      formatResultCell(value: unknown): { fullText: string; text: string; truncated: boolean };
    };

    expect(module.formatResultCell("甲".repeat(100)).truncated).toBe(false);
    expect(module.formatResultCell("乙".repeat(101))).toEqual({
      fullText: "乙".repeat(101),
      text: `${"乙".repeat(100)}...`,
      truncated: true,
    });
  });

  it("keeps local runtime results out of every build output", () => {
    expect(isRuntimeGeneratedPath("tool/app/http-caac-pc-check-helper/results/run/result.xlsx")).toBe(true);
    expect(isRuntimeGeneratedPath("tool/app/http-caac-pc-check-helper/web/results_table.mjs")).toBe(false);
  });
});
