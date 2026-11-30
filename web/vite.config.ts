import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { LOGIN_MARK } from "./src/mocks/loginMark.ts";

// In development the app (default port 8000) answers the cookie routes.
const APP = "http://127.0.0.1:8000";

/** `next` when it is a path of this site, without a fragment; else `/` (no redirect elsewhere). */
function inside(next: string | null): string {
  const path = next?.split("#")[0] ?? "";
  return path.startsWith("/") && !path.startsWith("//") && !path.startsWith("/\\") ? path : "/";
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

export default defineConfig(({ mode }) => {
  // `npm run dev:mock`: the fake API (src/mocks) instead of the app, and its service worker.
  const mock = mode === "mock";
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
