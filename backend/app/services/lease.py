from __future__ import annotations
from app.db import (
    db,
    GATE_ALLOW_SUPPLEMENT,
    GATE_TIMEOUT_VOID,
    GATE_MODES,
    DEFAULT_HANG_WINDOW_SEC,
)
from app.services.common import add_seconds, ip_from_pool, now, row, rows, parse_ts, remaining_seconds


def log(conn, kind: str, detail: str) -> None:
    conn.execute("INSERT INTO events(kind, detail, at) VALUES (?,?,?)", (kind, detail, now()))


def policy(conn) -> dict:
    return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


# ---------------------------------------------------------------------------
# 悬挂闸口：只归索址单新开 Offer 的悬挂窗裁决使用。
# 两档：窗内可补（窗内凭同一 OfferID Request 必须 Ack）；
#       超时作废（窗闭 Offer 作废后，同一 OfferID Request 必须失败、不新增绑定）。
# 半协商页的「放弃」是独立落点（void_reason=半协商放弃），不是本闸口，
# 也绝不允许拿它冒充超时作废（void_reason=悬挂超时）。
# ---------------------------------------------------------------------------

def gate_row(conn):
    g = conn.execute("SELECT * FROM hang_gate WHERE id=1").fetchone()
    if g is None:  # 理论上 init_schema 已插，兜底
        conn.execute(
            "INSERT INTO hang_gate(id, mode, window_sec, updated_at) VALUES (1, ?, ?, ?)",
            (GATE_ALLOW_SUPPLEMENT, DEFAULT_HANG_WINDOW_SEC, now()),
        )
        g = conn.execute("SELECT * FROM hang_gate WHERE id=1").fetchone()
    return g


def gate_view(g) -> dict:
    mode = g["mode"]
    return {
        "模式": mode,
        "窗秒": int(g["window_sec"]),
        "更新时间": g["updated_at"],
        "窗内可补": mode == GATE_ALLOW_SUPPLEMENT,
        "超时作废": mode == GATE_TIMEOUT_VOID,
    }


def get_hang_gate() -> dict:
    with db() as conn:
        return gate_view(gate_row(conn))


def set_hang_gate(fields: dict) -> dict:
    mode = fields.get("mode")
    window_sec = fields.get("window_sec")
    with db() as conn:
        g = gate_row(conn)
        new_mode = mode if mode is not None else g["mode"]
        if new_mode not in GATE_MODES:
            raise ValueError("悬挂闸口模式只能是「窗内可补」或「超时作废」")
        if window_sec is not None:
            try:
                window_sec = int(window_sec)
            except (TypeError, ValueError):
                raise ValueError("悬挂窗秒必须是整数")
            if not (1 <= window_sec <= 3600):
                raise ValueError("悬挂窗秒需在 1–3600 之间")
        new_win = window_sec if window_sec is not None else int(g["window_sec"])
        ts = now()
        conn.execute(
            "UPDATE hang_gate SET mode=?, window_sec=?, updated_at=? WHERE id=1",
            (new_mode, new_win, ts),
        )
        log(conn, "悬挂闸口", f"拨闸口→{new_mode} 悬挂窗 {new_win}s（只约束此后新开的 Offer）")
        return gate_view(gate_row(conn))


def _offer_deadline(off) -> str:
    deadline = off["hang_deadline"] if "hang_deadline" in off.keys() else None
    if deadline:
        return deadline
    win = int(off["hang_window_sec"] or DEFAULT_HANG_WINDOW_SEC) if "hang_window_sec" in off.keys() else DEFAULT_HANG_WINDOW_SEC
    return add_seconds(off["at"], win)


def _offer_expired(off) -> bool:
    return parse_ts(now()) >= parse_ts(_offer_deadline(off))


def _mark_offer_timeout(conn, off) -> None:
    """窗闭裁决：Offer 落「作废/悬挂超时」，半协商旁读落「超时作废」，脉迹留痕。"""
    conn.execute(
        "UPDATE offers SET state='作废', void_reason='悬挂超时' WHERE id=? AND state='待确认'",
        (off["id"],),
    )
    conn.execute(
        "UPDATE half_nego SET state='超时作废' WHERE offer_id=? AND state='进行中'",
        (off["id"],),
    )
    log(
        conn,
        "悬挂",
        f"Offer={off['id']} IP={off['ip']} 开单闸口={off['hang_mode']} "
        f"窗秒={off['hang_window_sec']} 截止={_offer_deadline(off)} → 窗闭超时作废",
    )


