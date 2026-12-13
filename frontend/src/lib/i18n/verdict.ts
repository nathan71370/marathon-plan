// The backend writes verdict messages in French (backend/app/garmin/verdict.py).
// Known ones are translated here; anything else is shown as stored.
import type { Lang } from "@azrodorza/inkrr";

const EN: Record<string, string> = {
  "Sortie plus rapide que la cible — retiens-toi sur les prochains LR.":
    "Faster than the target. Hold back on the next long runs.",
  "Plus lent que prévu — fatigue ? météo ?": "Slower than planned. Tired? The weather?",
  "Pace dans la cible.": "Pace on target.",
  "Dérive cardiaque élevée — fatigue ou déshydratation probable.":
    "High heart rate drift. Probably fatigue or dehydration.",
  "Dérive cardiaque contenue.": "Heart rate drift under control.",
  "Cadence basse — surveille ta foulée.": "Low cadence. Watch your stride.",
};

const HR_OVER_ZONE = /^FC moyenne au-dessus de (.+)\.$/;

export function verdictMessage(message: string, lang: Lang): string {
  if (lang === "fr") return message;
  const known = EN[message];
  if (known) return known;
  const zone = HR_OVER_ZONE.exec(message);
  if (zone) return `Average heart rate above ${zone[1]}.`;
  return message;
}
