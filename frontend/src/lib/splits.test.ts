import { describe, it, expect } from "vitest";
import { clock, fitColumns, officialDistance, parsePace, parseRaceTime, raceGoal, splits } from "./splits";
import type { FullPlan } from "./types";

function plan(goal_time: string, target_pace: string, raceKm: number | null): FullPlan {
  return {
    plan: { goal_time, target_pace },
    weeks: [{ workouts: [{ kind: "easy", distance_km: 8 }, ...(raceKm ? [{ kind: "race", distance_km: raceKm }] : [])] }],
    stats: {},
  } as unknown as FullPlan;
}

describe("race times and paces", () => {
  it("reads the stored and the handwritten forms", () => {
    expect(parseRaceTime("3:45:00")).toBe(13500);
    expect(parseRaceTime("3h45")).toBe(13500);
    expect(parseRaceTime("1h02:05")).toBe(3725);
    expect(parseRaceTime("3:45")).toBe(13500);
    expect(parseRaceTime("45:30")).toBe(2730);
    expect(parseRaceTime("")).toBeNull();
    expect(parseRaceTime("soon")).toBeNull();
    expect(parsePace("5:20/km")).toBe(320);
    expect(parsePace("5'20")).toBe(320);
    expect(parsePace("")).toBeNull();
  });
  it("writes the clock like a watch", () => {
    expect(clock(13500)).toBe("3:45:00");
    expect(clock(2730)).toBe("45:30");
    expect(clock(319.6)).toBe("5:20");
    expect(clock(3599.7)).toBe("1:00:00");
  });
});

describe("raceGoal", () => {
  it("takes the distance of the race session, as the official one", () => {
    expect(raceGoal(plan("3:45:00", "5:20/km", 42.2))).toEqual({ distanceKm: 42.195, seconds: 13500 });
    expect(raceGoal(plan("0:50:00", "5:00/km", 10))).toEqual({ distanceKm: 10, seconds: 3000 });
    expect(officialDistance(21.1)).toBe(21.0975);
  });
  it("falls back on goal time and pace for a plan without a race session", () => {
    expect(raceGoal(plan("3:45:00", "5:20/km", null))).toEqual({ distanceKm: 42.195, seconds: 13500 });
  });
  it("uses the pace when no goal time is set", () => {
    expect(raceGoal(plan("", "5:00/km", 10))).toEqual({ distanceKm: 10, seconds: 3000 });
  });
  it("gives nothing without a goal", () => {
    expect(raceGoal(plan("", "", 10))).toBeNull();
    expect(raceGoal(plan("3:45:00", "", null))).toBeNull();
  });
});

describe("splits", () => {
  it("lists every kilometre, the half and the finish of a marathon", () => {
    const rows = splits(42.195, 13500, 1);
    expect(rows).toHaveLength(44);
    expect(rows[0]).toEqual({ km: 1, seconds: 13500 / 42.195, kind: "km" });
    expect(rows.find((r) => r.kind === "half")).toEqual({ km: 21.0975, seconds: 6750, kind: "half" });
    expect(rows.map((r) => r.km)).toEqual([...rows.map((r) => r.km)].sort((a, b) => a - b));
    expect(rows.at(-1)).toEqual({ km: 42.195, seconds: 13500, kind: "finish" });
  });
  it("lists every 5 km", () => {
    expect(splits(42.195, 13500, 5).map((r) => r.km)).toEqual([5, 10, 15, 20, 21.0975, 25, 30, 35, 40, 42.195]);
    expect(splits(10, 3000, 5).map((r) => [r.km, clock(r.seconds)])).toEqual([[5, "25:00"], [10, "50:00"]]);
  });
  it("does not repeat the finish on a round distance", () => {
    expect(splits(10, 3000, 1)).toHaveLength(10);
    expect(splits(0, 3000, 1)).toEqual([]);
  });
});

describe("fitColumns", () => {
  it("uses more columns when rows would get too small", () => {
    expect(fitColumns(10, 390, 700).cols).toBe(1);
    expect(fitColumns(44, 390, 700).cols).toBe(2);
    expect(fitColumns(44, 900, 380).cols).toBeGreaterThanOrEqual(4);
    const f = fitColumns(44, 390, 700);
    expect(f.perCol * f.cols).toBeGreaterThanOrEqual(44);
    expect(f.font).toBeGreaterThan(12);
  });
});
