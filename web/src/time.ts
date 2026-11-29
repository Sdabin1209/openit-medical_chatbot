const KOREAN_TIME = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  dateStyle: "medium",
  timeStyle: "short",
});

/** A server time (ISO 8601) as the patient reads it: Korean time (requirements §7). */
export function kst(iso: string): string {
  return KOREAN_TIME.format(new Date(iso));
}
