import { useState } from "react";
import { api } from "./api/client";
import type { AccountSessionInfo } from "./api/types";
import type { Warning } from "./sessionExpiry";
import { kstClock } from "./time";

interface Props {
  warning: Warning;
  /** The CSRF token of the login this screen was built for. */
  login: string;
  onReplaced(): void;
}

/**
 * Says that the login is about to end, while there is still time to act (WCAG 2.2.1). It takes no
 * focus, so typing goes on. The idle limit can be extended; the maximum age cannot.
 */
export function SessionWarning({ warning, login, onReplaced }: Props) {
  const [failed, setFailed] = useState(false);

  async function goOn() {
    setFailed(false);
    try {
      // The patient's own request counts as activity; the timer hears of it and moves the end.
      const info = await api<AccountSessionInfo>("/account/session");
      // The cookie now holds a newer login: that one was extended, not this screen's.
      if (info.csrf_token !== login) onReplaced();
    } catch {
      setFailed(true);
    }
  }

  const when = kstClock(warning.at);
  return (
    <div className="session-warning">
      <p role="alert">
        {warning.final
          ? `${when}에 로그인이 끝나고 화면의 내용이 지워집니다. 보안을 위한 제한이라 연장할 수 없습니다. 쓰던 말은 그 전에 보내거나 복사해 두세요.`
          : `${when}에 로그인이 끝나고 화면의 내용이 지워집니다. 계속 쓰려면 「계속 이용」을 눌러 주세요.`}
      </p>
      <p role="status">{failed && "연장하지 못했습니다. 다시 눌러 주세요."}</p>
      {!warning.final && (
        <button type="button" className="button" onClick={() => void goOn()}>
          계속 이용
        </button>
      )}
    </div>
  );
}
