/**
 * The mock mode in the browser (`npm run dev:mock`): `main.tsx` starts it before the app renders,
 * so the app's first request already meets the fake API.
 */
import { http, passthrough } from "msw";
import { setupWorker } from "msw/browser";
import { handlers, onUnhandledFrame } from "./handlers";
import { takeLogin } from "./store";

/**
 * Page loads (a reload, the login link, the page after logout) go through the worker too: they are
 * the dev server's to answer, not errors.
 */
const pageLoads = http.get("*", ({ request }) =>
  request.mode === "navigate" || (request.headers.get("accept") ?? "").includes("text/html") ? passthrough() : undefined,
);

export async function startMock(): Promise<void> {
  takeLogin();
  await setupWorker(pageLoads, ...handlers).start({ onUnhandledFrame });
}
