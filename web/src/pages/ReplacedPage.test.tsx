import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReplacedPage } from "./ReplacedPage";

const replaceLocation = vi.hoisted(() => vi.fn());
vi.mock("../navigate", () => ({ replaceLocation }));

beforeEach(() => replaceLocation.mockReset());

async function reload(next: string) {
  render(<ReplacedPage next={next} />);
  await userEvent.click(screen.getByRole("button", { name: "새로고침" }));
}

describe("ReplacedPage", () => {
  it("reloads the page the visitor was on", async () => {
    await reload("/sessions?x=1");
    expect(replaceLocation).toHaveBeenCalledWith("/sessions?x=1");
  });

  it("reloads home for a path starting with //", async () => {
    await reload("//elsewhere.example/path");
    expect(replaceLocation).toHaveBeenCalledWith("/");
  });

  it("reloads home for a path that does not start with /", async () => {
    await reload("https://elsewhere.example/");
    expect(replaceLocation).toHaveBeenCalledWith("/");
  });
});
