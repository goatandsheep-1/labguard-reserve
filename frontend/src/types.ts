export type UserRole = "student" | "mentor" | "lab_admin" | "sys_admin";

export interface User {
  id: number;
  student_or_staff_no: string;
  username: string;
  full_name: string;
  role: UserRole;
  lab_group: string;
  phone_masked: string;
  credit_score: number;
  is_active: boolean;
  highest_safety_level: number;
  created_at: string;
}

export interface Instrument {
  id: number;
  code: string;
  name: string;
  model: string;
  lab_room: string;
  category: string;
  risk_level: "L1_NORMAL" | "L2_VALUABLE" | "L3_HAZARDOUS";
  status: "AVAILABLE" | "MAINTENANCE" | "DISABLED";
  required_safety_level: number;
  max_duration_minutes: number;
  advance_days: number;
  description: string;
  version: number;
  created_at: string;
}

export interface SlotItem {
  slot_type: "RESERVATION" | "MAINTENANCE";
  ref_id: number;
  start_time: string;
  end_time: string;
  status: string;
  label: string;
}

export interface SafetyQuestion {
  id: number;
  safety_level: number;
  question_text: string;
  options: { key: string; text: string }[];
}

export interface SafetyQualification {
  id: number;
  user_id: number;
  safety_level: number;
  cert_no: string;
  issued_at: string;
  expires_at: string;
  is_revoked: boolean;
  is_valid: boolean;
}

export interface SafetyAttempt {
  id: number;
  target_level: number;
  score: number;
  correct_count: number;
  total_count: number;
  passed: boolean;
  submitted_at: string;
}

export interface ApprovalLog {
  id: number;
  approver_id: number | null;
  stage: string;
  decision: string;
  comment: string;
  created_at: string;
}

export interface Reservation {
  id: number;
  user_id: number;
  user_name: string;
  instrument_id: number;
  instrument_code: string;
  instrument_name: string;
  risk_level: string;
  lab_room: string;
  start_time: string;
  end_time: string;
  purpose: string;
  status:
    | "PENDING_MENTOR"
    | "PENDING_ADMIN"
    | "APPROVED"
    | "IN_USE"
    | "COMPLETED"
    | "REJECTED"
    | "CANCELLED"
    | "NO_SHOW";
  version: number;
  checkin_at: string | null;
  checkout_at: string | null;
  affected_by_maintenance: boolean;
  maintenance_notice: string;
  reject_reason: string;
  created_at: string;
  updated_at: string;
  approval_logs: ApprovalLog[];
}

export interface Ticket {
  id: number;
  instrument_id: number;
  instrument_name: string;
  instrument_code: string;
  reporter_id: number;
  reporter_name: string;
  assignee_id: number | null;
  title: string;
  description: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  status: "OPEN" | "IN_PROGRESS" | "RESOLVED" | "CLOSED";
  window_start: string | null;
  window_end: string | null;
  affected_reservation_count: number;
  resolution_note: string;
  created_at: string;
  resolved_at: string | null;
}

export interface AuditLog {
  id: number;
  actor_id: number | null;
  actor_name: string;
  action: string;
  target_type: string;
  target_id: string;
  before_summary: string;
  after_summary: string;
  ip_address: string;
  prev_hash: string;
  record_hash: string;
  created_at: string;
}

export interface AuditVerifyResult {
  valid: boolean;
  total_records: number;
  verified_records: number;
  broken_log_id: number | null;
  head_hash?: string;
  reason: string;
}

export interface StatsOverview {
  total_instruments: number;
  available_instruments: number;
  maintenance_instruments: number;
  total_users: number;
  total_reservations: number;
  open_tickets: number;
  safety_pass_rate: number;
  avg_credit_score: number;
  status_distribution: { status: string; count: number }[];
  risk_distribution: { risk_level: string; count: number }[];
  instrument_usage: { name: string; code: string; reservations: number }[];
}
