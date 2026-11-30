import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import { ApiProblem, api, setRefusalHandler, type Refusal } from "./api/client";
import type { AccountSessionInfo } from "./api/types";
import { endLogin, isStaleToken, storedToken } from "./logout";
import { LogoutContext } from "./logoutContext";
import { ExpiredPage } from "./pages/ExpiredPage";
import { LoggingOutPage } from "./pages/LoggingOutPage";
import { LoginPage } from "./pages/LoginPage";
import { LogoutUnconfirmedPage } from "./pages/LogoutUnconfirmedPage";
import { NotApprovedPage } from "./pages/NotApprovedPage";
import { ReplacedPage } from "./pages/ReplacedPage";
import { SignedOutFrame } from "./pages/SignedOutFrame";
import { PageTitle } from "./PageTitle";
import { hearOtherTabs, tellOtherTabs } from "./sessionChannel";
import { useSessionExpiry, type Lifetime } from "./sessionExpiry";
import { SessionWarning } from "./SessionWarning";
import { SessionWarningContext } from "./sessionWarningContext";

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
  | { kind: "replaced" }
  | { kind: "logging-out" }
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
 * the whole tree away, however it is learnt: a refused request (401, approval gone, a newer login),
 * the server's time limits running out, another tab, or a logout started here (ASVS 14.3.1).
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const location = useLocation();
  const next = location.pathname + location.search;

  useEffect(() => {
    let current = true;
    void loadSession().then((loaded) => {
      if (!current) return;
      setState(loaded);
      // Older tabs of another login clear: on a shared PC they must not go on showing its data.
      if (loaded.kind === "ready") tellOtherTabs({ type: "login", login: loaded.session.csrf });
      else if (loaded.kind === "not-approved") tellOtherTabs({ type: "login", login: null });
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

  const warning = useSessionExpiry(lifetime, expired);

  const refused = useCallback(
    (why: Refusal) => {
      if (why === "expired") {
        expired();
        return;
      }
      // The other tabs of this login are refused the same way: they clear now.
      if (login !== null) tellOtherTabs({ type: why === "replaced" ? "replaced" : "expired", login });
      setState({ kind: why });
    },
    [login, expired],
  );

  useEffect(() => {
    if (login === null) return;
    setRefusalHandler(refused);
    return () => setRefusalHandler(null);
  }, [login, refused]);

  const unconfirmed = state.kind === "logout-unconfirmed";
  useEffect(() => {
    if (login === null && !unconfirmed) return;
    return hearOtherTabs((message) => {
      if (message.type === "logout") setState({ kind: "expired" });
      else if (message.type === "expired" && message.login === login) setState({ kind: "expired" });
      else if (message.type === "replaced" && message.login === login) setState({ kind: "replaced" });
      else if (message.type === "login" && login !== null && message.login !== login) setState({ kind: "replaced" });
      else if (message.type === "logout-unconfirmed" && login !== null) {
        setState({ kind: "logout-unconfirmed", csrf: login, stale: false });
      }
    });
  }, [login, unconfirmed]);

  // The screen is cleared before the server is asked: an answer may be long in coming.
  const leave = useCallback((csrf: string | null) => {
    setState({ kind: "logging-out" });
    // The other tabs clear now too; the logout that succeeds tells them so.
    tellOtherTabs({ type: "logout-unconfirmed" });
    void (async () => {
      let token = csrf;
      try {
        token ??= await storedToken();
      } catch {
        // `endLogin` asks again, and handles a login that is gone.
      }
      try {
        await endLogin(token);
      } catch (error) {
        setState({ kind: "logout-unconfirmed", csrf: token, stale: isStaleToken(error) });
      }
    })();
  }, []);

  switch (state.kind) {
    case "loading":
      return (
        <SignedOutFrame>
          <p role="status">불러오는 중입니다.</p>
        </SignedOutFrame>
      );
    case "login":
      return <LoginPage next={next} />;
    case "not-approved":
      return (
        <LogoutContext.Provider value={leave}>
          <NotApprovedPage />
        </LogoutContext.Provider>
      );
    case "login-service-down":
      return (
        <SignedOutFrame>
          <PageTitle name="로그인 서비스 연결 안 됨" />
          <p role="alert">로그인 서비스에 연결할 수 없습니다. 잠시 뒤에 다시 시도해 주세요.</p>
        </SignedOutFrame>
      );
    case "failed":
      return (
        <SignedOutFrame>
          <PageTitle name="화면을 불러오지 못함" />
          <p role="alert">화면을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>
        </SignedOutFrame>
      );
    case "expired":
      return <ExpiredPage next={next} />;
    case "replaced":
      return <ReplacedPage next={next} />;
    case "logging-out":
      return <LoggingOutPage />;
    case "logout-unconfirmed":
      return <LogoutUnconfirmedPage csrf={state.csrf} stale={state.stale} />;
    case "ready":
      return (
        <LogoutContext.Provider value={leave}>
          <SessionContext.Provider value={state.session}>
            <SessionWarningContext.Provider value={warning === null ? "none" : warning.final ? "final" : "extendable"}>
              {warning !== null && <SessionWarning warning={warning} login={state.session.csrf} onReplaced={() => refused("replaced")} />}
              {children}
            </SessionWarningContext.Provider>
          </SessionContext.Provider>
        </LogoutContext.Provider>
      );
  }
}
