// @vitest-environment node
/** Nothing of the mock layer reaches a production build, though `main.tsx` mentions it. */
import installedWorker from "msw/mockServiceWorker.js?raw";
import { build, type Rolldown } from "vite";
import { describe, expect, it } from "vitest";
import committedWorker from "../../mock-public/mockServiceWorker.js?raw";

const WEB = decodeURIComponent(new URL("../..", import.meta.url).pathname);
const MOCK = /msw|mockServiceWorker/i;

function text(file: Rolldown.OutputAsset | Rolldown.OutputChunk): string {
  if (file.type === "chunk") return file.code;
  return typeof file.source === "string" ? file.source : new TextDecoder("latin1").decode(file.source);
}

describe("the production build", () => {
  it("has no file named or holding msw or mockServiceWorker", async () => {
    const result = await build({
      root: WEB,
      configFile: `${WEB}vite.config.ts`,
      mode: "production",
      logLevel: "silent",
      // In memory, not into web/dist.
      build: { write: false },
    });
    const outputs = (Array.isArray(result) ? result : [result]) as Rolldown.RolldownOutput[];
    const files = outputs.flatMap((output) => output.output);
    expect(files.map((file) => file.fileName)).toContain("index.html");
    expect(files.filter((file) => MOCK.test(file.fileName)).map((file) => file.fileName)).toEqual([]);
    expect(files.filter((file) => MOCK.test(text(file))).map((file) => file.fileName)).toEqual([]);
  }, 120_000);
});

describe("the mock mode's service worker", () => {
  // `npx msw init mock-public` again after msw is updated (web/.npmrc blocks msw's own postinstall).
  it("is the one of the installed msw", () => {
    expect(committedWorker).toBe(installedWorker);
  });
});
