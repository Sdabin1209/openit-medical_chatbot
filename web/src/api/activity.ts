/**
 * What the expiry timer learns from the requests the screen makes anyway. Nothing here asks the
 * server: a request made only to look would itself count as activity and keep the login alive.
 */

let listener: ((sentAt: number) => void) | null = null;
let onRelease: (() => void) | null = null;
let holds = 0;

/** Hears when a request that the server counts as activity was sent. */
export function setActivityListener(handler: ((sentAt: number) => void) | null): void {
  listener = handler;
}

/**
 * A response to a request sent at `sentAt`. The server counts one as activity once the session
 * has passed: only the `/account` routes, and not when it refused the session (401, 403) or
 * could not check it (5xx).
 */
export function answered(path: string, status: number, sentAt: number): void {
  if (!path.startsWith("/account/")) return;
  if (status >= 500 || status === 401 || status === 403) return;
  listener?.(sentAt);
}

/** Hears when the last hold on the timer ends. */
export function setReleaseListener(handler: (() => void) | null): void {
  onRelease = handler;
}

/** Keeps the expiry timer from clearing the screen while a turn streams; call the result when it ends. */
export function holdExpiry(): () => void {
  holds += 1;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    holds -= 1;
    if (holds === 0) onRelease?.();
  };
}

export const expiryHeld = (): boolean => holds > 0;
