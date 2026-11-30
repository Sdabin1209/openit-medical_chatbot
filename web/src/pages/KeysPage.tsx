import { useEffect, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { useSearchParams } from "react-router";
import { ApiProblem, api } from "../api/client";
import type { ApiKeyView, IssuedKey } from "../api/types";
import { useSession } from "../auth";
import { ConfirmDialog } from "../ConfirmDialog";
import { PageTitle } from "../PageTitle";
import { loginHref } from "./loginLink";
import { kst } from "../time";
import "./pages.css";

const KEY_LIMIT = "/problems/api-key-limit";
const REAUTHENTICATION = "/problems/reauthentication-required";
const MAX_LABEL = 64;
/** Marks the way back from the login asked for before a key is issued. */
const AGAIN = "again";

type Load = { kind: "loading" } | { kind: "ready"; keys: ApiKeyView[] } | { kind: "failed" };

/** The outcome of a copy, said beside the button that was pressed. */
interface Copied {
  from: "secret" | "list";
  text: string;
}

const CLIENT_ID = "클라이언트 ID";

/** What the patient was shown when a key was issued. It lives in this component's state only. */
interface Secret {
  clientId: string;
  label: string;
  secret: string;
}

/** The patient's API keys: list, issue (the secret shows once), revoke. */
export function KeysPage() {
  const { csrf, accountUrl } = useSession();
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [label, setLabel] = useState("");
  const [issuing, setIssuing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [revokeProblem, setRevokeProblem] = useState<string | null>(null);
  const [secret, setSecret] = useState<Secret | null>(null);
  const [copied, setCopied] = useState<Copied | null>(null);
  const [asking, setAsking] = useState<ApiKeyView | null>(null);
  const [revoking, setRevoking] = useState(false);
  const [removed, setRemoved] = useState(0);
  const listHeading = useRef<HTMLHeadingElement>(null);
  const secretHeading = useRef<HTMLHeadingElement>(null);
  const labelBox = useRef<HTMLInputElement>(null);
  const [params] = useSearchParams();
  /** True until a key is issued, after the login that issuing asked for. */
  const [returned, setReturned] = useState(() => params.has(AGAIN));

  useEffect(() => {
    let current = true;
    api<ApiKeyView[]>("/account/api-keys")
      .then((keys) => current && setLoad({ kind: "ready", keys }))
      .catch(() => current && setLoad({ kind: "failed" }));
    return () => {
      current = false;
    };
  }, []);

  // The patient came back to press "issue" again: the name box says why.
  useEffect(() => {
    if (params.has(AGAIN)) labelBox.current?.focus();
  }, [params]);

  useEffect(() => {
    if (removed > 0) listHeading.current?.focus();
  }, [removed]);

  useEffect(() => {
    if (secret !== null) secretHeading.current?.focus();
  }, [secret]);

  // A browser may keep a left page whole and show it again on "back". The secret goes before
  // that, drawn at once: the page is frozen right after this event (ASVS 14.3.1).
  useEffect(() => {
    const forget = () => flushSync(() => setSecret(null));
    window.addEventListener("pagehide", forget);
    return () => window.removeEventListener("pagehide", forget);
  }, []);

  async function issue(event: FormEvent) {
    event.preventDefault();
    if (issuing || load.kind !== "ready") return;
    setProblem(null);
    const name = label.trim();
    if (name.length === 0 || name.length > MAX_LABEL) {
      setProblem("이름은 1자에서 64자 사이로 적어 주세요.");
      labelBox.current?.focus();
      return;
    }
    setIssuing(true);
    try {
      const issued = await api<IssuedKey>("/account/api-keys", {
        method: "POST",
        body: { label: name },
        csrf,
      });
      const { secret: value, ...view } = issued;
      setSecret({ clientId: view.client_id, label: view.label, secret: value });
      setCopied(null);
      setLabel("");
      setReturned(false);
      setLoad((was) => (was.kind === "ready" ? { kind: "ready", keys: [...was.keys, view] } : was));
    } catch (error) {
      if (error instanceof ApiProblem && error.type === REAUTHENTICATION) {
        // The name is not carried: it would end up in addresses and their logs.
        window.location.assign(loginHref(`/keys?${AGAIN}=1`));
        return;
      }
      if (error instanceof ApiProblem && error.type === KEY_LIMIT) {
        setProblem("키를 더 만들 수 없습니다. 쓰지 않는 키를 폐기한 뒤에 다시 시도해 주세요.");
      } else {
        setProblem(
          "키를 만들지 못했습니다. 아래 목록에 방금 적은 이름의 키가 있으면 비밀값을 받지 못한 것이니 폐기해 주세요. 잠시 뒤에 다시 시도해 주세요.",
        );
      }
      // The key may have been made although its answer was lost: it has to be seen to be revoked.
      await reload();
    } finally {
      setIssuing(false);
    }
  }

  async function reload() {
    try {
      const keys = await api<ApiKeyView[]>("/account/api-keys");
      setLoad({ kind: "ready", keys });
    } catch {
      // The list shown stays.
    }
  }

  async function copy(value: string, done: string, from: Copied["from"]) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied({ from, text: done });
    } catch {
      setCopied({ from, text: "복사하지 못했습니다. 직접 선택해 복사해 주세요." });
    }
  }

  const copyId = (id: string, from: Copied["from"]) => void copy(id, `${CLIENT_ID}를 복사했습니다.`, from);

  async function revoke(key: ApiKeyView) {
    setRevoking(true);
    setRevokeProblem(null);
    try {
      try {
        await api(`/account/api-keys/${encodeURIComponent(key.client_id)}`, { method: "DELETE", csrf });
      } catch (error) {
        // Already gone (revoked elsewhere): the list should say so too.
        if (!(error instanceof ApiProblem && error.status === 404)) throw error;
      }
      setSecret((shown) => (shown?.clientId === key.client_id ? null : shown));
      setLoad((was) =>
        was.kind === "ready" ? { kind: "ready", keys: was.keys.filter((k) => k.client_id !== key.client_id) } : was,
      );
      setRemoved((n) => n + 1);
    } catch {
      setRevokeProblem("키를 폐기하지 못했습니다. 잠시 뒤에 다시 시도해 주세요.");
    } finally {
      setRevoking(false);
      setAsking(null);
    }
  }

  /** Why the issue button waits (it keeps its focus, so it says why), or null while it works. */
  const issueWait = issuing
    ? "키를 만드는 중입니다."
    : load.kind === "loading"
      ? "키 목록을 불러오는 중입니다."
      : load.kind === "failed"
        ? "키 목록을 불러오지 못해 발급할 수 없습니다."
        : null;

  return (
    <>
      <PageTitle name="API 키" />
      <h1>API 키</h1>
      <p>
        비밀번호를 바꿔도 만들어 둔 키는 그대로 남습니다. 키가 새어 나갔다면 아래에서 폐기하세요.
      </p>
      <p>
        OTP는 계정 설정에서 켭니다. OTP를 지운 뒤에는 다른 기기에 남은 로그인이 없도록 계정 설정의 기기 목록에서
        로그아웃하세요.{" "}
        {accountUrl !== null && <a href={accountUrl}>계정 설정으로 가기</a>}
      </p>

      {returned && (
        <p id="key-returned">보안을 위해 다시 로그인했습니다. 키 이름을 적고 「키 발급」을 다시 눌러 주세요.</p>
      )}

      <form className="key-form" onSubmit={(event) => void issue(event)} noValidate>
        <label htmlFor="key-label">키 이름 (1자에서 64자)</label>
        <input
          id="key-label"
          ref={labelBox}
          type="text"
          value={label}
          maxLength={MAX_LABEL}
          autoComplete="off"
          aria-describedby={problem !== null ? "key-problem" : returned ? "key-returned" : undefined}
          onChange={(event) => setLabel(event.target.value)}
        />
        <button
          type="submit"
          className="button"
          aria-disabled={issueWait !== null}
          aria-describedby={issueWait === null ? undefined : "key-issue-wait"}
        >
          키 발급
        </button>
        {issueWait !== null && (
          <span id="key-issue-wait" hidden>
            {issueWait}
          </span>
        )}
      </form>
      {problem !== null && (
        <p id="key-problem" role="alert">
          {problem}
        </p>
      )}

      {secret !== null && (
        <section className="secret" aria-labelledby="secret-title">
          <h2 id="secret-title" ref={secretHeading} tabIndex={-1}>
            새 키의 비밀값
          </h2>
          <p>
            「{secret.label}」 키입니다. 프로그램이 접속하려면 {CLIENT_ID}와 비밀값이 모두 필요합니다. 비밀값은 지금 한 번만
            보이니 안전한 곳에 복사해 두세요. {CLIENT_ID}는 아래 목록에서 다시 볼 수 있습니다.
          </p>
          <dl className="key-values">
            <dt>{CLIENT_ID}</dt>
            <dd>
              <code className="key-value key-id">{secret.clientId}</code>
              <button type="button" className="button button--quiet" onClick={() => copyId(secret.clientId, "secret")}>
                {CLIENT_ID} 복사
              </button>
            </dd>
            <dt>비밀값</dt>
            <dd>
              <code className="key-value secret-value">{secret.secret}</code>
              <button
                type="button"
                className="button"
                onClick={() => void copy(secret.secret, "비밀값을 복사했습니다.", "secret")}
              >
                비밀값 복사
              </button>
            </dd>
          </dl>
          <div className="row-actions">
            <button type="button" className="button button--quiet" onClick={() => {
                setSecret(null);
                setCopied(null);
                labelBox.current?.focus();
              }}
            >
              닫기
            </button>
          </div>
          <p role="status">{copied?.from === "secret" && copied.text}</p>
        </section>
      )}

      <h2 ref={listHeading} tabIndex={-1}>
        발급한 키
      </h2>
      {revokeProblem !== null && <p role="alert">{revokeProblem}</p>}
      <p role="status">{copied?.from === "list" && copied.text}</p>
      {load.kind === "loading" && <p role="status">불러오는 중입니다.</p>}
      {load.kind === "failed" && <p role="alert">키 목록을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>}
      {load.kind === "ready" && load.keys.length === 0 && <p>발급한 키가 없습니다.</p>}
      {load.kind === "ready" && load.keys.length > 0 && (
        <ul className="rows">
          {load.keys.map((key) => (
            <li key={key.client_id} className="row">
              <p className="row-title">
                <strong>{key.label}</strong>
                <time dateTime={key.created_at}>{kst(key.created_at)}</time>
              </p>
              <p className="row-meta">
                {CLIENT_ID} <code className="key-id">{key.client_id}</code>
              </p>
              <div className="row-actions">
                <button type="button" className="button button--quiet" onClick={() => copyId(key.client_id, "list")}>
                  {CLIENT_ID} 복사<span className="visually-hidden"> ({key.label})</span>
                </button>
                <button type="button" className="button button--quiet" onClick={() => setAsking(key)}>
                  폐기<span className="visually-hidden"> ({key.label})</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {asking !== null && (
        <ConfirmDialog
          title="이 키를 폐기할까요?"
          confirmLabel="폐기"
          busy={revoking}
          onConfirm={() => void revoke(asking)}
          onCancel={() => setAsking(null)}
        >
          <p>「{asking.label}」 키를 쓰는 프로그램은 더 이상 접속할 수 없고, 되돌릴 수 없습니다.</p>
        </ConfirmDialog>
      )}
    </>
  );
}
