/**
 * What one tab tells the others about the login they share, so that none of them goes on showing
 * it after it ended (ASVS 14.3.1). A BroadcastChannel reaches only this origin. `login` is the
 * session's CSRF token: it tells a login from the one that replaced it. A `login` message says a
 * tab loaded that login (null: one not approved), so older tabs of another login clear.
 */
export type TabMessage =
  | { type: "logout" }
  | { type: "logout-unconfirmed" }
  | { type: "expired"; login: string }
  | { type: "replaced"; login: string }
  | { type: "login"; login: string | null }
  | { type: "seen"; login: string; at: number };

const NAME = "openit-session";

let channel: BroadcastChannel | null = null;

function open(): BroadcastChannel | null {
  if (typeof BroadcastChannel !== "function") return null;
  channel ??= new BroadcastChannel(NAME);
  return channel;
}

/** The message `data` is, or null for anything else. */
function read(data: unknown): TabMessage | null {
  if (typeof data !== "object" || data === null) return null;
  const { type, login, at } = data as Record<string, unknown>;
  if (type === "logout" || type === "logout-unconfirmed") return { type };
  if (type === "login" && (typeof login === "string" || login === null)) return { type, login };
  if (typeof login !== "string") return null;
  if (type === "expired" || type === "replaced") return { type, login };
  if (type === "seen" && typeof at === "number") return { type, login, at };
  return null;
}

export function tellOtherTabs(message: TabMessage): void {
  open()?.postMessage(message);
}

/** Hears the other tabs (never this one) until the returned function is called. */
export function hearOtherTabs(handler: (message: TabMessage) => void): () => void {
  const shared = open();
  if (shared === null) return () => undefined;
  const listener = (event: MessageEvent<unknown>) => {
    const message = read(event.data);
    if (message !== null) handler(message);
  };
  shared.addEventListener("message", listener);
  return () => shared.removeEventListener("message", listener);
}
