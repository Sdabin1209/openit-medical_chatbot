import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the app (default port 8000) answers the cookie routes.
const APP = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  // A data: URI would break the CSP (img-src, font-src fall back to 'self').
  build: { assetsInlineLimit: 0 },
  server: { proxy: { "/account": APP, "/auth": APP } },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test-setup.ts"],
    restoreMocks: true,
    // Stylesheet tests read the real text (`?raw`); jsdom does no layout.
    css: { include: [/\.css/] },
  },
});