def sweep_hangs_conn(conn) -> int:
    """把所有窗已关仍挂「待确认」的 Offer 按悬挂窗规矩裁成超时作废。返回清扫数。"""
    n = 0
    for off in conn.execute("SELECT * FROM offers WHERE state='待确认'").fetchall():
        if _offer_expired(off):
            _mark_offer_timeout(conn, off)
            n += 1
    return n


def sweep_hangs() -> dict:
    with db() as conn:
        n = sweep_hangs_conn(conn)
        return {"结果": "完成", "清扫超时数": n, "悬挂闸口": gate_view(gate_row(conn))}


def _supplement_rejected(conn, off, reason: str) -> dict:
    """作废档补 Request 的失败账：拒授壁留迹、脉迹卷留痕，绝不新增授址绑定。"""
    conn.execute(
        "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
        (off["client_id"], f"悬挂补Request被拒 Offer={off['id']}：{reason}", now()),
    )
    log(conn, "悬挂", f"补Request失败 Offer={off['id']} 闸口={off['hang_mode']} 原因={reason}")
    return {
        "结果": "拒授",
        "裁决": "失败",
        "成败": "失败",
        "OfferID": off["id"],
        "IP": off["ip"],
        "悬挂档": off["hang_mode"],
        "说明": reason,
    }


def _offer_view(r) -> dict:
    d = dict(r)
    deadline = d.get("hang_deadline") or _offer_deadline(r)
    d["悬挂档"] = d.get("hang_mode") or GATE_ALLOW_SUPPLEMENT
    d["悬挂窗秒"] = int(d.get("hang_window_sec") or DEFAULT_HANG_WINDOW_SEC)
    d["悬挂截止"] = deadline
    d["剩余秒"] = remaining_seconds(deadline)
    d["作废原因"] = d.get("void_reason") or ""
    if d["state"] == "待确认":
        d["悬挂旁态"] = f"窗内挂起·剩{d['剩余秒']}s" if (d["剩余秒"] is not None and d["剩余秒"] > 0) else "窗已关待裁"
    else:
        d["悬挂旁态"] = d["state"]
    return d


# ---------------------------------------------------------------------------
# 基础读模型
# ---------------------------------------------------------------------------

def list_pools() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM pools ORDER BY id").fetchall())


def list_clients() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM clients ORDER BY id").fetchall())


def list_offers() -> list[dict]:
    with db() as conn:
        sweep_hangs_conn(conn)
        return [_offer_view(r) for r in conn.execute("SELECT * FROM offers ORDER BY id DESC").fetchall()]


def list_leases() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM leases ORDER BY id DESC").fetchall())


def list_renewals() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM renewals ORDER BY id DESC").fetchall())


def list_naks() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM naks ORDER BY id DESC").fetchall())


def list_half() -> list[dict]:
    with db() as conn:
        sweep_hangs_conn(conn)
        out = []
        for h in conn.execute("SELECT * FROM half_nego ORDER BY id DESC").fetchall():
            d = dict(h)
            if h["offer_id"]:
                off = conn.execute("SELECT * FROM offers WHERE id=?", (h["offer_id"],)).fetchone()
                if off:
                    ov = _offer_view(off)
                    d["OfferIP"] = ov["ip"]
                    d["Offer态"] = ov["state"]
                    d["悬挂档"] = ov["悬挂档"]
                    d["悬挂截止"] = ov["悬挂截止"]
                    d["剩余秒"] = ov["剩余秒"]
                    d["作废原因"] = ov["作废原因"]
            out.append(d)
        return out


def list_occupancy() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM occupancy ORDER BY ip").fetchall())


def list_events() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 120").fetchall())


def get_policy() -> dict:
    with db() as conn:
        return policy(conn)


def set_policy(fields: dict) -> dict:
    allowed = {"lease_sec", "t1_ratio", "t2_ratio", "early_renew", "sticky_ip", "conflict_probe", "stop_grant"}
    vals = {k: v for k, v in fields.items() if k in allowed}
    if not vals:
        raise ValueError("无有效字段")
    sets = ", ".join(f"{k}=?" for k in vals)
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(vals.values()))
        log(conn, "脉钉", str(vals))
        return policy(conn)


def _used_hosts(conn, pool_id: int) -> set[int]:
    used = set()
    for r in conn.execute(
        "SELECT ip FROM leases WHERE pool_id=? AND state IN ('绑定','续租中','将到期')",
        (pool_id,),
    ):
        used.add(int(r["ip"].rsplit(".", 1)[-1]))
    for r in conn.execute(
        "SELECT ip FROM offers WHERE pool_id=? AND state='待确认'",
        (pool_id,),
    ):
        used.add(int(r["ip"].rsplit(".", 1)[-1]))
    return used


