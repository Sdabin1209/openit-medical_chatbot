/**
 * The mock mode's picker (`npm run dev:mock` only): which situation the fake API plays. A change
 * reloads the page, because the app reads the login once, when it starts.
 */
import { useId, useState } from "react";
import { scenarios, type ScenarioId } from "./scenarios";
import { loadState, resetState, saveState } from "./store";
import "./ScenarioPicker.css";

interface Props {
  /** Reloads the page; the tests pass their own. */
  reload?: () => void;
}

export function ScenarioPicker({ reload = () => window.location.reload() }: Props) {
  const current = loadState().scenario;
  const [chosen, setChosen] = useState<ScenarioId>(current);
  const select = useId();

  return (
    <aside className="mock-picker" aria-label="가짜 API 상황">
      <details>
        <summary>가짜 API: {scenarios[current]?.label}</summary>
        {/* Choosing alone changes nothing; the button does (WCAG 3.2.2). The data starts afresh. */}
        <form
          className="mock-picker-form"
          onSubmit={(event) => {
            event.preventDefault();
            saveState(scenarios[chosen]!.seed());
            reload();
          }}
        >
          <label htmlFor={select}>상황</label>
          <select id={select} value={chosen} onChange={(event) => setChosen(event.target.value)}>
            {Object.entries(scenarios).map(([id, scenario]) => (
              <option key={id} value={id}>
                {scenario.label}
              </option>
            ))}
          </select>
          <button type="submit" className="button">
            바꾸기
          </button>
          <button
            type="button"
            className="button button--quiet"
            onClick={() => {
              resetState();
              reload();
            }}
          >
            처음으로 되돌리기
          </button>
        </form>
      </details>
    </aside>
  );
}
