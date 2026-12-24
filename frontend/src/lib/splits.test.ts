import { describe, it, expect } from "vitest";
import { clock, fitColumns, officialDistance, parsePace, parseRaceTime, raceGoal, splits, cleanFuel, withFuel } from "./splits";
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

describe("fuelling", () => {
  it("marks the rows a distance rhythm falls on", () => {
    const rows = withFuel(splits(42.195, 13500, 1), 42.195, 13500, { every: 7, unit: "km" });
    expect(rows).toHaveLength(44);
    expect(rows.filter((r) => r.fuel).map((r) => r.km)).toEqual([7, 14, 21, 28, 35, 42]);
    expect(rows.every((r) => r.kind !== "fuel")).toBe(true);
  });
  it("adds rows of its own between the marks", () => {
    const rows = withFuel(splits(42.195, 13500, 5), 42.195, 13500, { every: 7, unit: "km" });
    expect(rows.map((r) => r.km)).toEqual([5, 7, 10, 14, 15, 20, 21, 21.0975, 25, 28, 30, 35, 40, 42, 42.195]);
    expect(rows.find((r) => r.km === 7)).toEqual({ km: 7, seconds: (7 * 13500) / 42.195, kind: "fuel", fuel: true });
    expect(rows.find((r) => r.km === 35)).toEqual({ km: 35, seconds: (35 * 13500) / 42.195, kind: "km", fuel: true });
  });
  it("places a time rhythm on the clock", () => {
    // 3:45:00: a gel at 0:40, 1:20, 2:00, 2:40, 3:20. Those of 1:20 and 2:40
    // fall a few metres after km 15 and km 30: they mark these rows.
    const fuel = withFuel(splits(42.195, 13500, 5), 42.195, 13500, { every: 40, unit: "min" }).filter((r) => r.fuel);
    expect(fuel.map((r) => clock(r.seconds))).toEqual(["40:00", "1:19:59", "2:00:00", "2:39:58", "3:20:00"]);
    expect(fuel.map((r) => r.kind)).toEqual(["fuel", "km", "fuel", "km", "fuel"]);
    expect(fuel[0].km).toBeCloseTo(7.5, 1);
  });
  it("takes nothing on the finish line and leaves the rows alone without a rhythm", () => {
    const rows = splits(10, 3000, 5);
    expect(withFuel(rows, 10, 3000, { every: 5, unit: "km" }).filter((r) => r.fuel).map((r) => r.km)).toEqual([5]);
    expect(withFuel(rows, 10, 3000, { every: 25, unit: "min" }).filter((r) => r.fuel).map((r) => r.km)).toEqual([5]);
    expect(withFuel(rows, 10, 3000, null)).toBe(rows);
    expect(rows.some((r) => r.fuel)).toBe(false);
  });
  it("keeps a typed rhythm within bounds", () => {
    expect(cleanFuel("40", "min")).toEqual({ every: 40, unit: "min" });
    expect(cleanFuel(7, "km")).toEqual({ every: 7, unit: "km" });
    expect(cleanFuel(0, "km")).toBeNull();
    expect(cleanFuel(500, "min")).toBeNull();
    expect(cleanFuel("", "min")).toBeNull();
    expect(cleanFuel(40, "hours")).toBeNull();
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
