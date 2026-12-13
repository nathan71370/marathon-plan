import { describe, it, expect } from "vitest";
import { fr } from "./fr";
import { en } from "./en";
import { verdictMessage } from "./verdict";

/** Every leaf key of a dictionary, as dotted paths. */
function keys(obj: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? keys(v as Record<string, unknown>, `${prefix}${k}.`)
      : [`${prefix}${k}`],
  );
}

describe("dictionaries", () => {
  it("have the same keys in French and English", () => {
    expect(keys(en).sort()).toEqual(keys(fr).sort());
  });
});

describe("verdictMessage", () => {
  it("leaves French as stored", () => {
    expect(verdictMessage("Pace dans la cible.", "fr")).toBe("Pace dans la cible.");
  });
  it("translates the known backend messages", () => {
    expect(verdictMessage("Pace dans la cible.", "en")).toBe("Pace on target.");
    expect(verdictMessage("FC moyenne au-dessus de Z2.", "en")).toBe("Average heart rate above Z2.");
  });
  it("falls back to the raw string", () => {
    expect(verdictMessage("Message inconnu.", "en")).toBe("Message inconnu.");
  });
});
