/** How close to the end still counts as reading the end, in px. */
const SLACK = 8;

export function isAtBottom(el: { scrollTop: number; clientHeight: number; scrollHeight: number }): boolean {
  return el.scrollHeight - el.scrollTop - el.clientHeight <= SLACK;
}
