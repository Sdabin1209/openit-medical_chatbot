import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { SessionSummary } from "../api/types";
import { useSession } from "../auth";

/** Starts a new session and opens it. `className` adds to the button's own (the start screen's large one). */
export function NewSessionButton({ className }: { className?: string }) {
  const { csrf } = useSession();
  const navigate = useNavigate();
  const [state, setState] = useState<"idle" | "starting" | "failed">("idle");
  /** False once the patient has left: a late answer must not pull them back. */
  const here = useRef(false);

  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function start() {
    setState("starting");
    try {
      const { id } = await api<SessionSummary>("/account/sessions", { method: "POST", csrf });
      if (here.current) await navigate(`/sessions/${encodeURIComponent(id)}`);
    } catch {
      setState("failed");
    }
  }

  return (
    <>
      {state === "failed" && <p role="alert">새 문진을 시작하지 못했습니다. 잠시 뒤에 다시 시도해 주세요.</p>}
      <button
        type="button"
        className={className === undefined ? "button" : `button ${className}`}
        disabled={state === "starting"}
        onClick={() => void start()}
      >
        새 문진 시작
      </button>
    </>
  );
}