def _pick_ip(conn, pool: dict, client: dict) -> str | None:
    pol = policy(conn)
    used = _used_hosts(conn, pool["id"])
    if pol.get("sticky_ip") == "是":
        last = row(
            conn.execute(
                "SELECT ip FROM leases WHERE client_id=? AND pool_id=? ORDER BY id DESC LIMIT 1",
                (client["id"], pool["id"]),
            ).fetchone()
        )
        if last:
            host = int(last["ip"].rsplit(".", 1)[-1])
            if host not in used and pool["start_host"] <= host <= pool["end_host"]:
                return last["ip"]
    for host in range(pool["start_host"], pool["end_host"] + 1):
        if host not in used:
            return ip_from_pool(pool["network"], host)
    return None


def discover(client_id: int, xid: str) -> dict:
    with db() as conn:
        pol = policy(conn)
        if pol.get("stop_grant") == "是":
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (client_id, "止授中拒 Discover", now()),
            )
            log(conn, "拒授", f"client={client_id} 止授")
            return {"结果": "拒授", "说明": "止授中"}
        client = row(conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone())
        if not client:
            raise ValueError("无此客户端")
        pool_id = client["preferred_pool_id"] or 1
        pool = row(conn.execute("SELECT * FROM pools WHERE id=?", (pool_id,)).fetchone())
        ip = _pick_ip(conn, pool, client)
        if not ip:
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (client_id, "池耗尽", now()),
            )
            log(conn, "拒授", f"池耗尽 client={client_id}")
            return {"结果": "拒授", "说明": "池耗尽"}
        if pol.get("conflict_probe") == "是":
            # demo: host ending with 9 treated as conflict
            if ip.endswith(".9"):
                alt = _pick_ip(conn, pool, client)
                # mark .9 used fictively by inserting a phantom occupancy without lease
                conn.execute(
                    "INSERT OR REPLACE INTO occupancy(ip, lease_id, client_mac, state, at) VALUES (?,?,?,?,?)",
                    (ip, None, "冲突探测", "冲突", now()),
                )
                used = _used_hosts(conn, pool["id"])
                used.add(int(ip.rsplit(".", 1)[-1]))
                ip = None
                for host in range(pool["start_host"], pool["end_host"] + 1):
                    if host not in used:
                        ip = ip_from_pool(pool["network"], host)
                        break
                if not ip:
                    return {"结果": "拒授", "说明": "冲突后无空闲"}
        # 开单瞬间抄录当前悬挂闸口：这张 Offer 此后只认这一档（同一次晾 Offer 只许一种闸口）
        gate = gate_view(gate_row(conn))
        t0 = now()
        deadline = add_seconds(t0, gate["窗秒"])
        cur = conn.execute(
            """INSERT INTO offers(client_id, pool_id, ip, xid, state, at,
                                  hang_mode, hang_window_sec, hang_deadline, void_reason)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (client_id, pool["id"], ip, xid, "待确认", t0,
             gate["模式"], gate["窗秒"], deadline, ""),
        )
        oid = cur.lastrowid
        conn.execute(
            "INSERT INTO half_nego(client_id, offer_id, stage, state, at) VALUES (?,?,?,?,?)",
            (client_id, oid, "已Offer待Request", "进行中", t0),
        )
        log(
            conn,
            "索址",
            f"Discover→Offer={oid} IP={ip} xid={xid} 挂起 闸口={gate['模式']} "
            f"窗秒={gate['窗秒']} 截止={deadline}",
        )
        return {
            "结果": "完成",
            "OfferID": oid,
            "IP": ip,
            "XID": xid,
            "悬挂闸口": gate["模式"],
            "窗秒": gate["窗秒"],
            "悬挂截止": deadline,
            "悬挂规矩": (
                "窗内凭同一 OfferID Request 必须 Ack"
                if gate["模式"] == GATE_ALLOW_SUPPLEMENT
                else "窗闭即超时作废，作废后同一 OfferID Request 必须失败"
            ),
        }


def request_ack(offer_id: int, requested_ip: str | None = None) -> dict:
    with db() as conn:
        pol = policy(conn)
        if pol.get("stop_grant") == "是":
            return {"结果": "拒授", "裁决": "失败", "说明": "止授中"}
        off = row(conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone())
        if not off:
            raise ValueError("无此 Offer")

        # 悬挂窗裁决（只听这张 Offer 开单时抄下的闸口档与截止时间，不看半协商放弃落点）
        if off["state"] == "待确认" and _offer_expired(off):
            _mark_offer_timeout(conn, off)
            off = row(conn.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone())

        if off["state"] == "作废":
            if off["void_reason"] == "悬挂超时":
                reason = "悬挂窗已关闭，Offer 已按「超时作废」落账，同一 OfferID 不得补 Request"
            elif off["void_reason"] == "半协商放弃":
                reason = "该 Offer 已在半协商页被显式放弃作废，放弃不是悬挂闸口、不能再补 Request"
            elif off["void_reason"] == "Request不符":
                reason = "Request 地址与 Offer 不符，Offer 已作废"
            else:
                reason = "Offer 已作废，同一 OfferID 不得补 Request"
            return _supplement_rejected(conn, off, reason)

        if off["state"] == "已Ack":
            raise ValueError("该 Offer 已 Ack，不能重复 Request")

        # 仍在悬挂窗内、Offer 待确认：走原地址一致性校验与 Ack 落账
        req_ip = requested_ip or off["ip"]
        if req_ip != off["ip"]:
            conn.execute(
                "INSERT INTO naks(client_id, reason, at) VALUES (?,?,?)",
                (off["client_id"], f"Request地址{req_ip}与Offer不符", now()),
            )
            conn.execute(
                "UPDATE offers SET state='作废', void_reason='Request不符' WHERE id=?",
                (offer_id,),
            )
            conn.execute(
                "UPDATE half_nego SET state='失败' WHERE offer_id=? AND state='进行中'",
                (offer_id,),
            )
            log(conn, "拒授", f"NAK offer={offer_id} Request地址{req_ip}≠Offer {off['ip']}")
            return {
                "结果": "拒授",
                "裁决": "失败",
                "OfferID": offer_id,
                "IP": off["ip"],
                "悬挂档": off["hang_mode"],
                "说明": "Request与Offer不符",
            }
        lease_sec = int(pol["lease_sec"])
        t1 = int(lease_sec * float(pol["t1_ratio"]))
        t2 = int(lease_sec * float(pol["t2_ratio"]))
        t0 = now()
        cur = conn.execute(
            """INSERT INTO leases(client_id, pool_id, offer_id, ip, state, bound_at, t1_at, t2_at, expire_at, xid)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                off["client_id"],
                off["pool_id"],
                offer_id,
                off["ip"],
                "绑定",
                t0,
                add_seconds(t0, t1),
                add_seconds(t0, t2),
                add_seconds(t0, lease_sec),
                off["xid"],
            ),
        )
        lid = cur.lastrowid
        client = row(conn.execute("SELECT * FROM clients WHERE id=?", (off["client_id"],)).fetchone())
        conn.execute(
            "INSERT OR REPLACE INTO occupancy(ip, lease_id, client_mac, state, at) VALUES (?,?,?,?,?)",
            (off["ip"], lid, client["mac"], "占用", t0),
        )
        conn.execute("UPDATE offers SET state='已Ack' WHERE id=?", (offer_id,))
        conn.execute(
            "UPDATE half_nego SET state='完成' WHERE offer_id=? AND state='进行中'",
            (offer_id,),
        )
        log(
            conn,
            "授址",
            f"Ack Offer={offer_id} lease={lid} ip={off['ip']} 凭闸口档={off['hang_mode']} 窗内补件成功",
        )
        return {
            "结果": "完成",
            "裁决": "Ack",
            "成败": "成功",
            "租约ID": lid,
            "OfferID": offer_id,
            "IP": off["ip"],
            "悬挂档": off["hang_mode"],
            "悬挂截止": off["hang_deadline"],
        }


