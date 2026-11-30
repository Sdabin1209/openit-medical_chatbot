import { useContext, useEffect, useId, useRef, type ReactNode } from "react";
import { SessionWarningContext } from "./sessionWarningContext";
import "./ConfirmDialog.css";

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
  /** True once this component ends the dialog itself, so its own close is not mistaken for the patient's. */
  const ending = useRef(false);
  const id = useId();
  const warning = useContext(SessionWarningContext);
  const cancel = useRef(onCancel);
  useEffect(() => {
    cancel.current = onCancel;
  });

  // A modal makes the page behind it inert, the expiry warning's button too: a question that was open
  // when that warning appeared gives way to it, unless work it started is still running. One asked
  // afterwards stays (the patient chose it), and the final warning has no button to reach.
  const extendable = warning === "extendable";
  const wasExtendable = useRef(extendable);
  useEffect(() => {
    if (extendable && !wasExtendable.current && !busy) cancel.current();
    wasExtendable.current = extendable;
  }, [extendable, busy]);

  useEffect(() => {
    const element = dialog.current;
    if (element === null) return;
    const opener = document.activeElement;
    ending.current = false;
    element.showModal();
    return () => {
      ending.current = true;
      element.close();
      // Back to what opened the question, unless that is gone (a deleted row): the caller then places focus.
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className="confirm"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-body`}
      onClose={(event) => {
        if (ending.current) return;
        // Closed some other way (a second Escape): keep it while work runs, otherwise it is a cancel.
        if (busy) event.currentTarget.showModal();
        else onCancel();
      }}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2 id={`${id}-title`}>{title}</h2>
      <div id={`${id}-body`}>{children}</div>
      {/* Why the buttons wait; each button points here while they do. */}
      {busy && (
        <p id={`${id}-busy`} className="confirm-busy">
          처리하는 중입니다.
        </p>
      )}
      <div className="confirm-actions">
        <button
          type="button"
          className="button button--quiet"
          aria-disabled={busy}
          aria-describedby={busy ? `${id}-busy` : undefined}
          onClick={() => !busy && onCancel()}
        >
          취소
        </button>
        <button
          type="button"
          className="button"
          aria-disabled={busy}
          aria-describedby={busy ? `${id}-busy` : undefined}
          onClick={() => !busy && onConfirm()}
        >
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
