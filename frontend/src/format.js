/** 把接口结果收成一句人话，禁止吐原始 JSON。 */
export function formatResult(x) {
  if (x == null) return "";
  if (typeof x === "string") return x;
  if (typeof x !== "object") return String(x);
  if (Array.isArray(x)) return `共 ${x.length} 条`;

  const 结果 = x.结果 ?? x.result;
  const 说明 = x.说明 ?? x.detail ?? x.Detail;
  const parts = [];
  if (x.模式 != null && x.窗秒 != null && 结果 == null) {
    parts.push(`闸口拨到「${x.模式}」· 悬挂窗 ${x.窗秒} 秒${x.更新时间 ? ` · 已存于 ${x.更新时间}` : ""}`);
  }
  if (结果) parts.push(String(结果));
  if (x.裁决) parts.push(`裁决 ${x.裁决}`);
  if (说明) parts.push(String(说明));
  if (x.OfferID != null) parts.push(`Offer ${x.OfferID}`);
  if (x.IP) parts.push(`IP ${x.IP}`);
  if (x.XID) parts.push(`事务 ${x.XID}`);
  if (x.悬挂闸口) {
    const g = x.悬挂闸口;
    parts.push(`开单闸口 ${typeof g === "object" ? (g.模式 ?? JSON.stringify(g)) : g}`);
  }
  if (x.悬挂档) parts.push(`开单档 ${x.悬挂档}`);
  if (x.窗秒 != null && typeof x.窗秒 === "number" && 结果 != null) parts.push(`窗${x.窗秒}s`);
  if (x.悬挂截止) parts.push(`截止 ${x.悬挂截止}`);
  if (x.悬挂规矩) parts.push(x.悬挂规矩);
  if (x.清扫超时数 != null) parts.push(`清扫超时 ${x.清扫超时数} 张`);
  if (x.租约ID != null) parts.push(`租约 ${x.租约ID}`);
  if (x.到期) parts.push(`到期 ${x.到期}`);
  if (x.lease_sec != null) {
    parts.push(
      `租约${x.lease_sec}秒 · T1 ${x.t1_ratio} · T2 ${x.t2_ratio} · 提前续${x.early_renew} · 粘滞${x.sticky_ip} · 冲突${x.conflict_probe} · 止授${x.stop_grant}`,
    );
  }
  if (x.对齐 != null) {
    parts.push(x.对齐 ? "授址与占用合缝" : "授址与占用撕裂");
    if (x.授址绑定数 != null) parts.push(`绑定${x.授址绑定数}`);
    if (x.占用数 != null) parts.push(`占用${x.占用数}`);
  }
  if (parts.length) return parts.join(" · ");
  const keys = Object.keys(x);
  if (!keys.length) return "完成";
  return keys.map((k) => `${k} ${x[k]}`).join(" · ");
}
