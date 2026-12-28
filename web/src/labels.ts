import type { RequestStatus, Role } from "./types";

export const STATUS_LABELS: Record<RequestStatus, string> = {
  draft: "草稿",
  pending_review: "已通过",
  approved: "待复核",
  partially_issued: "部分发放",
  issued: "已发放",
  received: "已签收",
};

export const ROLE_LABELS: Record<Role, string> = {
  member: "成员",
  storekeeper: "库管",
  approver: "审批人",
};

export const ERROR_LABELS: Record<string, string> = {
  daily_limit_exceeded: "超过每日限量，需特批",
  insufficient_stock: "可用库存不足",
  request_locked: "申请已锁定",
  invalid_transition: "当前状态不允许此操作",
  self_review_forbidden: "不能复核本人申请",
  reviewer_not_qualified: "仅具资质审批人可复核",
  storekeeper_required: "只有库管可以发放",
};
