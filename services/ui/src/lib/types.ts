export type Dimension =
  | 'demand_pain'
  | 'competition'
  | 'differentiation'
  | 'feasibility'
  | 'risk'
  | 'learning';

export type VerdictLabel = 'GO' | 'PIVOT' | 'NO-GO' | 'INSUFFICIENT_EVIDENCE';
export type Stability = 'STABLE' | 'BORDERLINE';
export type ComputeTier = 'laptop' | 'free_gpu' | 'paid';
export type GoalType = 'startup' | 'portfolio' | 'course_project';

export interface StudentProfile {
  user_id: string;
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: ComputeTier;
  goal: GoalType;
  interests: string[];
  version?: number;
}

export interface DimensionScore {
  dimension: Dimension;
  score: number;
  confidence: number;
  evidence_ids: string[];
  features: Record<string, unknown>;
  reason: string;
  rubric_version: string;
  model: string;
}

export interface GateResult {
  evidence: 'pass' | 'fail';
  feasibility: 'pass' | 'fail';
  risk: 'pass' | 'fail';
  duplicate: 'pass' | 'fail';
}

export interface WhatWouldMakeGo {
  change: string;
  new_score: number;
  new_verdict: VerdictLabel;
}

export interface Sensitivity {
  runs: number;
  flipped: number;
}

export interface Versions {
  engine: string;
  rubrics: string;
  profile_weights: string;
}

export interface Verdict {
  idea_id: string;
  version: number;
  run_id: string;
  verdict: VerdictLabel;
  stability: Stability;
  score: number;
  confidence: number;
  gates: GateResult;
  weights: Record<string, number>;
  thresholds: Record<string, number>;
  scores: DimensionScore[];
  weakest_dimension: string | null;
  what_would_make_go: WhatWouldMakeGo[];
  sensitivity: Sensitivity;
  versions: Versions;
  title?: string;
}

export interface TraceEvent {
  run_id: string;
  step_id: number;
  parent_step?: number | null;
  agent: string;
  kind: 'tool_call' | 'llm_call' | 'decision';
  tool?: string | null;
  input?: string | Record<string, unknown> | null;
  output?: string | Record<string, unknown> | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  retries: number;
  model?: string | null;
  cache_hit: boolean;
  error?: string | null;
  ts: string;
}

export interface AuthResponse {
  user_id: string;
  email: string;
  token: string;
}

export interface IdeaHistoryItem {
  id?: string;
  idea_id?: string;
  title: string;
  verdict?: VerdictLabel;
  latest_verdict?: VerdictLabel | null;
  score?: number;
  latest_score?: number | null;
  version?: number;
  n_versions?: number;
  created_at: string;
}
