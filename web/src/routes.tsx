import { createBrowserRouter } from "react-router";
import { AuthGate } from "./auth";
import { PageTitle } from "./PageTitle";
import { LoginErrorPage } from "./pages/LoginErrorPage";
import { FormPage } from "./pages/FormPage";
import { KeysPage } from "./pages/KeysPage";
import { SessionPage } from "./pages/SessionPage";
import { SessionsPage } from "./pages/SessionsPage";
import { Shell } from "./pages/Shell";
import { SignedOutFrame } from "./pages/SignedOutFrame";

/**
 * React Router's own error and not-found screens are English; these are ours. Inside the shell the
 * shell's main holds it; the error screen replaces the shell, so it brings the signed-out frame.
 */
function Problem({ name, title, text }: { name: string; title: string; text: string }) {
  return (
    <>
      <PageTitle name={name} />
      <h1>{title}</h1>
      <p>{text}</p>
      <a href="/">문진 목록으로</a>
    </>
  );
}

const failure = (
  <SignedOutFrame>
    <Problem name="문제가 생김" title="문제가 생겼습니다" text="화면을 표시하지 못했습니다. 페이지를 새로고침해 주세요." />
  </SignedOutFrame>
);

export const routes = [
  { path: "/login-error", element: <LoginErrorPage />, errorElement: failure },
  {
    errorElement: failure,
    element: (
      <AuthGate>
        <Shell />
      </AuthGate>
    ),
    children: [
      { path: "/", element: <SessionsPage /> },
      { path: "/sessions/:sessionId", element: <SessionPage /> },
      { path: "/sessions/:sessionId/form", element: <FormPage /> },
      { path: "/keys", element: <KeysPage /> },
      { path: "*", element: <Problem name="찾을 수 없는 화면" title="찾을 수 없는 화면입니다" text="주소를 확인해 주세요." /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
