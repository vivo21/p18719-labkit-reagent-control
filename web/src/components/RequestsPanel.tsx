import { useEffect, useState } from "react";
import { api } from "../api";
import { ERROR_LABELS, STATUS_LABELS } from "../labels";
import type { IssuanceRequest, Reagent, RequestStatus, User } from "../types";
import { StatusBadge } from "./StatusBadge";

const STATUS_OPTIONS: Array<[string, string]> = [
  ["", "全部状态"],
  ...Object.entries(STATUS_LABELS).map(([value, label]) => [value, label] as [string, string]),
];

export function RequestsPanel({ currentUser }: { currentUser: User }) {
  const [requests, setRequests] = useState<IssuanceRequest[]>([]);
  const [reagents, setReagents] = useState<Reagent[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");
  const [reagentId, setReagentId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [note, setNote] = useState("");

  async function refresh(nextPage: number, nextStatus: string) {
    const result = await api.listRequests(currentUser.id, {
      page: nextPage,
      pageSize: 5,
      status: nextStatus || undefined,
    });
    setRequests(result.items);
    setHasNext(result.has_next);
    setTotal(result.total);
  }

  useEffect(() => {
    let alive = true;
    api
      .listReagents(currentUser.id)
      .then((result) => {
        if (!alive) return;
        setReagents(result.items);
        setReagentId((previous) => previous || String(result.items[0]?.id ?? ""));
      })
      .catch(() => {
        if (alive) setError("试剂目录加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUser.id]);

  useEffect(() => {
    let alive = true;
    api
      .listRequests(currentUser.id, {
        page,
        pageSize: 5,
        status: statusFilter || undefined,
      })
      .then((result) => {
        if (!alive) return;
        setRequests(result.items);
        setHasNext(result.has_next);
        setTotal(result.total);
      })
      .catch(() => {
        if (alive) setError("申请列表加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUser.id, page, statusFilter]);

  async function run(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
      await refresh(page, statusFilter);
    } catch (caught) {
      setError("操作失败，请稍后重试");
    }
  }

  async function saveDraft(event: React.FormEvent) {
    event.preventDefault();
    const numericReagentId = Number(reagentId);
    const numericQuantity = Number(quantity);
    if (!numericReagentId || !Number.isInteger(numericQuantity) || numericQuantity < 1) {
      setError("请选择试剂并填写正整数数量");
      return;
    }
    setError("");
    try {
      await api.createRequest(currentUser.id, {
        lab_id: currentUser.lab_id,
        items: [{ reagent_id: numericReagentId, quantity: numericQuantity }],
        note,
      });
      setNote("");
      setStatusFilter("");
      setPage(1);
      await refresh(1, "");
    } catch {
      setError("草稿保存失败，请稍后重试");
    }
  }

  return (
    <section className="panel" aria-label="领用申请">
      <div className="panel-head">
        <div>
          <h2>领用申请</h2>
          <p className="muted">共 {total} 条申请，按创建时间倒序排列</p>
        </div>
        <label className="field">
          <span>状态筛选</span>
          <select
            aria-label="状态筛选"
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}
          >
            {STATUS_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <form className="create-form" onSubmit={saveDraft}>
        <label className="field">
          <span>选择试剂</span>
          <select
            aria-label="试剂"
            value={reagentId}
            onChange={(event) => setReagentId(event.target.value)}
          >
            {reagents.map((reagent) => (
              <option key={reagent.id} value={reagent.id}>
                {reagent.code} {reagent.name}（{reagent.is_hazardous ? "危化品" : "普通"}{" "}
                每日限量 {reagent.daily_limit} {reagent.unit}）
              </option>
            ))}
          </select>
        </label>
        <label className="field narrow">
          <span>数量</span>
          <input
            aria-label="数量"
            type="number"
            min={1}
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
          />
        </label>
        <label className="field grow">
          <span>用途备注</span>
          <input
            aria-label="备注"
            value={note}
            maxLength={500}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        <button type="submit">保存草稿</button>
      </form>

      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}

      <ul className="card-list">
        {requests.map((request) => {
          const isRequester = request.requester_id === currentUser.id;
          const isStorekeeper = currentUser.role === "storekeeper";
          return (
            <li key={request.id} className="request-card">
              <div className="card-head">
                <strong>
                  申请 #{request.id} · {request.requester_name}
                </strong>
                <StatusBadge status={request.status} />
              </div>
              <p className="muted">
                {request.lab_name} · {request.note || "无备注"}
              </p>
              <ul className="line-list">
                {request.items.map((item) => (
                  <li key={item.id}>
                    {item.reagent_code} {item.reagent_name}
                    {item.is_hazardous ? "（危化品）" : ""}：申请 {item.requested_qty} {item.unit}
                    ，已发 {item.issued_qty} {item.unit}
                  </li>
                ))}
              </ul>
              {request.status === "draft" && request.rejection_reason ? (
                <p className="notice">驳回原因：{request.rejection_reason}</p>
              ) : null}
              <div className="actions">
                {request.status === "draft" && isRequester ? (
                  <button
                    type="button"
                    onClick={() => run(() => api.submitRequest(currentUser.id, request.id))}
                  >
                    提交
                  </button>
                ) : null}
                {(request.status === "approved" || request.status === "partially_issued") &&
                isStorekeeper ? (
                  <button
                    type="button"
                    onClick={() => run(() => api.issueRequest(currentUser.id, request.id))}
                  >
                    发放
                  </button>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
      {!requests.length ? <p className="empty">当前条件下没有申请</p> : null}
      <div className="pager">
        <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>
          上一页
        </button>
        <span>第 {page} 页</span>
        <button type="button" disabled={!hasNext} onClick={() => setPage((value) => value + 1)}>
          下一页
        </button>
      </div>
    </section>
  );
}
