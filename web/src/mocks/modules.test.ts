/** The mock layer's modules depend one way: a module used at load time is always initialised. */
import { describe, expect, it } from "vitest";
import scenarios from "./scenarios.ts?raw";
import state from "./state.ts?raw";

const mockImports = (source: string): string[] => [...source.matchAll(/from "(\.\/[^"]+)"/g)].map((m) => m[1]!);

describe("the mock layer's imports", () => {
  it("state imports nothing of the mock layer", () => {
    expect(mockImports(state)).toEqual([]);
  });

  it("scenarios build on state, not on the store that reads them", () => {
    expect(mockImports(scenarios)).toEqual(["./state"]);
  });
});
