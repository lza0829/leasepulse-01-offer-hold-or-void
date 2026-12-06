import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

function remainText(deadline) {
  if (!deadline) return "—";
  const s = Math.ceil((new Date(deadline.replace(" ", "T")).getTime() - Date.now()) / 1000);
  if (s <= 0) return "窗已关";
  return `剩 ${s}s`;
}

export default function Half() {
  const [rows, setRows] = useState([]);
  const [hid, setHid] = useState(1);
  const [msg, setMsg] = useState("");
  const [msgErr, setMsgErr] = useState(false);
  const [, setTick] = useState(0);

  const load = async () => setRows(await api.half());
  useEffect(() => {
    load().catch((e) => {
      setMsg("加载失败：" + e.message);
      setMsgErr(true);
    });
    // 只做秒级重绘倒计时，不自动拉取：连刷两帧之间态不会自己跳
    const t = setInterval(() => setTick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);

  const abort = async (id) => {
    try {
      const r = await api.halfAbort(id);
      setMsg(formatResult(r));
      setMsgErr(false);
    } catch (e) {
      setMsg("放弃失败（半协商ID=" + id + "）：" + e.message);
      setMsgErr(true);
    }
    await load().catch(console.error);
  };

  const stateTag = (r) => {
    const cls =
      r.state === "完成"
        ? "tag-ok"
        : r.state === "已放弃"
          ? "tag-bad"
          : r.state === "超时作废"
            ? "tag-void"
            : r.state === "失败"
              ? "tag-bad"
              : "tag-hang";
    return <span className={"tag " + cls}>{r.state}</span>;
  };

  return (
    <div className="page">
      <h1>半协商</h1>
      <p className="lead">
        停在「已 Offer、未 Request」的旁读页：这里能看到每张半协商对应的 OfferID、IP、开单悬挂档与窗余。
        本页「放弃」是操作员的显式落点，会把 Offer 置为「作废·半协商放弃」；
        它<b>不是</b>索址单的悬挂闸口，也不许用点放弃冒充超时作废——超时作废只由悬挂窗关闭裁决产生。
      </p>
      <div className="panel">
        <div className="row">
          <label>
            半协商ID
            <input type="number" value={hid} onChange={(e) => setHid(+e.target.value || 0)} />
          </label>
          <button onClick={() => abort(hid)}>放弃该半协商（显式落点）</button>
          <button className="secondary" onClick={load}>
            刷新（连刷两帧看态是否稳定）
          </button>
        </div>
        {msg && <div className={"msg" + (msgErr ? " msg-err" : "")}>{msg}</div>}
      </div>
      <div className="panel table-wrap">
        <table>
          <thead>
            <tr>
              <th>半协商ID</th>
              <th>客户端</th>
              <th>OfferID</th>
              <th>Offer IP</th>
              <th>阶段</th>
              <th>半协商态</th>
              <th>Offer 态 / 作废原因</th>
              <th>开单闸口档</th>
              <th>悬挂截止</th>
              <th>窗余</th>
              <th>时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono strong">{r.id}</td>
                <td>{r.client_id}</td>
                <td className="mono strong">{r.offer_id ?? "—"}</td>
                <td className="mono strong">{r.OfferIP || "—"}</td>
                <td>{r.stage}</td>
                <td>{stateTag(r)}</td>
                <td>
                  {r.Offer态 ? (
                    <span className={"tag " + (r.Offer态 === "已Ack" ? "tag-ok" : r.Offer态 === "作废" ? "tag-bad" : "tag-hang")}>
                      {r.Offer态}
                      {r.作废原因 ? `·${r.作废原因}` : ""}
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td>{r.悬挂档 ? <span className={"tag " + (r.悬挂档 === "超时作废" ? "tag-void" : "tag-allow")}>{r.悬挂档}</span> : "—"}</td>
                <td className="mono">{r.悬挂截止 || r.at}</td>
                <td>
                  {r.Offer态 === "待确认" ? (
                    <span className={"remain " + (r.剩余秒 != null && r.剩余秒 <= 5 ? "remain-hot" : "remain-ok")}>
                      {remainText(r.悬挂截止)}
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="mono">{r.at}</td>
                <td>
                  {r.state === "进行中" ? (
                    <button className="mini" onClick={() => abort(r.id)}>
                      放弃
                    </button>
                  ) : (
                    <span className="muted-text">已落定</span>
                  )}
                </td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={12} className="seam-empty">
                  暂无半协商记录。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
