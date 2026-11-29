/** Names the tab after the screen (WCAG 2.4.2). React puts the element in the head, ahead of index.html's. */
export function PageTitle({ name }: { name: string }) {
  return <title>{`${name} - 문진`}</title>;
}
