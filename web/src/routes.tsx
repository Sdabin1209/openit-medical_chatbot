import { createBrowserRouter } from "react-router";
import { AuthGate } from "./auth";
import { LoginErrorPage } from "./pages/LoginErrorPage";
import { Shell } from "./pages/Shell";

/** A screen that is still a heading; its content comes in a later task. */
function Heading({ title }: { title: string }) {
  return <h1>{title}</h1>;
}

export const routes = [
  { path: "/login-error", element: <LoginErrorPage /> },
  {
    element: (
      <AuthGate>
        <Shell />
      </AuthGate>
    ),
    children: [
      { path: "/", element: <Heading title="문진 목록" /> },
      { path: "/sessions/:sessionId", element: <Heading title="문진" /> },
      { path: "/sessions/:sessionId/form", element: <Heading title="문진표" /> },
      { path: "/keys", element: <Heading title="API 키" /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
