export type OperatingMode = "HISTORICAL" | "LIVE" | "SIMLAB";

export interface RaceSummary {
  season: number;
  round_number: number;
  race_name: string;
  official_name?: string;
  circuit_id: string;
  circuit_name: string;
  country: string;
  locality: string;
  race_date: string;
  status: string;
  total_laps: number | null;
  format: string;
  lap_rows: number;
  genuine_overtakes: number;
  encounters: number;
  incidents: number;
  winner?: string | null;
  has_telemetry: boolean;
  readiness_tier: "FULLY_SUPPORTED" | "PARTIALLY_SUPPORTED" | "METADATA_ONLY";
}

export interface CornerMeta {
  number: number;
  letter?: string;
  x: number;
  y: number;
  distance_m: number;
  angle_deg?: number;
}

export interface CircuitGeometryPoint {
  x: number;
  y: number;
  d: number;
  speed: number;
}

export interface CircuitRecord {
  circuit_id: string;
  circuit_name: string;
  country: string;
  locality: string;
  layout_version: string;
  length_m: number | null;
  rotation_deg?: number;
  source: string;
  registration_uncertainty_m?: number | null;
  overtaking_assistance_type: string;
  geometry: CircuitGeometryPoint[];
  corners: CornerMeta[];
  sectors: Array<{ sector: number; start_m: number; end_m: number }>;
}

export interface OvertakeRecord {
  overtake_id: string;
  encounter_id?: string | null;
  season: number;
  round_number: number;
  race_name?: string;
  circuit_id: string;
  lap_number: number;
  event_time_s: number | null;
  attacker: string;
  defender: string;
  attacker_constructor: string;
  defender_constructor: string;
  new_position: number;
  event_class: string;
  is_genuine_on_track: boolean;
  confidence: number;
  origin_corner: number | null;
  completion_corner: number | null;
  track_distance_m: number | null;
  speed_delta_kmh: number | null;
  closing_rate_sps: number | null;
  attacker_compound: string;
  defender_compound: string;
  tyre_age_delta: number;
  drs_or_assist: boolean;
}

export interface ModelRecord {
  model_id: string;
  model_family: string;
  target: string;
  version: string;
  stage: "OPERATIONAL" | "VALIDATED" | "RESEARCH_ONLY" | "BASELINE" | string;
  metrics: Record<string, any>;
  release_gate_passed: boolean;
  leakage_audit_passed: boolean;
  feature_schema: string[];
  notes: string;
}

export interface ResearchFinding {
  finding_id: string;
  title: string;
  category: string;
  question: string;
  executive_summary: string;
  methodology: string;
  dataset_scope: string;
  sample_size: number;
  statistical_assumptions: string;
  results: Record<string, any>;
  uncertainty: Record<string, any>;
  supporting_evidence: any[];
  alternative_explanations: string;
  limitations: string;
  practical_implications: string;
  validation_status: string;
  repro_command: string;
}

export interface DriverProfile {
  season: number;
  driver_code: string;
  driver_name: string;
  constructor_id: string;
  races_count: number;
  qualifying_pace_z: number;
  race_pace_z: number;
  consistency_score: number;
  braking_score: number;
  high_speed_corner_score: number;
  low_speed_corner_score: number;
  traction_exit_score: number;
  tyre_management_score: number;
  opportunity_creation_rate: number | null;
  opportunity_conversion_rate: number | null;
  defensive_retention_rate: number | null;
  traffic_management_score: number;
  uncertainty_radius: number;
  sample_laps: number;
}
