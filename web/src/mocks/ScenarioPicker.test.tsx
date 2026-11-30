/** The mock mode's picker: which situation the fake API plays, kept across reloads. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ScenarioPicker } from "./ScenarioPicker";
import { DEFAULT_SCENARIO, scenarios } from "./scenarios";
import { loadState, resetState, saveState } from "./store";

const KEY = "openit-mock";
const picker = () => screen.getByRole("complementary", { name: "가짜 API 상황" });
const choice = () => within(picker()).getByRole("combobox", { name: "상황" });

beforeEach(() => resetState());

describe("ScenarioPicker", () => {
  it("lists every scenario by its label, with the current one chosen", () => {
    saveState(scenarios.ended!.seed());
    render(<ScenarioPicker reload={vi.fn()} />);
    const options = within(choice()).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(Object.values(scenarios).map((s) => s.label));
    expect(options.map((option) => option.getAttribute("value"))).toEqual(Object.keys(scenarios));
    expect(choice()).toHaveValue("ended");
    // Closed, it still says which situation is playing.
    expect(picker().querySelector("summary")).toHaveTextContent(scenarios.ended!.label);
  });

  it("saves the chosen scenario's fresh data and reloads the page", async () => {
    saveState({ ...scenarios.active!.seed(), sessions: [] });
    const reload = vi.fn();
    render(<ScenarioPicker reload={reload} />);
    await userEvent.selectOptions(choice(), "ended");
    // Choosing alone changes nothing: the button does (no change of context on input, WCAG 3.2.2).
    expect(reload).not.toHaveBeenCalled();
    expect(loadState().scenario).toBe("active");
    await userEvent.click(within(picker()).getByRole("button", { name: "바꾸기" }));
    expect(loadState()).toEqual(scenarios.ended!.seed());
    expect(reload).toHaveBeenCalledOnce();
  });

  it("starts the same scenario afresh when it is chosen again", async () => {
    saveState({ ...scenarios.active!.seed(), sessions: [] });
    const reload = vi.fn();
    render(<ScenarioPicker reload={reload} />);
    await userEvent.click(within(picker()).getByRole("button", { name: "바꾸기" }));
    expect(loadState()).toEqual(scenarios.active!.seed());
    expect(reload).toHaveBeenCalledOnce();
  });

  it("falls back to the default scenario for an inherited name in the stored state", () => {
    sessionStorage.setItem(KEY, JSON.stringify({ ...scenarios.ended!.seed(), scenario: "constructor" }));
    expect(loadState()).toEqual(scenarios[DEFAULT_SCENARIO]!.seed());
  });

  it("처음으로 되돌리기 clears the stored state and reloads", async () => {
    saveState(scenarios.active!.seed());
    const reload = vi.fn();
    render(<ScenarioPicker reload={reload} />);
    await userEvent.click(within(picker()).getByRole("button", { name: "처음으로 되돌리기" }));
    expect(sessionStorage.getItem(KEY)).toBeNull();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("has no axe violations, closed and open", async () => {
    const { container } = render(<ScenarioPicker reload={vi.fn()} />);
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
    await userEvent.click(within(picker()).getByText(/가짜 API/, { selector: "summary" }));
    expect(container.querySelector("details")).toHaveAttribute("open");
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
