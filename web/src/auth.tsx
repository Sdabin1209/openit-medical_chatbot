import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import { ApiProblem, api, setUnauthorizedHandler } from "./api/client";
import type { AccountSessionInfo } from "./api/types";
import { ExpiredPage } from "./pages/ExpiredPage";
import { LoginPage } from "./pages/LoginPage";
import { NotApprovedPage } from "./pages/NotApprovedPage";

export interface Session {
  csrf: string;
  accountUrl: string | null;
}

export const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (session === null) throw new Error("useSession outside AuthGate");
  return session;
}

type State =
  | { kind: "loading" }
  | { kind: "ready"; session: Session }
  | { kind: "login" }
  | { kind: "not-approved" }
  | { kind: "login-service-down" }
  | { kind: "failed" }
  | { kind: "expired" };

const NOT_APPROVED = "/problems/not-approved";
const IDENTITY_UNAVAILABLE = "/problems/identity-unavailable";

async function loadSession(): Promise<State> {
  try {
    const info = await api<AccountSessionInfo>("/account/session");
    return {
      kind: "ready",
      session: { csrf: info.csrf_token, accountUrl: info.account_console_url ?? null },
    };
  } catch (error) {
    if (error instanceof ApiProblem) {
      if (error.status === 401) return { kind: "login" };
      if (error.status === 403 && error.type === NOT_APPROVED) return { kind: "not-approved" };
      if (error.type === IDENTITY_UNAVAILABLE) return { kind: "login-service-down" };
    }
    return { kind: "failed" };
  }
}

/** Decides what the visitor sees from `GET /account/session`; once in, any 401 replaces the whole tree. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const location = useLocation();
  const next = location.pathname + location.search;

  useEffect(() => {
    let current = true;
    void loadSession().then((loaded) => {
      if (current) setState(loaded);
    });
    return () => {
      current = false;
    };
  }, []);

  const loggedIn = state.kind === "ready";
  useEffect(() => {
    if (!loggedIn) return;
    setUnauthorizedHandler(() => setState({ kind: "expired" }));
    return () => setUnauthorizedHandler(null);
  }, [loggedIn]);

  switch (state.kind) {
    case "loading":
      return <p role="status">불러오는 중입니다.</p>;
    case "login":
      return <LoginPage next={next} />;
    case "not-approved":
      return <NotApprovedPage />;
    case "login-service-down":
      return <p role="alert">로그인 서비스에 연결할 수 없습니다. 잠시 뒤에 다시 시도해 주세요.</p>;
    case "failed":
      return <p role="alert">화면을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>;
    case "expired":
      return <ExpiredPage next={next} />;
    case "ready":
      return <SessionContext.Provider value={state.session}>{children}</SessionContext.Provider>;
  }
}
