import { describe, it, expect } from "vitest";
import { isHalf, lastTuneUpDay, tuneUpKm } from "./tuneup";

describe("tune-up races", () => {
  it("gives the distance of a choice", () => {
    expect(tuneUpKm("10k", null)).toBe(10);
    expect(tuneUpKm("half", 15)).toBe(21.1);
    expect(tuneUpKm("other", 15.04)).toBe(15);
    expect(tuneUpKm("other", null)).toBeNull();
  });
  it("keeps the last two weeks for the goal race", () => {
    expect(lastTuneUpDay("2027-04-11")).toBe("2027-03-28");
    expect(lastTuneUpDay("2027-03-07")).toBe("2027-02-21");
    expect(lastTuneUpDay("2027-01-10")).toBe("2026-12-27");
  });
  it("names a half", () => {
    expect(isHalf(21.1)).toBe(true);
    expect(isHalf(10)).toBe(false);
  });
});
