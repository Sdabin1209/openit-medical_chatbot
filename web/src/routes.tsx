import { createBrowserRouter } from "react-router";
import { AuthGate } from "./auth";
import { LoginErrorPage } from "./pages/LoginErrorPage";
import { FormPage } from "./pages/FormPage";
import { SessionPage } from "./pages/SessionPage";
import { Shell } from "./pages/Shell";

/** A screen that is still a heading; its content comes in a later task. */
function Heading({ title }: { title: string }) {
  return <h1>{title}</h1>;
}

/** React Router's own error and not-found screens are English; these are ours. */
function Problem({ title, text }: { title: string; text: string }) {
  return (
    <main className="page page--narrow">
      <h1>{title}</h1>
      <p>{text}</p>
      <a href="/">문진 목록으로</a>
    </main>
  );
}

const failure = <Problem title="문제가 생겼습니다" text="화면을 표시하지 못했습니다. 페이지를 새로고침해 주세요." />;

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
      { path: "/", element: <Heading title="문진 목록" /> },
      { path: "/sessions/:sessionId", element: <SessionPage /> },
      { path: "/sessions/:sessionId/form", element: <FormPage /> },
      { path: "/keys", element: <Heading title="API 키" /> },
      { path: "*", element: <Problem title="찾을 수 없는 화면입니다" text="주소를 확인해 주세요." /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
