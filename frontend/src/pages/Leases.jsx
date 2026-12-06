import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Leases() {
  const [rows, setRows] = useState([]);
  useEffect(() => { api.leases().then(setRows).catch(console.error); }, []);
  return (
    <div className="page">
      <h1>授址簿</h1>
      <p className="lead">已绑定租约与 T1/T2/到期。每条新绑定回链来源 OfferID；悬挂超时作废的 Offer 在这里查不到绑定。续租鼓和到期镰都认这里的 ID。</p>
      <div className="panel table-wrap">
        <table>
          <thead>
            <tr>
              <th>租约ID</th>
              <th>来源OfferID</th>
              <th>客户端</th>
              <th>IP</th>
              <th>态</th>
              <th>绑定时间</th>
              <th>T1</th>
              <th>T2</th>
              <th>到期</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono strong">{r.id}</td>
                <td className="mono">{r.offer_id ?? "种子"}</td>
                <td>{r.client_id}</td>
                <td className="mono strong">{r.ip}</td>
                <td>
                  <span className={"tag " + (r.state === "绑定" ? "tag-ok" : r.state === "已回收" ? "tag-bad" : "tag-hang")}>{r.state}</span>
                </td>
                <td className="mono">{r.bound_at}</td>
                <td className="mono">{r.t1_at}</td>
                <td className="mono">{r.t2_at}</td>
                <td className="mono">{r.expire_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
