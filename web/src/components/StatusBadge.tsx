import { STATUS_LABELS } from "../labels";
import type { RequestStatus } from "../types";

export function StatusBadge({ status }: { status: RequestStatus }) {
  return <span className={`status status-${status}`}>{STATUS_LABELS[status]}</span>;
}
