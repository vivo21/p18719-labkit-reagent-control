import { useEffect, useState } from "react";
import { api } from "./api";
import { AlertsPanel } from "./components/AlertsPanel";
import { InventoryPanel } from "./components/InventoryPanel";
import { RequestsPanel } from "./components/RequestsPanel";
import { ReviewPanel } from "./components/ReviewPanel";
import { ROLE_LABELS } from "./labels";
import type { User } from "./types";

type Tab = "requests" | "reviews" | "inventory" | "alerts";

const TABS: Array<[Tab, string]> = [
  ["requests", "领用申请"],
  ["reviews", "复核台"],
  ["inventory", "库存看板"],
  ["alerts", "效期预警"],
];

function initialUserId(): number {
  const fromQuery = new URLSearchParams(window.location.search).get("user");
  const stored = window.localStorage.getItem("labkit_user_id");
  const parsed = Number(fromQuery || stored || "1");
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 1;
}

export default function App() {
  const [users, setUsers] = useState<User[]>([]);
  const [currentUserId, setCurrentUserId] = useState(initialUserId);
  const [tab, setTab] = useState<Tab>("requests");
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api
      .listUsers()
      .then((result) => {
        if (!alive) return;
        setUsers(result.items);
        if (!result.items.some((user) => user.id === currentUserId) && result.items[0]) {
          setCurrentUserId(result.items[0].id);
        }
      })
      .catch(() => {
        if (alive) setError("用户目录加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUserId]);

  const currentUser = users.find((user) => user.id === currentUserId);

  function switchUser(value: number) {
    setCurrentUserId(value);
    window.localStorage.setItem("labkit_user_id", String(value));
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">实验室安全管理</p>
          <h1>试剂领用与危化品管控台</h1>
        </div>
        <label className="field user-switch">
          <span>当前用户</span>
          <select
            aria-label="当前用户"
            value={currentUser?.id ?? ""}
            onChange={(event) => switchUser(Number(event.target.value))}
          >
            {users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.id} · {user.full_name}（{ROLE_LABELS[user.role]}
                {user.qualified_reviewer ? " / 具复核资质" : ""}）
              </option>
            ))}
          </select>
        </label>
      </header>

      <nav className="tabs" aria-label="功能导航">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={tab === value ? "active" : ""}
            onClick={() => setTab(value)}
          >
            {label}
          </button>
        ))}
      </nav>

      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {!currentUser ? (
        <p className="empty">正在加载用户目录</p>
      ) : (
        <>
          {tab === "requests" ? (
            <RequestsPanel key={currentUser.id} currentUser={currentUser} />
          ) : null}
          {tab === "reviews" ? <ReviewPanel key={currentUser.id} currentUser={currentUser} /> : null}
          {tab === "inventory" ? (
            <InventoryPanel key={currentUser.id} currentUser={currentUser} />
          ) : null}
          {tab === "alerts" ? <AlertsPanel key={currentUser.id} currentUser={currentUser} /> : null}
        </>
      )}
    </div>
  );
}
