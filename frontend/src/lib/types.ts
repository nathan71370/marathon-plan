
export type WorkoutStatus = "planned" | "done" | "skipped" | "partial";
// Free text: the generator writes its own labels, an imported plan may use others.
export type Phase = string;

export type Target =
  | { kind: "pace"; value: string }
  | { kind: "pace_range"; min: string; max: string }
  | { kind: "hr_range"; min: number; max: number }
  | { kind: "hr_zone"; zone: "Z1"|"Z2"|"Z3"|"Z4"|"Z5" }
  | { kind: "effort"; label: "easy"|"souple"|"vite" };

export type SimpleStep = {
  type: "warmup"|"active"|"recovery"|"cooldown";
  distance_m?: number; duration_s?: number;
  target?: Target; note?: string;
};
export type RepeatStep = {
  type: "interval_set"; reps: number; children: SimpleStep[];
};
export type Step = SimpleStep | RepeatStep;

export type WorkoutStructure = {
  kind: string;
  total_distance_km: number;
  estimated_duration_s?: number;
  steps: Step[];
};

export type Workout = {
  id: number;
  week_id: number;
  day_of_week: number;
  date: string;         // ISO
  original_date: string;
  kind: string;
  distance_km: number | null;
  description: string;
  structure: WorkoutStructure | null;
  status: WorkoutStatus;
  modified_at: string;
};

export type Week = {
  id: number; plan_id: number; number: number;
  start_date: string; end_date: string;
  phase: Phase; planned_km: number; notes: string | null;
};

export type WeekWithWorkouts = Week & { workouts: Workout[] };

export type Plan = {
  id: number; name: string; race_date: string; race_name: string;
  goal_time: string; target_pace: string; vma_kmh: number; hr_max: number;
  zones_json: Record<string, { bpm: [number, number]; pace?: [string, string] }>;
  created_at: string;
};

export type FullPlan = {
  plan: Plan;
  weeks: WeekWithWorkouts[];
  stats: { total_km_planned: number; total_km_done: number; days_to_race: number };
};

export type TodayData = {
  today: Workout | null;
  week: Week;
  next_workout: Workout | null;
  km_this_week: number;
  km_planned_this_week: number;
  days_to_race: number;
};

export type CalendarInfo = {
  webcal_url: string;
  https_url: string;
  morning_recap_time: string;
};

// ---------------------------------------------------------------------------
// Phase 3 · Garmin auth + sync
// ---------------------------------------------------------------------------

export type GarminAuthState =
  | "idle"
  | "logging_in"
  | "awaiting_mfa"
  | "ok"
  | "error";

// Server-side exposes slightly different strings on the /api/health `garmin`
// field than the admin state-machine: "unauthenticated" instead of "idle",
// "mfa_pending" instead of "awaiting_mfa".
export type HealthGarminStatus =
  | "unauthenticated"
  | "logging_in"
  | "mfa_pending"
  | "ok"
  | "error";

export type HealthResponse = {
  db: string;
  garmin: HealthGarminStatus;
  garmin_display_name?: string;
  version: string;
  last_pull_at: string | null;
};

export type GarminAuthStateResponse = {
  state: GarminAuthState;
  garmin_display_name?: string;
  error?: string;
};

export type SyncStatus = {
  in_sync: number;
  out_of_sync: number;
  last_sync_at: string | null;
};

export type SyncEvent =
  | { type: "progress"; done: number; total: number; current_label: string }
  | { type: "done"; summary: SyncSummary }
  | { type: "error"; code: string; message?: string };

export type SyncSummary = {
  created: number;
  updated: number;
  deleted: number;
  skipped: number;
};

export type PushedWorkoutResp = { garmin_workout_id: string };

// ---------------------------------------------------------------------------
// Phase 4 · Activities & verdicts
// ---------------------------------------------------------------------------

export type Split = {
  km: number;
  pace_s_per_km: number;
  avg_hr: number | null;
  duration_s?: number | null;
};

