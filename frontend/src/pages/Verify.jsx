import React, { useEffect, useState } from "react";
import { api } from "../api";

function ChipList({ title, items, tone }) {
  return (
    <div className={`seam-block ${tone || ""}`}>
      <div className="seam-title">{title}</div>
      {items.length === 0 ? (
        <div className="seam-empty">无</div>
      ) : (
        <div className="seam-chips">
          {items.map((ip) => (
            <span key={ip} className="chip">{ip}</span>
          ))}
        </div>
      )}
    </div>
  );
}

function remainText(deadline) {
  if (!deadline) return "—";
  const s = Math.ceil((new Date(deadline.replace(" ", "T")).getTime() - Date.now()) / 1000);
  if (s <= 0) return "窗已关";
  return `剩 ${s}s`;
}

export default function Verify() {
  const [v, setV] = useState(null);
  const [, setTick] = useState(0);
  const load = async () => setV(await api.verify());
  useEffect(() => {
    load().catch(console.error);
    const t = setInterval(() => setTick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);
  const ok = v?.对齐;
  const hz = v?.悬挂账 || {};
  const gate = v?.悬挂闸口;
  return (
    <div className="page">
      <h1>授占合缝</h1>
      <p className="lead">
        把授址簿里仍绑定的地址集合，和占用映里仍标占用的地址集合并在一起看。合缝则两边集合一致；撕裂时分别列出仅授址有、仅占用有。
        下方另摊开悬挂账：窗内待补的 Offer 尚未绑定属正常；超时作废的 Offer 绝不能出现在授址簿/占用映里。
      </p>
      <div className="panel">
        <div className="row">
          <button className="secondary" onClick={load}>重算合缝</button>
          {v && (
            <span className={`seam-badge ${ok ? "ok" : "bad"}`}>
              {ok ? "合缝" : "撕裂"}
            </span>
          )}
          {gate && (
            <span className={`gate-badge ${gate.超时作废 ? "void" : "allow"}`}>
              悬挂闸口：{gate.模式} · 窗 {gate.窗秒}s
            </span>
          )}
        </div>
        {v && (
          <div className="kpi" style={{ marginTop: 12 }}>
            <div className="cell">
              <div className="n">{v.授址绑定数}</div>
              <div className="l">授址绑定</div>
            </div>
            <div className="cell">
              <div className="n">{v.占用数}</div>
              <div className="l">占用映占用</div>
            </div>
            <div className="cell">
              <div className="n">{(v.仅授址有 || []).length}</div>
              <div className="l">仅授址有</div>
            </div>
            <div className="cell">
              <div className="n">{(v.仅占用有 || []).length}</div>
              <div className="l">仅占用有</div>
            </div>
            <div className="cell">
              <div className="n">{hz.窗内待补 ?? 0}</div>
              <div className="l">悬挂窗内待补</div>
            </div>
            <div className="cell">
              <div className="n">{hz.超时作废 ?? 0}</div>
              <div className="l">悬挂超时作废</div>
            </div>
            <div className="cell">
              <div className="n">{hz.半协商放弃 ?? 0}</div>
              <div className="l">半协商显式放弃</div>
            </div>
          </div>
        )}
      </div>
      {v && (
        <div className="panel seam-grid">
          <ChipList title="仅在授址簿" items={v.仅授址有 || []} tone="warn" />
          <ChipList title="仅在占用映" items={v.仅占用有 || []} tone="danger" />
        </div>
      )}
      {v && (v.悬挂中 || []).length > 0 && (
        <div className="panel table-wrap">
          <div className="seam-title">同窗对帐 · 窗内挂起的 Offer（OfferID / IP / 闸口档 / 截止 四处同抄）</div>
          <table>
            <thead>
              <tr><th>OfferID</th><th>客户端</th><th>IP</th><th>开单闸口档</th><th>悬挂截止</th><th>窗余</th></tr>
            </thead>
            <tbody>
              {v.悬挂中.map((h) => (
                <tr key={h.OfferID}>
                  <td className="mono strong">{h.OfferID}</td>
                  <td>{h.客户端}</td>
                  <td className="mono strong">{h.IP}</td>
                  <td>
                    <span className={"tag " + (h.悬挂档 === "超时作废" ? "tag-void" : "tag-allow")}>{h.悬挂档}</span>
                  </td>
                  <td className="mono">{h.悬挂截止}</td>
                  <td><span className="remain remain-ok">{remainText(h.悬挂截止)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
