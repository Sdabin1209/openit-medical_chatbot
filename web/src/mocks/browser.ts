/**
 * The mock mode in the browser (`npm run dev:mock`): `main.tsx` starts it before the app renders,
 * so the app's first request already meets the fake API.
 */
import { setupWorker } from "msw/browser";
import { createElement } from "react";
import { createRoot } from "react-dom/client";
import { handlers, onUnhandledFrame, pageLoads } from "./handlers";
import { ScenarioPicker } from "./ScenarioPicker";
import { takeLogin } from "./store";

/** The picker in a root of its own, beside the app's: the app's tree stays as in production. */
function showPicker(): void {
  const host = document.createElement("div");
  host.id = "mock-picker";
  document.body.append(host);
  createRoot(host).render(createElement(ScenarioPicker));
}

export async function startMock(): Promise<void> {
  takeLogin();
  await setupWorker(pageLoads, ...handlers).start({ onUnhandledFrame });
  showPicker();
}
