import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
// The shared rules first: each screen's own stylesheet, imported with it, comes after and can change them.
import "./styles/tokens.css";
import "./styles/base.css";
import { router } from "./routes";

// `npm run dev:mock` only: the fake API starts before the first request (MSW's documented pattern).
// Vite replaces DEV and MODE, so a build (even `vite build --mode mock`) drops the block and never
// bundles the mock layer.
if (import.meta.env.DEV && import.meta.env.MODE === "mock") {
  const { startMock } = await import("./mocks/browser");
  await startMock();
}

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root");

createRoot(root).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
