import { describe, it, expect } from "vitest";
import {
  earliestRaceDate, emptyForm, firstInvalidStep, goalPaceS, stepErrors, toggleDay, toRequest, withDefaults,
  type WizardForm,
} from "./wizard";

const TODAY = "2026-12-13";
const valid = (): WizardForm => ({
  ...emptyForm(),
  raceName: " Paris Marathon ",
  raceDate: "2027-04-11",
  goalTimeS: 3 * 3600 + 45 * 60,
  weeklyKm: 35,
  hrMax: 188,
});

describe("wizard validation", () => {
  it("accepts a complete form", () => {
    expect(firstInvalidStep(valid(), TODAY)).toBeNull();
  });
  it("wants the race at least 8 weeks away", () => {
    expect(earliestRaceDate(TODAY)).toBe("2027-02-07");
    expect(stepErrors(1, { ...valid(), raceDate: "2027-02-06" }, TODAY).raceDate).toBe("dateSoon");
    expect(stepErrors(1, { ...valid(), raceDate: "2027-02-07" }, TODAY).raceDate).toBeUndefined();
  });
  it("checks the custom distance and the goal time", () => {
    expect(stepErrors(1, { ...valid(), distance: "other", customKm: 2 }, TODAY).customKm).toBe("customKm");
    expect(stepErrors(1, { ...valid(), goalTimeS: null }, TODAY).goalTime).toBe("goalTime");
    expect(stepErrors(1, { ...valid(), goal: "finish", goalTimeS: null }, TODAY)).toEqual({});
  });
  it("checks fitness and availability", () => {
    expect(stepErrors(2, { ...valid(), hrMax: 100 }).hrMax).toBe("hrMax");
    expect(stepErrors(2, { ...valid(), prDistance: "10k" }).prTime).toBe("prTime");
    expect(stepErrors(3, { ...valid(), runDays: [1, 2] }).runDays).toBe("daysCount");
    expect(stepErrors(3, { ...valid(), longRunDay: 1 }).longRunDay).toBe("longRunDay");
    expect(firstInvalidStep({ ...valid(), runDays: [1, 2] }, TODAY)).toBe(3);
  });
});

describe("wizard conversion", () => {
  it("builds the API request", () => {
    const r = toRequest({ ...valid(), prDistance: "10k", prTimeS: 2700 }, "en");
    expect(r).toEqual({
      race_name: "Paris Marathon", race_date: "2027-04-11", distance_km: 42.195, goal_time_s: 13500,
      vma_kmh: null, pr: { distance_km: 10, time_s: 2700 }, hr_max: 188, weekly_km: 35,
      run_days: [2, 4, 6, 7], long_run_day: 7, lang: "en",
    });
    expect(toRequest({ ...valid(), goal: "finish" }, "fr").goal_time_s).toBeNull();
  });
  it("computes the goal pace", () => {
    expect(Math.round(goalPaceS({ ...valid(), distance: "10k", goalTimeS: 3000 })!)).toBe(300);
    expect(goalPaceS({ ...valid(), goal: "finish" })).toBeNull();
  });
  it("keeps the long run on a running day", () => {
    const f = toggleDay(valid(), 7);
    expect(f.runDays).toEqual([2, 4, 6]);
    expect(f.longRunDay).toBe(6);
    expect(toggleDay(f, 1).runDays).toEqual([1, 2, 4, 6]);
  });
  it("prefills from the server without overwriting typed values", () => {
    const f = withDefaults({ ...emptyForm(), hrMax: 190 }, {
      has_plan: true, hr_max: 199, vma_kmh: 15.5, weekly_km: 41.6, run_days: [1, 3, 5], long_run_day: 5,
    });
    expect(f.hrMax).toBe(190);
    expect(f.vmaKmh).toBe(15.5);
    expect(f.weeklyKm).toBe(42);
    expect(f.runDays).toEqual([1, 3, 5]);
    expect(f.longRunDay).toBe(5);
  });
});
