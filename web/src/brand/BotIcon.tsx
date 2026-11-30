import "./brand.css";

type BotIconProps = {
  /** Sets the size, with the size tokens (--avatar-size, --start-icon-size). The SVG carries no
      width or height of its own: the stylesheets load before the app draws, so none is needed. */
  className?: string;
};

/** The counselor's face on an accent disc: the chat avatar, the start screen, the favicon's
    original. Decoration only; whatever it stands beside says what it is. The disc and the eyes
    take `color` (the accent unless a class changes it), the face the accent's text colour. */
export function BotIcon({ className }: BotIconProps) {
  return (
    <svg
      className={className ? `bot-icon ${className}` : "bot-icon"}
      viewBox="-7 -7 38 38"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="12" cy="12" r="19" fill="currentColor" />
      <g className="bot-icon-face">
        <circle cx="12" cy="2.2" r="1.2" />
        <rect x="11.2" y="2.2" width="1.6" height="3" />
        <rect x="3" y="5" width="18" height="13" rx="5" />
        <path d="M8 18 6.5 21.2 11 18Z" />
      </g>
      <circle cx="9" cy="11.5" r="1.5" fill="currentColor" />
      <circle cx="15" cy="11.5" r="1.5" fill="currentColor" />
    </svg>
  );
}
