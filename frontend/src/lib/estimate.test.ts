import { describe, it, expect } from "vitest";
import { gapParts, series, side } from "./estimate";
import { fr } from "./i18n/fr";
import { en } from "./i18n/en";

describe("estimate", () => {
  it("rounds gaps to ten seconds", () => {
    expect(gapParts(-234)).toEqual({ min: 3, s: 50 });
    expect(gapParts(44)).toEqual({ min: 0, s: 40 });
    expect(gapParts(120)).toEqual({ min: 2, s: 0 });
  });
  it("tells faster from slower", () => {
    expect(side(13300, 13500)).toBe(-1);
    expect(side(13700, 13500)).toBe(1);
    expect(side(13505, 13500)).toBe(0);
  });
  it("keeps the weeks that have a figure", () => {
    expect(series([{ week_number: 1, estimate_s: null }, { week_number: 2, estimate_s: 13400 }])).toEqual([13400]);
  });
  it("writes gaps in both languages", () => {
    expect(fr.estimate.gap(3, 50)).toBe("3 min 50 s");
    expect(fr.estimate.gap(2, 0)).toBe("2 min");
    expect(en.estimate.gap(0, 40)).toBe("40 s");
  });
});
