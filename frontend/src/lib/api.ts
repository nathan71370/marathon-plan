
import type {
  CalendarInfo, FullPlan, TodayData, Workout,
  GarminAuthState, GarminAuthStateResponse, SyncStatus, PushedWorkoutResp,
  HealthResponse,
  Activity, PullSummary,
  MorningRecapConfig, WeeklyStat, StatsTrends, PhaseLoad, RaceEstimate, TuneUp,
  Physiology, PushTestResponse, RebucketSummary,
  ReconcileSummary, AiSettings, AiSettingsUpdate, Proposal,
  PlanRequest, PlanDefaults, PlanDraft, PlanCreated,
} from "./types";

const BASE = "/api";

/**
 * An API failure. `message` keeps what the server said (or the HTTP status
 * text); `code` is the machine-readable error code when the server sent one.
 */
export class ApiError extends Error {
  status: number;
  code: string | null;
  /** The server's whole error object: some codes carry extra fields. */
  detail: Record<string, unknown>;
  constructor(message: string, status: number, code: string | null, detail: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

/** The error code of a failed API call, or null for anything else. */
export function errorCode(e: unknown): string | null {
  return e instanceof ApiError ? e.code : null;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (r.status === 401) {
    // Session lost: back to the login screen.
    if (typeof window !== "undefined" && window.location.pathname !== "/admin") {
      window.location.href = "/admin";
    }
    throw new ApiError("unauthorized", 401, "unauthorized");
  }
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    // FastAPI wraps errors in `detail`; the service worker's offline answer does not.
    const err = body?.detail?.error ?? body?.error;
    // FastAPI's own request validation answers 422 with `detail` as a list.
    const code = err?.code ?? (r.status === 422 && Array.isArray(body?.detail) ? "invalid_form" : null);
    throw new ApiError(err?.message ?? r.statusText, r.status, code, err ?? {});
  }
  return r.json();
}

export const api = {
  adminLogin: (token: string) => req<{ ok: boolean }>("/admin/login",
    { method: "POST", body: JSON.stringify({ token }) }),
  health: () => req<HealthResponse>("/health"),
  config: () => req<{ home_url: string | null }>("/config"),
  getPlan: () => req<FullPlan>("/plan"),
  getToday: () => req<TodayData>("/plan/today"),
  getWorkout: (id: number) => req<Workout>(`/workouts/${id}`),
  patchWorkout: (id: number, body: { status?: string }) =>
    req<Workout>(`/workouts/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  swapWorkouts: (id: number, target_workout_id: number) =>
    req<{ a: Workout; b: Workout }>(`/workouts/${id}/swap`,
      { method: "POST", body: JSON.stringify({ target_workout_id }) }),
  resetWorkout: (id: number) =>
    req<Workout>(`/workouts/${id}/reset`, { method: "POST" }),
  resetPlan: () =>
    req<{ reset_count: number }>("/plan/reset-all", { method: "POST" }),
  getCalendarInfo: () => req<CalendarInfo>("/settings/calendar-url"),

  // Phase 3 · Garmin admin
  postGarminCredentials: (email: string, password: string) =>
    req<{ state: GarminAuthState }>("/admin/garmin-credentials", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  getGarminAuthState: () =>
    req<GarminAuthStateResponse>("/admin/garmin-auth-state"),
  postGarminMfa: (code: string) =>
    req<{ ok: boolean }>("/admin/mfa", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  deleteGarminCredentials: () =>
    req<{ ok: boolean }>("/admin/garmin-credentials", { method: "DELETE" }),

  // Phase 3 · Garmin sync
  getSyncStatus: () => req<SyncStatus>("/garmin/sync-status"),
  startSyncPlan: () =>
    req<{ job_id: string }>("/garmin/sync-plan", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  /**
   * Returns an EventSource wired to the SSE endpoint for the given job.
   * Consumer pattern:
   *   const es = api.syncPlanStream(jobId);
   *   es.onmessage = (ev) => { ... };
   *   es.close();  // clean up when done
   */
  syncPlanStream: (jobId: string): EventSource =>
    new EventSource(`/api/garmin/sync-plan/stream?job_id=${encodeURIComponent(jobId)}`),
  unsyncPlan: () =>
    req<{ deleted_count: number }>("/garmin/unsync-plan", { method: "POST" }),
  pushWorkout: (id: number) =>
    req<PushedWorkoutResp>(`/workouts/${id}/push`, { method: "POST" }),

  // ── Phase 4 · activities ────────────────────────────────────────────
  pullActivities: () =>
    req<PullSummary>("/garmin/pull-activities", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  listActivities: (opts?: { since?: string; matched?: boolean }) => {
    const q = new URLSearchParams();
    if (opts?.since) q.set("since", opts.since);
    if (opts?.matched !== undefined) q.set("matched", String(opts.matched));
    const qs = q.toString();
    return req<Activity[]>(`/activities${qs ? `?${qs}` : ""}`);
  },
  getActivity: (id: string) =>
    req<Activity>(`/activities/${encodeURIComponent(id)}`),
  matchActivity: (id: string, workout_id: number) =>
    req<Activity>(`/activities/${encodeURIComponent(id)}/match`, {
      method: "POST",
      body: JSON.stringify({ workout_id }),
    }),
  unmatchActivity: (id: string) =>
    req<Activity>(`/activities/${encodeURIComponent(id)}/match`, {
      method: "DELETE",
    }),
  reconcileActivities: () =>
    req<ReconcileSummary>("/activities/reconcile", { method: "POST" }),

  // ── Phase 5 · Web Push ───────────────────────────────────────────────
  getVapidPublicKey: () =>
    req<{ key: string }>("/webpush/vapid-public"),
  subscribePush: (sub: {
    endpoint: string;
    keys: { p256dh: string; auth: string };
    userAgent?: string;
  }) =>
    req<{ ok: boolean }>("/webpush/subscribe", {
      method: "POST",
      body: JSON.stringify(sub),
    }),
  unsubscribePush: (endpoint: string) =>
    req<{ ok: boolean }>("/webpush/subscribe", {
      method: "DELETE",
      body: JSON.stringify({ endpoint }),
    }),
  testPush: () =>
    req<PushTestResponse>("/webpush/test", { method: "POST" }),
  getMorningRecap: () =>
    req<MorningRecapConfig>("/settings/morning-recap"),
  putMorningRecap: (cfg: MorningRecapConfig) =>
    req<{ ok: boolean }>("/settings/morning-recap", {
      method: "PUT",
      body: JSON.stringify(cfg),
    }),

  // ── Phase 5 · Stats ─────────────────────────────────────────────────
  getStatsWeekly: (weeks = 8) =>
    req<WeeklyStat[]>(`/stats/weekly?weeks=${weeks}`),
  listTuneUps: () =>
    req<TuneUp[]>("/plan/tune-ups"),
  addTuneUp: (body: { date: string; distance_km: number; lang: string }) =>
    req<{ id: number; changed: number }>("/plan/tune-ups", { method: "POST", body: JSON.stringify(body) }),
  setTuneUpResult: (id: number, time_s: number | null) =>
    req<{ ok: boolean }>(`/plan/tune-ups/${id}/result`, { method: "PUT", body: JSON.stringify({ time_s }) }),
  removeTuneUp: (id: number) =>
    req<{ ok: boolean }>(`/plan/tune-ups/${id}`, { method: "DELETE" }),
  getRaceEstimate: () =>
    req<RaceEstimate>("/stats/race-estimate"),
  getStatsTrends: () =>
    req<StatsTrends>("/stats/trends"),
  getStatsByPhase: () =>
    req<PhaseLoad[]>("/stats/by-phase"),

  // ── Phase 5 · Export ────────────────────────────────────────────────
  exportPlanUrl: (): string => "/api/plan/export.json",

  // ── Phase 6 · Physiology + rebucket ────────────────────────────────
  getPhysiology: () => req<Physiology>("/settings/physiology"),
  putPhysiology: (body: Physiology) =>
    req<{ ok: boolean }>("/settings/physiology", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  rebucketZones: () =>
    req<RebucketSummary>("/admin/rebucket-zones", { method: "POST" }),

  // ── AI key ──────────────────────────────────────────────────────────
  getAiSettings: () => req<AiSettings>("/settings/ai"),
  putAiSettings: (body: AiSettingsUpdate) =>
    req<AiSettings>("/settings/ai", { method: "PUT", body: JSON.stringify(body) }),
  deleteAiSettings: () =>
    req<{ ok: boolean }>("/settings/ai", { method: "DELETE" }),
  testAiSettings: () =>
    req<{ ok: boolean }>("/settings/ai/test", { method: "POST" }),

  // ── Plan recalculation ──────────────────────────────────────────────
  recalculatePlan: (note: string | null, lang: "fr" | "en") =>
    req<Proposal>("/plan/recalculate", {
      method: "POST",
      body: JSON.stringify({ note, lang }),
    }),
  getProposal: () => req<Proposal | null>("/plan/proposal"),
  /** `workoutIds` = the changes the user kept ticked; omitted = all of them. */
  applyProposal: (id: number, workoutIds?: number[]) =>
    req<Proposal>(`/plan/proposal/${id}/apply`, {
      method: "POST",
      body: JSON.stringify(workoutIds ? { workout_ids: workoutIds } : {}),
    }),
  revertProposal: (id: number) =>
    req<Proposal>(`/plan/proposal/${id}/revert`, { method: "POST" }),
  discardProposal: (id: number) =>
    req<{ ok: boolean }>(`/plan/proposal/${id}`, { method: "DELETE" }),

  // ── Plan creation ───────────────────────────────────────────────────
  getPlanDefaults: () => req<PlanDefaults>("/plan/defaults"),
  /** Builds the plan without saving anything. */
  previewPlan: (body: PlanRequest) =>
    req<PlanDraft>("/plan/preview", { method: "POST", body: JSON.stringify(body) }),
  /** Throws ApiError `plan_exists` when a plan exists and `replace` is false. */
  createPlan: (body: PlanRequest, replace: boolean) =>
    req<PlanCreated>("/plan", { method: "POST", body: JSON.stringify({ ...body, replace }) }),
};