export type RaceEstimate =
  | { available: false }
  | {
      available: true;
      distance_km: number;
      goal_s: number | null;
      /** null: no key session with a heart rate in the window. */
      estimate_s: number | null;
      sessions: number;
      /** The estimate as it was a week ago. */
      previous_s: number | null;
      window_days: number;
      weeks: { week_number: number; estimate_s: number | null }[];
      /** The tune-up race result the estimate is anchored on, if any. */
      tuneup?: { date: string; distance_km: number; time_s: number } | null;
    };

/** A shorter race run during the plan. */
export type TuneUp = {
  id: number;
  workout_id: number;
  date: string;
  week_number: number;
  distance_km: number;
  /** What the runner's VMA allows over the distance. */
  target_pace: string | null;
  target_s: number | null;
  result_s: number | null;
  /** Typed by hand, or read from the matched run. */
  result_source: "manual" | "run" | null;
  removable: boolean;
};

export type VerdictLabel = "propre" | "à surveiller" | "notable";

export type Verdict = {
  verdict: VerdictLabel;
  severity: 0 | 1 | 2;
  messages: string[];
};

export type Activity = {
  id: string;
  workout_id: number | null;
  /** How the link to the planned session was made; null when unlinked. */
  match_source?: "auto" | "manual" | null;
  start_time: string;                    // ISO UTC
  /** Day of the run in the runner's time zone (YYYY-MM-DD). */
  local_date?: string | null;
  type: string;
  distance_m: number;
  duration_s: number;
  avg_pace_s_per_km: number;
  avg_hr: number | null;
  max_hr: number | null;
  avg_cadence_spm: number | null;
  avg_stride_length_cm: number | null;
  avg_gct_ms: number | null;
  avg_vertical_osc_mm: number | null;
  avg_vertical_ratio: number | null;
  avg_power_w: number | null;
  calories: number | null;
  elevation_gain_m: number | null;
  training_effect_aerobic: number | null;
  training_effect_anaerobic: number | null;
  hr_zones: Record<string, number>;     // {"z1": seconds, ...}
  hr_zones_plan: Record<string, number>;  // {"z1": seconds, ...} bucketed vs plan bounds
  splits: Split[];
  hr_drift_pct: number | null;
  verdict: Verdict | null;
  fetched_at: string | null;
};

export type PullSummary = { fetched: number; matched: number };

// ---------------------------------------------------------------------------
// Phase 5 · Notifications + stats
// ---------------------------------------------------------------------------

export type PushPermission = "default" | "granted" | "denied";

export type MorningRecapConfig = {
  enabled: boolean;
  time_hhmm: string;     // "HH:MM"
  days: number[];        // 1=Mon .. 7=Sun
};

export type NotificationsState = {
  supported: boolean;
  standalone: boolean;
  permission: PushPermission;
  subscribed: boolean;
  config: MorningRecapConfig | null;
};

export type WeeklyStat = {
  week_number: number;
  phase: string;
  km_planned: number;
  km_actual: number;
  avg_hr: number | null;
  avg_pace_s_per_km: number | null;
  z2_pct: number | null;
};

export type TrendPoint = { date: string; value: number };
export type WeeklyVolumePoint = { week_number: number; value: number };

export type StatsTrends = {
  cardiac_drift_trend: TrendPoint[];
  easy_pace_trend: TrendPoint[];
  weekly_volume_trend: WeeklyVolumePoint[];
};

export type PhaseLoad = {
  phase: string;
  weeks_count: number;
  km_planned_total: number;
  km_actual_total: number;
  km_per_week_avg: number;
  z2_pct: number | null;
  z3plus_pct: number | null;
};

// ---------------------------------------------------------------------------
// Phase 6 · Physiology + push diag + rebucket
// ---------------------------------------------------------------------------

export type ZoneBounds = {
  bpm: [number, number];
};

