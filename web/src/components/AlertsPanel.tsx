import { useEffect, useState } from "react";
import { api } from "../api";
import type { ExpiryAlertPage, User } from "../types";

export function AlertsPanel({ currentUser }: { currentUser: User }) {
  const [alerts, setAlerts] = useState<ExpiryAlertPage | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api
      .listExpiryAlerts(currentUser.id, 30)
      .then((result) => {
        if (alive) setAlerts(result);
      })
      .catch(() => {
        if (alive) setError("效期预警加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUser.id]);

  return (
    <section className="panel" aria-label="效期预警">
      <div className="panel-head">
        <div>
          <h2>效期预警</h2>
          <p className="muted">未来三十天内到期的在库批次，七天内升级为紧急</p>
        </div>
      </div>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {alerts ? (
        <table>
          <thead>
            <tr>
              <th>级别</th>
              <th>试剂</th>
              <th>批号</th>
              <th>到期日</th>
              <th>剩余天数</th>
              <th>库存</th>
            </tr>
          </thead>
          <tbody>
            {alerts.items.map((alert) => (
              <tr key={alert.batch_id}>
                <td>
                  <span className={`severity severity-${alert.severity}`}>
                    {alert.severity === "critical" ? "紧急" : "关注"}
                  </span>
                </td>
                <td>
                  {alert.reagent_code} {alert.reagent_name}
                </td>
                <td>{alert.lot_no}</td>
                <td>{alert.expiry_date}</td>
                <td>{alert.days_left === 0 ? "今日到期" : `剩余 ${alert.days_left} 天`}</td>
                <td>{alert.quantity}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {alerts && !alerts.items.length ? <p className="empty">未来三十天没有到期批次</p> : null}
    </section>
  );
}
