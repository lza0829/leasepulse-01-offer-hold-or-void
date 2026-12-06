import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

const ALLOW = "窗内可补";
const VOID = "超时作废";
const MODES = [ALLOW, VOID];

function remainText(deadline) {
  if (!deadline) return "—";
  const ms = new Date(deadline.replace(" ", "T")).getTime() - Date.now();
  const s = Math.ceil(ms / 1000);
  if (s <= 0) return "窗已关";
  return `剩 ${s}s`;
}

export default function Solicit() {
  const [clients, setClients] = useState([]);
  const [offers, setOffers] = useState([]);
  const [gate, setGate] = useState(null);
  const [gateMode, setGateMode] = useState(ALLOW);
  const [gateWin, setGateWin] = useState(30);
  const [cid, setCid] = useState(2);
  const [xid, setXid] = useState(() => "xid-" + Date.now().toString().slice(-6));
  const [oid, setOid] = useState("");
  const [reqIp, setReqIp] = useState("");
  const [msg, setMsg] = useState("");
  const [msgErr, setMsgErr] = useState(false);
  const [, setTick] = useState(0);

  const showMsg = (text, err = false) => {
    setMsg(text);
    setMsgErr(err);
  };

  const loadAll = async () => {
    const [cs, os, g] = await Promise.all([api.clients(), api.offers(), api.hangGate()]);
    setClients(cs);
    setOffers(os);
    setGate(g);
    setGateMode(g.模式);
    setGateWin(g.窗秒);
    return { os };
  };

  const loadOffers = async () => {
    setOffers(await api.offers());
  };

  useEffect(() => {
    loadAll()
      .then(({ os }) => {
        // 半晾退出再进：把最新一张 OfferID/IP 抄回输入框，闸口由上面的 gate 面板冷读
        const latest = os[0];
        if (latest) {
          setOid(String(latest.id));
          setReqIp(latest.ip || "");
        }
      })
      .catch((e) => showMsg("加载失败：" + e.message, true));
    const ticker = setInterval(() => setTick((t) => t + 1), 1000);
    const poller = setInterval(() => {
      api.offers().then(setOffers).catch(() => {});
    }, 4000);
    return () => {
      clearInterval(ticker);
      clearInterval(poller);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const doDiscover = async () => {
    try {
      const r = await api.discover({ 客户端ID: cid, 事务号: xid });
      showMsg(formatResult(r), r.结果 === "拒授");
      if (r.OfferID) {
        setOid(String(r.OfferID));
        setReqIp(r.IP || "");
      }
      await loadOffers();
    } catch (e) {
      showMsg("Discover 失败：" + e.message, true);
    }
  };

  const doRequest = async (idArg, ipArg) => {
    const id = idArg ?? +oid;
    if (!id) {
      showMsg("先抄 OfferID 再补 Request", true);
      return;
    }
    const ip = ipArg ?? (reqIp || null);
    if (idArg != null) {
      setOid(String(id));
      setReqIp(ipArg || "");
    }
    try {
      const r = await api.request({ OfferID: id, 请求IP: ip || null });
      showMsg(formatResult(r), r.结果 === "拒授");
    } catch (e) {
      showMsg(`Request 失败（OfferID=${id}）：${e.message}`, true);
    }
    await loadOffers();
  };

  const saveGate = async () => {
    try {
      const r = await api.setHangGate({ 模式: gateMode, 窗秒: Number(gateWin) || 30 });
      setGate(r);
      showMsg(formatResult(r));
      await loadOffers();
    } catch (e) {
      showMsg("拨闸口失败：" + e.message, true);
    }
  };

  const sweep = async () => {
    try {
      const r = await api.sweepHangs();
      showMsg(formatResult(r));
      await loadOffers();
    } catch (e) {
      showMsg("清扫失败：" + e.message, true);
    }
  };

  const modeIsVoid = gateMode === VOID;

  return (
    <div className="page">
      <h1>索址单</h1>
      <p className="lead">
        Discover 出 Offer 后先晾着；这张 Offer 凭同一 OfferID 能不能补 Request，只由本页的「悬挂闸口」裁决。
        窗内可补档窗内 Request 必 Ack；超时作废档窗闭作废后同 ID Request 必败。半协商页的放弃不是这道闸。
      </p>

      <div className="panel gate-panel">
        <div className="gate-head">
          <div>
            <div className="gate-title">悬挂闸口 <span className="gate-owner">索址单新开 Offer 专属</span></div>
            <div className="gate-sub">闸口冷存于后端，整页重进、重启、网段池甲→乙→甲都不丢；一次晾的 Offer 只认开单时抄下的那档。</div>
          </div>
          {gate && (
            <span className={`gate-badge ${gate.超时作废 ? "void" : "allow"}`}>
              当前：{gate.模式} · 窗 {gate.窗秒}s
            </span>
          )}
        </div>
        <div className="row gate-controls">
          <div className="seg" role="radiogroup" aria-label="悬挂闸口档位">
            {MODES.map((m) => (
              <button
                type="button"
                key={m}
                role="radio"
                aria-checked={gateMode === m}
                className={
                  "seg-btn " +
                  (gateMode === m ? (m === VOID ? "seg-void" : "seg-allow") : "seg-off")
                }
                onClick={() => setGateMode(m)}
              >
                {m}
              </button>
            ))}
          </div>
          <label className="win-label">
            悬挂窗秒（1–3600，窗长留给实现）
            <input
              type="number"
              min={1}
              max={3600}
              value={gateWin}
              onChange={(e) => setGateWin(e.target.value)}
            />
          </label>
          <button onClick={saveGate}>拨闸口并存</button>
          <button className="secondary" onClick={sweep}>清扫过期悬挂</button>
          <button className="secondary" onClick={loadAll}>刷新</button>
        </div>
        <div className={`gate-rule ${modeIsVoid ? "rule-void" : "rule-allow"}`}>
          {modeIsVoid
            ? "超时作废规矩：Discover 抄到 OfferID/IP 后晾过窗长 → 后端把 Offer 裁成「作废·悬挂超时」、半协商旁读落「超时作废」；此后凭同一 OfferID Request 必须失败，授址簿不得新增绑定、占用映不得出现该 IP。"
            : "窗内可补规矩：Discover 抄到 OfferID/IP 后，在悬挂窗内凭同一 OfferID Request 必须 Ack；授址簿新增绑定、占用映出现该 IP、半协商落「完成」、授占合缝对齐。"}
          {gate && <span className="gate-saved">冷读已存 · 更新于 {gate.更新时间}</span>}
        </div>
      </div>

      {msg && <div className={"msg" + (msgErr ? " msg-err" : "")}>{msg}</div>}

      <div className="panel">
        <div className="row">
          <label>
            客户端ID
            <select value={cid} onChange={(e) => setCid(+e.target.value)}>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.id} · {c.hostname}（首选池 {c.preferred_pool_id}）
                </option>
              ))}
            </select>
          </label>
          <label>
            事务号
            <input value={xid} onChange={(e) => setXid(e.target.value)} />
          </label>
          <button onClick={doDiscover}>Discover 抄 Offer</button>
        </div>
        <div className="row">
          <label>
            OfferID（同一 ID 补 Request）
            <input value={oid} onChange={(e) => setOid(e.target.value)} placeholder="Discover 后自动抄入" />
          </label>
          <label>
            请求IP（可空=跟 Offer）
            <input value={reqIp} onChange={(e) => setReqIp(e.target.value)} />
          </label>
          <button onClick={() => doRequest()}>Request / Ack</button>
          <button className="secondary" onClick={loadOffers}>
            刷新索址单
          </button>
        </div>
        <div className="form-hint">
          Request 确认未提交就离开本页，不会有任何后端改动：Offer 仍停在提交前的「待确认」挂起态。
        </div>
      </div>

      <div className="panel table-wrap">
        <table>
          <thead>
            <tr>
              <th>OfferID</th>
              <th>客户端</th>
              <th>池</th>
              <th>IP</th>
              <th>XID</th>
              <th>开单闸口档</th>
              <th>悬挂截止</th>
              <th>窗余</th>
              <th>Offer 态</th>
              <th>时间</th>
              <th>同 ID 补 Request</th>
            </tr>
          </thead>
          <tbody>
            {offers.map((r) => {
              const remain = r.state === "待确认" ? remainText(r.悬挂截止) : "—";
              const hot = r.state === "待确认" && r.剩余秒 != null && r.剩余秒 <= 5;
              return (
                <tr key={r.id}>
                  <td className="mono strong">{r.id}</td>
                  <td>{r.client_id}</td>
                  <td>{r.pool_id}</td>
                  <td className="mono strong">{r.ip}</td>
                  <td className="mono">{r.xid}</td>
                  <td>
                    <span className={"tag " + (r.悬挂档 === VOID ? "tag-void" : "tag-allow")}>{r.悬挂档}</span>
                  </td>
                  <td className="mono">{r.悬挂截止 || r.at}</td>
                  <td>
                    {r.state === "待确认" ? (
                      <span className={"remain " + (hot ? "remain-hot" : "remain-ok")}>{remain}</span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    <span
                      className={
                        "tag " +
                        (r.state === "已Ack"
                          ? "tag-ok"
                          : r.state === "作废"
                            ? "tag-bad"
                            : "tag-hang")
                      }
                    >
                      {r.state}
                      {r.作废原因 ? `·${r.作废原因}` : ""}
                    </span>
                  </td>
                  <td className="mono">{r.at}</td>
                  <td>
                    <button className="mini" onClick={() => doRequest(r.id, r.ip)}>
                      {r.state === "待确认" ? "凭此ID补" : "同ID再Request"}
                    </button>
                  </td>
                </tr>
              );
            })}
            {offers.length === 0 && (
              <tr>
                <td colSpan={11} className="seam-empty">
                  暂无 Offer，先 Discover。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
