import { useEffect, useState } from "react";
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

/** The login's coming end, while it is near. `final`: the maximum age, which nothing extends. */
export interface Warning {
  at: number;
  final: boolean;
}

/** How long before the end the patient is warned (WCAG 2.2.1). */
const WARN_MS = 5 * 60_000;

/**
 * A timer does not count the time the computer sleeps and runs late in a hidden tab, so no wait is
 * longer than this, and the clock is read again after each.
 */
const MAX_WAIT_MS = 30_000;

/**
 * Calls `expired` when the server would stop accepting the login, without asking it. Times are of
 * sending, so the screen is never later than the server. The deadline is also checked when the tab
 * is shown or gets the focus. A streaming turn holds the idle limit, never the maximum age.
 * Returns the warning to show, or null.
 */
export function useSessionExpiry(lifetime: Lifetime | null, expired: () => void): Warning | null {
  const [warning, setWarning] = useState<Warning | null>(null);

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
      const idleAt = seenAt + idleMs;
      // A streaming turn is not cut: past the idle limit only the maximum age is left for it,
      // and its end checks again.
      const at = now >= idleAt && expiryHeld() ? endsAt : Math.min(idleAt, endsAt);
      const left = at - now;
      if (left <= 0) {
        over = true;
        expired();
        return;
      }
      const final = at === endsAt;
      setWarning((was) => {
        if (left > WARN_MS) return null;
        return was?.at === at && was.final === final ? was : { at, final };
      });
      const next = left > WARN_MS ? left - WARN_MS : left;
      timer = window.setTimeout(check, Math.min(next, MAX_WAIT_MS));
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

  // A login that is over has no warning left to give.
  return lifetime === null ? null : warning;
}
