import type {
  ExpiryAlertPage,
  InventoryRow,
  IssuanceRequest,
  Page,
  Reagent,
  RequestStatus,
  User,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface RequestPayload {
  lab_id: number;
  items: Array<{ reagent_id: number; quantity: number }>;
  note?: string;
}

async function call<T>(path: string, userId: number | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers ?? {});
  if (userId !== null) headers.set("X-User-Id", String(userId));
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail;
    let code = "unknown_error";
    let message = `请求失败（${response.status}）`;
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const record = detail as { code?: string; message?: string };
      code = record.code ?? code;
      message = record.message ?? message;
    } else if (typeof detail === "string") {
      message = detail;
    }
    throw new ApiError(response.status, code, message);
  }
  return payload as T;
}

export const api = {
  listUsers: () => call<{ items: User[] }>("/users", null),
  listReagents: (userId: number) => call<Page<Reagent>>("/reagents?page_size=100", userId),
  listRequests: (
    userId: number,
    params: { status?: string; page?: number; pageSize?: number } = {}
  ) => {
    const query = new URLSearchParams();
    if (params.status) query.set("status", params.status);
    query.set("page", String(params.page ?? 1));
    query.set("page_size", String(params.pageSize ?? 5));
    return call<Page<IssuanceRequest>>(`/requests?${query.toString()}`, userId);
  },
  createRequest: (userId: number, body: RequestPayload) =>
    call<IssuanceRequest>("/requests", userId, { method: "POST", body: JSON.stringify(body) }),
  submitRequest: (userId: number, requestId: number) =>
    call<IssuanceRequest>(`/requests/${requestId}/submit`, userId, { method: "POST" }),
  reviewRequest: (userId: number, requestId: number, decision: "approve" | "reject") =>
    call<IssuanceRequest>(`/requests/${requestId}/review`, userId, {
      method: "POST",
      body: JSON.stringify({
        decision,
        comment: decision === "reject" ? "请修改后重新提交" : "复核通过",
      }),
    }),
  issueRequest: (userId: number, requestId: number) =>
    call<IssuanceRequest>(`/requests/${requestId}/issue`, userId, { method: "POST" }),
  receiveRequest: (userId: number, requestId: number) =>
    call<IssuanceRequest>(`/requests/${requestId}/receive`, userId, { method: "POST" }),
  listInventory: (userId: number) => call<{ items: InventoryRow[] }>("/inventory", userId),
  listExpiryAlerts: (userId: number, horizonDays = 30) =>
    call<ExpiryAlertPage>(`/alerts/expiry?horizon_days=${horizonDays}`, userId),
};

export function isStatus(value: string): value is RequestStatus {
  return ["draft", "pending_review", "approved", "partially_issued", "issued", "received"].includes(
    value
  );
}
