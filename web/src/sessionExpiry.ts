import { useEffect } from "react";
import { expiryHeld, setActivityListener, setReleaseListener } from "./api/activity";
import { hearOtherTabs, tellOtherTabs } from "./sessionChannel";

/** How long the server will accept the login, in the browser's clock. */
export interface Lifetime {
  login: string;
  idleMs: number;
  /** When the last request that counted as activity was sent. */
  seenAt: number;
  /** When the session reaches its maximum age. */
  endsAt: number;
}

/**
 * Calls `expired` when the server would stop accepting the login, without asking it. Times are of
 * sending, so the screen is never later than the server. A hidden tab's timers run late, so the
 * deadline is checked again when the tab is shown.
 */
export function useSessionExpiry(lifetime: Lifetime | null, expired: () => void): void {
  useEffect(() => {
    if (lifetime === null) return;
    const { login, idleMs, endsAt } = lifetime;
    let seenAt = lifetime.seenAt;
    let timer: number | undefined;
    let over = false;

    const check = () => {
      window.clearTimeout(timer);
      if (over) return;
      const left = Math.min(seenAt + idleMs, endsAt) - Date.now();
      if (left > 0) {
        timer = window.setTimeout(check, left);
      } else if (!expiryHeld()) {
        // A streaming turn is not cut; its end checks again.
        over = true;
        expired();
      }
    };

    setActivityListener((sentAt) => {
      if (sentAt <= seenAt) return;
      seenAt = sentAt;
      tellOtherTabs({ type: "seen", login, at: sentAt });
      check();
    });
    setReleaseListener(check);
    const stopHearing = hearOtherTabs((message) => {
      if (message.type !== "seen" || message.login !== login || message.at <= seenAt) return;
      seenAt = message.at;
      check();
    });
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    tellOtherTabs({ type: "seen", login, at: seenAt });
    check();

    return () => {
      over = true;
      window.clearTimeout(timer);
      setActivityListener(null);
      setReleaseListener(null);
      stopHearing();
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("pageshow", check);
    };
  }, [lifetime, expired]);
}