def renew(lease_id: int, kind: str = "T1") -> dict:
    with db() as conn:
        pol = policy(conn)
        lease = row(conn.execute("SELECT * FROM leases WHERE id=?", (lease_id,)).fetchone())
        if not lease or lease["state"] in ("已回收",):
            raise ValueError("无有效租约")
        if pol.get("early_renew") == "否" and kind == "提前":
            conn.execute("INSERT INTO renewals(lease_id, kind, result, detail, at) VALUES (?,?,?,?,?)",
                (lease_id, kind, "拒绝", "禁止提前续租", now()))
            log(conn, "续租", f"拒提前 lease={lease_id}")
            return {"结果": "拒绝", "说明": "禁止提前续租"}
        if pol.get("stop_grant") == "是" and lease["state"] == "绑定":
            # stop_grant blocks new grants; renew of bound still allowed unless we say otherwise
            pass
        lease_sec = int(pol["lease_sec"])
        t1 = int(lease_sec * float(pol["t1_ratio"]))
        t2 = int(lease_sec * float(pol["t2_ratio"]))
        t0 = now()
        conn.execute(
            "UPDATE leases SET state='续租中', bound_at=?, t1_at=?, t2_at=?, expire_at=? WHERE id=?",
            (t0, add_seconds(t0, t1), add_seconds(t0, t2), add_seconds(t0, lease_sec), lease_id),
        )
        conn.execute("UPDATE leases SET state='绑定' WHERE id=?", (lease_id,))
        conn.execute(
            "INSERT INTO renewals(lease_id, kind, result, detail, at) VALUES (?,?,?,?,?)",
            (lease_id, kind, "成功", f"新到期 {add_seconds(t0, lease_sec)}", t0),
        )
        log(conn, "续租", f"lease={lease_id} kind={kind}")
        return {"结果": "完成", "租约ID": lease_id, "到期": add_seconds(t0, lease_sec)}


