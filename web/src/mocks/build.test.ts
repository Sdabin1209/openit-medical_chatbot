// @vitest-environment node
/** Nothing of the mock layer reaches a production build, though `main.tsx` mentions it. */
import { existsSync } from "node:fs";
import { mkdtemp, readdir, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import installedWorker from "msw/mockServiceWorker.js?raw";
import { build } from "vite";
import { describe, expect, it } from "vitest";
import committedWorker from "../../mock-public/mockServiceWorker.js?raw";

const WEB = decodeURIComponent(new URL("../..", import.meta.url).pathname);
const MOCK = /msw|mockServiceWorker/i;

describe("the production build", () => {
  // Written to disk: Vite copies the public folder only when it writes the build.
  it("has no file named or holding msw or mockServiceWorker", async () => {
    const outDir = await mkdtemp(join(tmpdir(), "openit-web-build-"));
    try {
      await build({
        root: WEB,
        configFile: `${WEB}vite.config.ts`,
        mode: "production",
        logLevel: "silent",
        build: { outDir, emptyOutDir: true },
      });
      const names = (await readdir(outDir, { recursive: true, withFileTypes: true }))
        .filter((entry) => entry.isFile())
        .map((entry) => join(entry.parentPath, entry.name).slice(outDir.length + 1));
      expect(names).toContain("index.html");
      expect(names.filter((name) => MOCK.test(name))).toEqual([]);
      const holding = [];
      for (const name of names) {
        if (MOCK.test((await readFile(join(outDir, name))).toString("latin1"))) holding.push(name);
      }
      expect(holding).toEqual([]);
    } finally {
      await rm(outDir, { recursive: true, force: true });
    }
  }, 120_000);

  it("has no worker in the public folder every build copies", () => {
    expect(existsSync(`${WEB}public/mockServiceWorker.js`)).toBe(false);
  });
});

describe("the mock mode's service worker", () => {
  // `npx msw init mock-public` again after msw is updated (web/.npmrc blocks msw's own postinstall).
  it("is the one of the installed msw", () => {
    expect(committedWorker).toBe(installedWorker);
  });
});
