import { describe, it, expect } from "vitest";
import { daysBetween, formatDuration, formatPaceSeconds, makeFormatters, todayIso } from "./format";

describe("format", () => {
  it("formats paces and durations", () => {
    expect(formatPaceSeconds(372)).toBe("6:12/km");
    expect(formatPaceSeconds(359.6)).toBe("6:00/km");
    expect(formatPaceSeconds(null)).toBe("—");
    expect(formatDuration(3900)).toBe("1h05");
    expect(formatDuration(1500)).toBe("25 min");
  });
  it("counts days without time zone drift", () => {
    expect(daysBetween("2026-12-13", "2026-12-14")).toBe(1);
    expect(daysBetween("2026-10-24", "2026-10-26")).toBe(2); // across the DST change
    expect(todayIso(new Date(2026, 11, 3))).toBe("2026-12-03");
  });
  it("follows the UI language", () => {
    expect(makeFormatters("fr").kmFromMeters(6120)).toBe("6,12 km");
    expect(makeFormatters("en").kmFromMeters(6120)).toBe("6.12 km");
    expect(makeFormatters("fr").date("2026-12-12", "long")).toBe("samedi 12 décembre");
    expect(makeFormatters("en").date("2026-12-12", "long")).toBe("Saturday 12 December");
  });
});
