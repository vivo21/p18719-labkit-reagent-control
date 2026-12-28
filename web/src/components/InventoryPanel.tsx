import { useEffect, useState } from "react";
import { api } from "../api";
import type { InventoryRow, User } from "../types";

export function InventoryPanel({ currentUser }: { currentUser: User }) {
  const [rows, setRows] = useState<InventoryRow[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api
      .listInventory(currentUser.id)
      .then((result) => {
        if (alive) setRows(result.items);
      })
      .catch(() => {
        if (alive) setError("库存看板加载失败");
      });
    return () => {
      alive = false;
    };
  }, [currentUser.id]);

  return (
    <section className="panel" aria-label="库存看板">
      <div className="panel-head">
        <div>
          <h2>库存看板</h2>
          <p className="muted">可用量仅统计未过期批次，过期库存单独列示</p>
        </div>
      </div>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <table>
        <thead>
          <tr>
            <th>编号</th>
            <th>试剂</th>
            <th>类别</th>
            <th>管控</th>
            <th>可用</th>
            <th>过期</th>
            <th>每日限量</th>
            <th>批次</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.code}</td>
              <td>{row.name}</td>
              <td>{row.category}</td>
              <td>{row.is_hazardous ? "危化品" : "普通"}</td>
              <td>
                {row.available_quantity} {row.unit}
              </td>
              <td>{row.expired_quantity}</td>
              <td>
                {row.daily_limit} {row.unit}
              </td>
              <td>
                {row.batches.map((batch) => (
                  <span key={batch.id} className="batch-chip">
                    {batch.lot_no} · 余 {batch.quantity} · {batch.expired ? "已过期" : `${batch.days_left} 天`}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
