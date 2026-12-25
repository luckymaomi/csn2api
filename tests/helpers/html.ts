import fs from "node:fs";
import path from "node:path";

export function readHtmlFile(htmlFilePath: string): string {
  return fs.readFileSync(htmlFilePath, "utf8");
}

/** True for stub pages that only redirect (no theme / app entry required). */
export function isRedirectStubHtml(html: string): boolean {
  return /http-equiv=["']refresh["']/i.test(html) && /location\.replace\s*\(/i.test(html);
}

/** Real tool app pages that must ship theme + an app-owned entry. */
export function isToolAppPageHtml(htmlFilePath: string): boolean {
  if (/\.template\.html$/i.test(htmlFilePath)) return false;
  if (isRedirectStubHtml(readHtmlFile(htmlFilePath))) return false;
  return true;
}

export function collectLocalAssetPaths(htmlFilePath: string): string[] {
  const html = readHtmlFile(htmlFilePath);
  const matches = [...html.matchAll(/(?:src|href)=["']([^"']+)["']/g)];

  return matches
    .map((match) => match[1])
    .filter((value) => value && !value.startsWith("#"))
    .filter((value) => !/^(?:https?:|mailto:|tel:|data:|javascript:)/i.test(value))
    .map((value) => value.split("?")[0].split("#")[0])
    .filter(Boolean)
    .map((value) => path.resolve(path.dirname(htmlFilePath), value));
}

export function collectScriptReferences(htmlFilePath: string): Array<{ src: string; type: "module" | "script"; path: string }> {
  const html = readHtmlFile(htmlFilePath);
  const matches = [...html.matchAll(/<script\b([^>]*)\bsrc=["']([^"']+)["'][^>]*>/gi)];

  return matches
    .map((match) => {
      const attrs = match[1] || "";
      const source = match[2];
      return {
        src: source,
        type: /type=["']module["']/i.test(attrs) ? "module" as const : "script" as const
      };
    })
    .filter((item) => !/^(?:https?:|data:|javascript:)/i.test(item.src))
    .map((item) => ({
      ...item,
      path: path.resolve(path.dirname(htmlFilePath), item.src.split("?")[0].split("#")[0])
    }));
}

