/** Opens `url` as a fresh document, dropping the page's memory (the conversation). Apart so tests can stand in for it. */
export function replaceLocation(url: string): void {
  window.location.replace(url);
}