export type Physiology = {
  fc_max: number;
  vma_kmh: number;
  zones: Record<string, ZoneBounds>;
};

export type PushTestResponse = {
  sent: number;
  removed: number;
  subscription_count: number;
};

export type RebucketSummary = {
  processed: number;
  updated: number;
  skipped_no_blob: number;
  failed_parse: number;
};

export type ReconcileSummary = { examined: number; matched: number };

// ---------------------------------------------------------------------------
// AI key + plan recalculation
// ---------------------------------------------------------------------------

export type AiProvider = "anthropic" | "openai";

export type AiDefaults = { model: string; base_url: string };

export type AiSettings = {
  configured: boolean;
  provider: AiProvider | null;
  /** Last 4 characters of the saved key. The key itself never comes back. */
  key_hint: string | null;
  model: string | null;
  base_url: string | null;
  defaults: Record<AiProvider, AiDefaults>;
};

export type AiSettingsUpdate = {
  /** Omit to keep the saved key. */
  api_key?: string;
  model: string | null;
  base_url: string | null;
};

export type ProposalStatus =
  | "running"
  | "ready"
  | "failed"
  | "applied"
  | "discarded"
  | "reverted";

export type ProposalSide = {
  kind: string;
  distance_km: number | null;
  description: string;
};

export type ProposalChange = {
  workout_id: number;
  date: string;          // YYYY-MM-DD
  week_number: number;
  reason: string;
  before: ProposalSide;
  after: ProposalSide & { structure: WorkoutStructure | null };
};

export type Proposal = {
  id: number;
  status: ProposalStatus;
  created_at: string;
  applied_at: string | null;
  model: string | null;
  note: string | null;
  /** The coach's explanation, already in the requested language. */
  summary: string | null;
  error_code: string | null;
  changes: ProposalChange[];
};

// ---------------------------------------------------------------------------
// Plan creation wizard
// ---------------------------------------------------------------------------

export type PlanRequest = {
  race_name: string;               // 1–80 characters
  race_date: string;               // YYYY-MM-DD
  distance_km: number;             // 5, 10, 21.1, 42.195 or custom 3–100
  goal_time_s: number | null;      // null = just finish
  vma_kmh: number | null;
  /** A recent race result. */
  pr: { distance_km: number; time_s: number } | null;
  hr_max: number;                  // 120–230
  weekly_km: number;               // 0–200, current weekly volume
  run_days: number[];              // 1=Monday…7=Sunday, 3 to 6 days
  long_run_day: number;            // one of run_days
  /** Language of the generated session descriptions. */
  lang: "fr" | "en";
};

export type PlanDefaults = {
  has_plan: boolean;
  hr_max: number | null;
  vma_kmh: number | null;
  weekly_km: number | null;
  run_days: number[] | null;
  long_run_day: number | null;
};

export type DraftWorkout = {
  day_of_week: number;
  date: string;
  kind: string;
  distance_km: number | null;
  description: string;
  structure: WorkoutStructure | null;
};

export type DraftWeek = {
  number: number;
  start_date: string;
  end_date: string;
  /** Display label, already in the requested language. */
  phase: string;
  phase_key: "base" | "build" | "peak" | "taper" | "race";
  deload: boolean;
  planned_km: number;
  /** A short line for lighter, taper and race weeks. */
  notes?: string | null;
  workouts: DraftWorkout[];
};

export type PlanDraft = {
  start_date: string;
  race_date: string;
  total_weeks: number;
  goal_time_s: number | null;
  target_pace: string;             // "5:12" per km
  vma_kmh: number;
  /** True when the server derived it from the race result or the goal. */
  vma_estimated: boolean;
  zones: Record<string, { bpm: [number, number]; pace?: [string, string] }>;
  peak_km: number;
  total_km: number;
  sessions: number;
  weeks: DraftWeek[];
};

export type PlanCreated = { ok: boolean; weeks: number; workouts: number };
