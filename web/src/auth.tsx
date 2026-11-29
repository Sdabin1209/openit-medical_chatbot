import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import { ApiProblem, api, setUnauthorizedHandler } from "./api/client";
import type { AccountSessionInfo } from "./api/types";
import { isStaleToken } from "./logout";
import { LogoutFailedContext, type FailedLogout } from "./logoutFailed";
import { ExpiredPage } from "./pages/ExpiredPage";
import { LoginPage } from "./pages/LoginPage";
import { LogoutUnconfirmedPage } from "./pages/LogoutUnconfirmedPage";
import { NotApprovedPage } from "./pages/NotApprovedPage";
import { PageTitle } from "./PageTitle";
import { hearOtherTabs, tellOtherTabs } from "./sessionChannel";
import { useSessionExpiry, type Lifetime } from "./sessionExpiry";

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
  | { kind: "ready"; session: Session; lifetime: Lifetime }
  | { kind: "login" }
  | { kind: "not-approved" }
  | { kind: "login-service-down" }
  | { kind: "failed" }
  | { kind: "expired" }
  | { kind: "logout-unconfirmed"; csrf: string | null; stale: boolean };

const NOT_APPROVED = "/problems/not-approved";
const IDENTITY_UNAVAILABLE = "/problems/identity-unavailable";

async function loadSession(): Promise<State> {
  const sentAt = Date.now();
  try {
    const info = await api<AccountSessionInfo>("/account/session");
    return {
      kind: "ready",
      session: { csrf: info.csrf_token, accountUrl: info.account_console_url ?? null },
      lifetime: {
        login: info.csrf_token,
        idleMs: info.idle_timeout_seconds * 1000,
        seenAt: sentAt,
        endsAt: sentAt + info.expires_in_seconds * 1000,
      },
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

/**
 * Decides what the visitor sees from `GET /account/session`. Once in, the end of the login takes
 * the whole tree away, however it is learnt: a 401, the server's time limits running out, a logout
 * in another tab, or a logout the server did not confirm (ASVS 14.3.1).
 */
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

  const lifetime = state.kind === "ready" ? state.lifetime : null;
  const login = lifetime?.login ?? null;

  const expired = useCallback(() => {
    if (login !== null) tellOtherTabs({ type: "expired", login });
    setState({ kind: "expired" });
  }, [login]);

  useSessionExpiry(lifetime, expired);

  useEffect(() => {
    if (login === null) return;
    setUnauthorizedHandler(expired);
    return () => setUnauthorizedHandler(null);
  }, [login, expired]);

  const unconfirmed = state.kind === "logout-unconfirmed";
  useEffect(() => {
    if (login === null && !unconfirmed) return;
    return hearOtherTabs((message) => {
      if (message.type === "logout") setState({ kind: "expired" });
      else if (message.type === "expired" && message.login === login) setState({ kind: "expired" });
      else if (message.type === "logout-unconfirmed" && login !== null) {
        setState({ kind: "logout-unconfirmed", csrf: login, stale: false });
      }
    });
  }, [login, unconfirmed]);

  const logoutFailed = useCallback(({ csrf, error }: FailedLogout) => {
    tellOtherTabs({ type: "logout-unconfirmed" });
    setState({ kind: "logout-unconfirmed", csrf, stale: isStaleToken(error) });
  }, []);

  switch (state.kind) {
    case "loading":
      return <p role="status">불러오는 중입니다.</p>;
    case "login":
      return <LoginPage next={next} />;
    case "not-approved":
      return (
        <LogoutFailedContext.Provider value={logoutFailed}>
          <NotApprovedPage />
        </LogoutFailedContext.Provider>
      );
    case "login-service-down":
      return (
        <>
          <PageTitle name="로그인 서비스 연결 안 됨" />
          <p role="alert">로그인 서비스에 연결할 수 없습니다. 잠시 뒤에 다시 시도해 주세요.</p>
        </>
      );
    case "failed":
      return (
        <>
          <PageTitle name="화면을 불러오지 못함" />
          <p role="alert">화면을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>
        </>
      );
    case "expired":
      return <ExpiredPage next={next} />;
    case "logout-unconfirmed":
      return <LogoutUnconfirmedPage csrf={state.csrf} stale={state.stale} />;
    case "ready":
      return (
        <LogoutFailedContext.Provider value={logoutFailed}>
          <SessionContext.Provider value={state.session}>{children}</SessionContext.Provider>
        </LogoutFailedContext.Provider>
      );
  }
}