def expire_reclaim(lease_id: int) -> dict:
    with db() as conn:
        lease = row(conn.execute("SELECT * FROM leases WHERE id=?", (lease_id,)).fetchone())
        if not lease:
            raise ValueError("无此租约")
        conn.execute("UPDATE leases SET state='已回收' WHERE id=?", (lease_id,))
        conn.execute("DELETE FROM occupancy WHERE lease_id=?", (lease_id,))
        log(conn, "回收", f"lease={lease_id} ip={lease['ip']}")
        return {"结果": "完成", "IP": lease["ip"]}


def abandon_half(half_id: int) -> dict:
    """半协商页显式放弃：独立落点。把对应 Offer 置「作废/半协商放弃」，
    但它不是悬挂闸口的超时作废，二者在 void_reason 与脉迹种类上严格分开。"""
    with db() as conn:
        h = row(conn.execute("SELECT * FROM half_nego WHERE id=?", (half_id,)).fetchone())
        if not h or h["state"] != "进行中":
            raise ValueError("无进行中半协商（可能已随悬挂窗超时落「超时作废」）")
        if h["offer_id"]:
            conn.execute(
                "UPDATE offers SET state='作废', void_reason='半协商放弃' WHERE id=?",
                (h["offer_id"],),
            )
        conn.execute("UPDATE half_nego SET state='已放弃' WHERE id=?", (half_id,))
        log(conn, "半协商", f"显式放弃 half={half_id} offer={h['offer_id']}（半协商落点，非悬挂超时）")
        return {"结果": "完成", "说明": "已放弃（显式落点，不等于悬挂超时作废）"}


def verify_snapshot() -> dict:
    with db() as conn:
        sweep_hangs_conn(conn)
        leases = rows(
            conn.execute(
                "SELECT id, ip, state, client_id, offer_id FROM leases WHERE state IN ('绑定','续租中','将到期')"
            ).fetchall()
        )
        occ = rows(conn.execute("SELECT * FROM occupancy").fetchall())
        occ_ips = {o["ip"] for o in occ if o["state"] == "占用"}
        lease_ips = {l["ip"] for l in leases}

        offer_states = {
            r["state"]: r["c"]
            for r in conn.execute("SELECT state, COUNT(*) AS c FROM offers GROUP BY state").fetchall()
        }
        hanging = []
        for r in conn.execute(
            "SELECT id, client_id, pool_id, ip, state, hang_mode, hang_deadline, at "
            "FROM offers WHERE state='待确认' ORDER BY id DESC"
        ).fetchall():
            v = _offer_view(r)
            hanging.append(
                {
                    "OfferID": v["id"],
                    "客户端": v["client_id"],
                    "IP": v["ip"],
                    "悬挂档": v["悬挂档"],
                    "悬挂截止": v["悬挂截止"],
                    "剩余秒": v["剩余秒"],
                }
            )
        void_timeout = conn.execute(
            "SELECT COUNT(*) AS c FROM offers WHERE void_reason='悬挂超时'"
        ).fetchone()["c"]
        return {
            "授址绑定数": len(leases),
            "占用数": len(occ_ips),
            "仅授址有": sorted(lease_ips - occ_ips),
            "仅占用有": sorted(occ_ips - lease_ips),
            "对齐": lease_ips == occ_ips,
            "悬挂账": {
                "窗内待补": offer_states.get("待确认", 0),
                "已Ack": offer_states.get("已Ack", 0),
                "作废合计": offer_states.get("作废", 0),
                "超时作废": void_timeout,
                "半协商放弃": conn.execute(
                    "SELECT COUNT(*) AS c FROM offers WHERE void_reason='半协商放弃'"
                ).fetchone()["c"],
            },
            "悬挂中": hanging,
            "悬挂闸口": gate_view(gate_row(conn)),
        }
