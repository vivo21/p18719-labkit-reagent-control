import { useEffect, useState } from "react";
import { api } from "../api";
import type { IssuanceRequest, User } from "../types";
import { StatusBadge } from "./StatusBadge";

export function ReviewPanel({ currentUser }: { currentUser: User }) {
  const [requests, setRequests] = useState<IssuanceRequest[]>([]);
  const [error, setError] = useState("");

  async function refresh() {
    const result = await api.listRequests(currentUser.id, {
      status: "pending_review",
      pageSize: 50,
    });
    setRequests(result.items);
  }

  useEffect(() => {
    let alive = true;
    api
      .listRequests(currentUser.id, { status: "pending_review", pageSize: 50 })
      .then((result) => {
        if (alive) setRequests(result.items);
      })
      .catch(() => {
        if (alive) setError("复核队列加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUser.id]);

  async function review(requestId: number, decision: "approve" | "reject") {
    setError("");
    try {
      await api.reviewRequest(currentUser.id, requestId, decision);
      await refresh();
    } catch {
      setError("复核操作失败，请稍后重试");
    }
  }

  return (
    <section className="panel" aria-label="复核台">
      <div className="panel-head">
        <div>
          <h2>危化品复核台</h2>
          <p className="muted">待复核申请由另一名具资质审批人处理</p>
        </div>
      </div>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <ul className="card-list">
        {requests.map((request) => {
          const canReview = currentUser.role === "approver" && currentUser.qualified_reviewer;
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
                    {item.reagent_code} {item.reagent_name}：{item.requested_qty} {item.unit}
                    {item.is_hazardous ? "（危化品）" : ""}
                  </li>
                ))}
              </ul>
              {canReview ? (
                <div className="actions">
                  <button type="button" onClick={() => review(request.id, "approve")}>
                    通过
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => review(request.id, "reject")}
                  >
                    驳回
                  </button>
                </div>
              ) : (
                <p className="notice">仅具资质审批人可复核</p>
              )}
            </li>
          );
        })}
      </ul>
      {!requests.length ? <p className="empty">暂无待复核申请</p> : null}
    </section>
  );
}
