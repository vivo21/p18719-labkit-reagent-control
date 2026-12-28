export type Role = "member" | "storekeeper" | "approver";
export type RequestStatus =
  | "draft"
  | "pending_review"
  | "approved"
  | "partially_issued"
  | "issued"
  | "received";

export interface User {
  id: number;
  username: string;
  full_name: string;
  role: Role;
  qualified_reviewer: boolean;
  lab_id: number;
}

export interface Reagent {
  id: number;
  code: string;
  name: string;
  category: string;
  is_hazardous: boolean;
  daily_limit: number;
  unit: string;
}

export interface Batch {
  id: number;
  reagent_id: number;
  lot_no: string;
  expiry_date: string;
  initial_quantity: number;
  quantity: number;
  days_left: number;
  expired: boolean;
}

export interface InventoryRow extends Reagent {
  on_hand: number;
  available_quantity: number;
  expired_quantity: number;
  batches: Batch[];
}

export interface RequestItem {
  id: number;
  reagent_id: number;
  reagent_code: string;
  reagent_name: string;
  is_hazardous: boolean;
  unit: string;
  requested_qty: number;
  issued_qty: number;
  remaining_qty: number;
}

export interface LimitOverride {
  reagent_id: number;
  approved_quantity: number;
  approver_id: number;
  comment: string;
  created_at: string;
}

export interface IssuanceRequest {
  id: number;
  requester_id: number;
  requester_name: string;
  lab_id: number;
  lab_name: string;
  status: RequestStatus;
  note: string;
  created_at: string;
  submitted_at: string | null;
  reviewed_by: number | null;
  reviewed_at: string | null;
  rejection_reason: string | null;
  issued_at: string | null;
  received_at: string | null;
  signed_by: number | null;
  items: RequestItem[];
  limit_overrides: LimitOverride[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
}

export interface ExpiryAlert {
  batch_id: number;
  reagent_id: number;
  reagent_code: string;
  reagent_name: string;
  lot_no: string;
  expiry_date: string;
  days_left: number;
  quantity: number;
  severity: "warning" | "critical";
}

export interface ExpiryAlertPage {
  today: string;
  horizon_days: number;
  items: ExpiryAlert[];
}
