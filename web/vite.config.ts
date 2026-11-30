import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { LOGIN_MARK } from "./src/mocks/loginMark.ts";

// In development the app (default port 8000) answers the cookie routes.
const APP = "http://127.0.0.1:8000";

/**
 * `next` when it is a path of this site, without a fragment; else `/` (no redirect elsewhere). Read
 * as a browser reads it: "/\t/evil.example" is "//evil.example" once the tab is dropped, and so is
 * "/..//evil.example" once its dot-segments are resolved.
 */
function inside(next: string | null): string {
  if (next === null || !next.startsWith("/")) return "/";
  try {
    const url = new URL(next, "http://x");
    // Dot-segments are resolved: "/.//evil.example" is "//evil.example" now, another site again.
    return url.origin === "http://x" && !url.pathname.startsWith("//") ? url.pathname + url.search : "/";
  } catch {
    return "/";
  }
}

/**
 * Mock mode only: the login link (`/auth/login?next=…`) is a page navigation, which the fake API in
 * the page does not answer. The dev server answers it: back to `next`, marked so that the mock
 * layer counts the visitor as logged in (`takeLogin` in src/mocks/store.ts).
 */
export function mockLogin(): Plugin {
  return {
    name: "openit-mock-login",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = new URL(req.url ?? "/", "http://localhost");
        if (req.method !== "GET" || url.pathname !== "/auth/login") {
          next();
          return;
        }
        res.statusCode = 302;
        res.setHeader("Location", inside(url.searchParams.get("next")) + LOGIN_MARK);
        res.end();
      });
    },
  };
}

export default defineConfig(({ mode, command }) => {
  // `npm run dev:mock`: the fake API (src/mocks) instead of the app, and its service worker. The dev
  // server's only: `vite build --mode mock` is a build like any other.
  const mock = mode === "mock" && command === "serve";
  return {
    plugins: mock ? [react(), mockLogin()] : [react()],
    ...(mock ? { publicDir: "mock-public" } : {}),
    // A data: URI would break the CSP (img-src, font-src fall back to 'self').
    build: { assetsInlineLimit: 0 },
    server: mock ? {} : { proxy: { "/account": APP, "/auth": APP } },
    test: {
      environment: "jsdom",
      setupFiles: ["src/test-setup.ts"],
      restoreMocks: true,
      // Stylesheet tests read the real text (`?raw`); jsdom does no layout.
      css: { include: [/\.css/] },
    },
  };
});
