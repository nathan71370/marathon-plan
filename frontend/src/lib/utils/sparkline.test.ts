import { describe, it, expect } from "vitest";
import { sparklinePath, normalize } from "./sparkline";

describe("normalize", () => {
  it("maps values to 0..1", () => {
    expect(normalize([1, 3, 5])).toEqual([0, 0.5, 1]);
  });
  it("returns 0.5 for all-equal series", () => {
    expect(normalize([2, 2, 2])).toEqual([0.5, 0.5, 0.5]);
  });
  it("returns [] for empty", () => {
    expect(normalize([])).toEqual([]);
  });
});

describe("sparklinePath", () => {
  it("builds an SVG path command string", () => {
    const p = sparklinePath([1, 2, 3], 100, 20);
    expect(p.startsWith("M")).toBe(true);
    expect(p.split(" ").length).toBeGreaterThan(2);
  });
  it("returns empty string for < 2 points", () => {
    expect(sparklinePath([1], 100, 20)).toBe("");
    expect(sparklinePath([], 100, 20)).toBe("");
  });
});
