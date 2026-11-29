const KOREAN_TIME = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  dateStyle: "medium",
  timeStyle: "short",
});

const KOREAN_CLOCK = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", timeStyle: "short" });

/** A moment (ms since the epoch) as a time of day, in Korean time. */
export function kstClock(at: number): string {
  return KOREAN_CLOCK.format(new Date(at));
}

/** A server time (ISO 8601) as the patient reads it: Korean time (requirements §7). */
export function kst(iso: string): string {
  return KOREAN_TIME.format(new Date(iso));
}
