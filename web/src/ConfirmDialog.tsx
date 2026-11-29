import { useEffect, useRef, type ReactNode } from "react";

interface Props {
  title: string;
  confirmLabel: string;
  /** True while the confirmed work runs: both buttons wait. */
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children: ReactNode;
}

/**
 * A question the patient must answer before something is lost. The native modal dialog traps focus and
 * closes on Escape; it adds no style element, which the page's CSP would refuse. Mount it to ask, unmount to end.
 */
export function ConfirmDialog({ title, confirmLabel, busy, onConfirm, onCancel, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const element = dialog.current;
    if (element === null) return;
    const opener = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      // Back to what opened the question, unless that is gone (a deleted row): the caller then places focus.
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className="confirm"
      aria-labelledby="confirm-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2 id="confirm-title">{title}</h2>
      <div>{children}</div>
      <div className="confirm-actions">
        <button type="button" className="button button--quiet" disabled={busy} onClick={onCancel}>
          취소
        </button>
        <button type="button" className="button" disabled={busy} onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
