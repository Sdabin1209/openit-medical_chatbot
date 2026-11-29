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
 * A timer does not count the time the computer sleeps and runs late in a hidden tab, so no wait is
 * longer than this, and the clock is read again after each.
 */
const MAX_WAIT_MS = 30_000;

/**
 * Calls `expired` when the server would stop accepting the login, without asking it. Times are of
 * sending, so the screen is never later than the server. The deadline is also checked when the tab
 * is shown or gets the focus. A streaming turn holds the idle limit, never the maximum age.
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
      const now = Date.now();
      const left = Math.min(seenAt + idleMs, endsAt) - now;
      if (left > 0) {
        timer = window.setTimeout(check, Math.min(left, MAX_WAIT_MS));
      } else if (now >= endsAt || !expiryHeld()) {
        over = true;
        expired();
      } else {
        // A streaming turn is not cut; its end checks again, and the maximum age still holds.
        timer = window.setTimeout(check, Math.min(endsAt - now, MAX_WAIT_MS));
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
    window.addEventListener("focus", check);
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
      window.removeEventListener("focus", check);
    };
  }, [lifetime, expired]);
}
