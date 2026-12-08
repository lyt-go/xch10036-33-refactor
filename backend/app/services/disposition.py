"""荷载异常 → 维修处置关系：受理绑定、凭据取件、依据追溯与现场勘察冲突处置。

设计要点（对应重构需求）：

1. **关系选择规则保持不变**：标记异常时先找同一桥梁下既有维修方案
   （维修方案.对应病害 → 病害.对应桥梁），找不到则保留同桥病害边。
2. **受理即冻结**：首次标记异常时生成处置受理单（处置凭据），把当时选中的
   关系目标与荷载结果依据快照存入单据；此后关系不再随数据变化漂移。
3. **重投幂等**：旧页面中断后重发同一动作，按来源试验找回原受理单，只追加
   重投事件，绝不按新数据重新选择（后登记的同桥方案不会顶替原办理对象）。
4. **新异常走新规则**：另一笔合法异常是新的受理单，按原优先级自然采用新方案；
   两张单、两个入口各自核对不同的实际处置。
5. **勘察单槽位互斥**：同一（桥梁/支座/点位）的实地勘察只允许一人有效提交；
   抢占失败者可查到胜者与承接去向；重复提交只回一份有效勘察。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.relations import relation_summary, summarize_row
from app.store import store

CASE_KIND = "disposition_case"
ORDER_KIND = "survey_order"
QUAL_KIND = "survey_qualification"
CORRECTION_KIND = "location_correction"
CONFLICT_KIND = "survey_conflict"
REPORT_KIND = "survey_report"
SLOT_KIND = "survey_slot"

RULE_PLAN_FIRST = "same_bridge_repair_plan_first"
RULE_DEFECT_EDGE = "same_bridge_defect_edge"

CASE_STATUS_ACCEPTED = "已受理"
CASE_STATUS_CLAIMED = "已取件"
CASE_STATUS_APPROVED = "审批通过"
CASE_STATUS_CLOSED = "已办结"

ORDER_BOOKED = "已预约"
ORDER_SUPPLEMENT_APPROVED = "补勘已批准"
ORDER_SURVEYING = "勘察中"
ORDER_CONFLICT = "开勘冲突"
ORDER_SUBMITTED = "已提交"
ORDER_TRANSFERRED = "已转交"

CONFLICT_OPEN = "冲突待裁决"
CONFLICT_RESOLVED = "已裁决"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _event(kind: str, actor: str | None, detail: str, **extra: Any) -> dict[str, Any]:
    event = {"at": now_text(), "type": kind, "actor": actor or "", "detail": detail}
    event.update(extra)
    return event


def select_target(bridge_name: str) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """沿既有规则选择处置关系目标。

    返回 ``(target_module, target_row, rule)``：
    - 先返回同桥既有维修方案（沿用 domain.on_load_test_result 的遍历口径）；
    - 没有方案时返回同桥第一条病害记录（保留病害边）；
    - 桥梁下连病害都没有时返回 ``(None, None, None)``。
    """
    for rp_row in store.rows("repair_plan"):
        defect_ref = rp_row.get("对应病害", "")
        for d_row in store.rows("defect_record"):
            if d_row.get("病害编号") == defect_ref and d_row.get("对应桥梁") == bridge_name:
                return "repair_plan", rp_row, RULE_PLAN_FIRST
    for d_row in store.rows("defect_record"):
        if d_row.get("对应桥梁") == bridge_name:
            return "defect_record", d_row, RULE_DEFECT_EDGE
    return None, None, None


class DispositionService:
    """维修处置受理清单与现场勘察的领域服务（路由薄层调用本类）。"""

    # ------------------------------------------------------------------
    # 荷载异常受理（由 LoadTestService._post_action 调用）
    # ------------------------------------------------------------------

    def record_abnormal_result(self, entry: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """标记异常的受理入口；幂等。返回 ``(受理单, 是否为重放)``。"""
        source_id = int(entry["id"])
        bridge_name = entry.get("对应桥梁", "")
        with store.wf_transaction() as tx:
            existing = tx.find(CASE_KIND, source_module="load_test", source_id=source_id)
            if existing is not None:
                # 旧页面重投 / 响应中断后的重试：沿用原受理关系，不重新选择。
                existing["resubmit_count"] = int(existing.get("resubmit_count", 0)) + 1
                existing["last_resubmit_at"] = now_text()
                existing.setdefault("events", []).append(
                    _event(
                        "resubmit", entry.get("试验人") or "试验员",
                        "旧页面重投「标记异常」，按原处置凭据取回原受理关系，未重新绑定方案",
                        resubmit_count=existing["resubmit_count"],
                    )
                )
                existing["updated_at"] = now_text()
                tx.update(existing)
                self._write_case_edges(tx, existing)
                return existing, True

            target_module, target_row, rule = select_target(bridge_name)
            if target_row is None:
                # 与旧逻辑一致：桥下列不出任何病害/方案时不产生关系边，
                # 但仍登记受理单，便于试验员凭结果追查。
                target = None
                edge_type = None
            else:
                edge_type = "test_to_repair" if target_module == "repair_plan" else "test_to_defect"
                target = {
                    "module": target_module,
                    "id": int(target_row["id"]),
                    "no": target_row.get("方案编号") if target_module == "repair_plan"
                    else target_row.get("病害编号"),
                    "summary": relation_summary(target_module, target_row),
                    "snapshot": dict(target_row),
                }

            case_id = tx.next_global_id()
            case_no = f"DISP-{case_id:04d}"
            basis = {
                key: entry.get(key)
                for key in (
                    "试验编号", "对应桥梁", "试验类型", "加载工况", "最大挠度",
                    "残余变形", "试验人", "试验日期", "status",
                )
            }
            case = {
                "id": case_id,
                "kind": CASE_KIND,
                "no": case_no,
                "case_no": case_no,
                "credential": case_no,
                "source_module": "load_test",
                "source_id": source_id,
                "source_no": entry.get("试验编号", ""),
                "bridge": bridge_name,
                "tester": entry.get("试验人", ""),
                "result_basis": basis,
                "selection": {
                    "rule": rule,
                    "rule_label": (
                        "先找同一桥梁既有维修方案；没有方案时保留同一桥梁病害边"
                        if rule else "同桥暂无可关联的维修方案或病害"
                    ),
                    "edge_type": edge_type,
                    "decided_at": now_text(),
                },
                "target": target,
                "status": CASE_STATUS_ACCEPTED,
                "handler": None,
                "handler_claimed_at": None,
                "approver": None,
                "approved_at": None,
                "resubmit_count": 0,
                "events": [
                    _event(
                        "accepted", entry.get("试验人") or "试验员",
                        f"荷载结果标记异常并受理，按「{rule}」建立处置关系："
                        f"{target['summary'] if target else '无可用关系目标'}",
                    )
                ],
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(case)
            self._write_case_edges(tx, case)
            return case, False

    @staticmethod
    def _write_case_edges(tx, case: dict[str, Any]) -> None:
        """把受理关系写成既有 cross_refs 边（现有查看入口继续可用）。"""
        tx.add_cross_ref(
            "load_test", int(case["source_id"]),
            CASE_KIND, int(case["id"]), "test_to_disposition",
        )
        tx.add_cross_ref(
            CASE_KIND, int(case["id"]),
            "load_test", int(case["source_id"]), "disposition_source",
        )
        target = case.get("target")
        if target:
            edge_type = (
                "test_to_repair" if target["module"] == "repair_plan"
                else "test_to_defect"
            )
            # 来源试验 -> 当时选中的具体对象（与重构前完全相同的边类型）
            tx.add_cross_ref(
                "load_test", int(case["source_id"]),
                target["module"], int(target["id"]), edge_type,
            )
            tx.add_cross_ref(
                CASE_KIND, int(case["id"]),
                target["module"], int(target["id"]), "disposition_binds",
            )

    # ------------------------------------------------------------------
    # 维修待处理清单 / 凭据取件 / 审批 / 依据追溯
    # ------------------------------------------------------------------

    def list_cases(self, *, bridge: str | None = None, status: str | None = None,
                   target_kind: str | None = None, keyword: str | None = None,
                   page: int = 1, size: int = 50) -> dict[str, Any]:
        cases = store.wf_list(CASE_KIND)
        if bridge:
            cases = [c for c in cases if bridge.casefold() in str(c.get("bridge", "")).casefold()]
        if status:
            cases = [c for c in cases if c.get("status") == status]
        if target_kind:
            cases = [c for c in cases if (c.get("target") or {}).get("module") == target_kind]
        if keyword:
            kw = keyword.casefold()
            cases = [
                c for c in cases
                if kw in str(c.get("case_no", "")).casefold()
                or kw in str(c.get("source_no", "")).casefold()
                or kw in str((c.get("target") or {}).get("no", "")).casefold()
                or kw in str(c.get("bridge", "")).casefold()
            ]
        cases.sort(key=lambda c: int(c["id"]))
        total = len(cases)
        start = (page - 1) * size
        page_items = cases[start:start + size]
        items = [self._list_item(c) for c in page_items]
        return {"items": items, "total": total, "page": page, "size": size}

    @staticmethod
    def _list_item(case: dict[str, Any]) -> dict[str, Any]:
        target = case.get("target")
        return {
            "id": case["id"],
            "case_no": case["case_no"],
            "credential": case["credential"],
            "source_module": case["source_module"],
            "source_id": case["source_id"],
            "source_no": case["source_no"],
            "bridge": case["bridge"],
            "tester": case.get("tester", ""),
            "status": case["status"],
            "handler": case.get("handler"),
            "target_kind": (target or {}).get("module"),
            # 审批人按“现有格式”拿到已建立的具体关系
            "relationship": {
                "module": (target or {}).get("module"),
                "id": (target or {}).get("id"),
                "ref_type": case["selection"].get("edge_type"),
                "summary": (target or {}).get("summary"),
                "no": (target or {}).get("no"),
            },
            "selection_rule": case["selection"].get("rule"),
            "accepted_at": case.get("created_at"),
            "resubmit_count": case.get("resubmit_count", 0),
        }

    def get_case_ref(self, ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or str(ref).isdigit():
            doc = store.wf_get(CASE_KIND, int(ref))
            if doc:
                return doc
        return store.wf_get_no(CASE_KIND, str(ref))

    def case_detail(self, ref: str | int) -> dict[str, Any] | None:
        case = self.get_case_ref(ref)
        if case is None:
            return None
        target = case.get("target") or {}
        source_entry = store.find("load_test", int(case["source_id"]))
        target_live = store.resolve_ref(target["module"], int(target["id"])) if target else None

        # 同桥全部维修方案及其绑定情况：新登记但未绑定本单的方案在这里可见，
        # 但明确标注 is_case_target=False，绝不改写本单的实际办理对象。
        same_bridge_plans: list[dict[str, Any]] = []
        for rp in store.rows("repair_plan"):
            defect = store.find_by_field("defect_record", "病害编号", rp.get("对应病害", ""))
            if not defect or defect.get("对应桥梁") != case.get("bridge"):
                continue
            bound_cases = [
                c["case_no"] for c in store.wf_list(CASE_KIND)
                if (c.get("target") or {}).get("module") == "repair_plan"
                and int((c.get("target") or {}).get("id") or 0) == int(rp["id"])
            ]
            same_bridge_plans.append({
                **summarize_row("repair_plan", rp),
                "bound_case_nos": bound_cases,
                "is_case_target": bool(
                    target.get("module") == "repair_plan" and int(target.get("id") or 0) == int(rp["id"])
                ),
                "bound_to_this_case": bool(
                    target.get("module") == "repair_plan" and int(target.get("id") or 0) == int(rp["id"])
                ),
            })

        related_orders = [
            o for o in store.wf_list(ORDER_KIND)
            if o.get("case_no") == case["case_no"]
            or (target.get("module") == "defect_record"
                and int(o.get("defect_id") or 0) == int(target.get("id") or 0))
        ]

        return {
            "ok": True,
            "case": case,
            "credential": case["credential"],
            "status": case["status"],
            # 当时冻结的处置依据（试验结果快照）+ 现网试验记录，供试验员/承办人追查
            "basis": {
                "frozen_result": case.get("result_basis"),
                "source_entry": summarize_row("load_test", source_entry),
                "trace_refs_endpoint": f"/api/cross/refs/load_test/{case['source_id']}",
                "chain_endpoint": f"/api/cross/load-test/{case['source_id']}/repair-plan",
            },
            "relationship": {
                "module": target.get("module"),
                "id": target.get("id"),
                "no": target.get("no"),
                "ref_type": case["selection"].get("edge_type"),
                "summary": target.get("summary"),
                "frozen_snapshot": target.get("snapshot"),
                "live_target": summarize_row(target["module"], target_live) if target else None,
            },
            "same_bridge_repair_plans": same_bridge_plans,
            "survey_orders": [self._order_item(o) for o in related_orders],
            "events": case.get("events", []),
        }

    def claim_case(self, credential: str, handler: str) -> dict[str, Any]:
        """维修承办人凭原处置凭据取件（幂等；已被他人取件时不允许抢占）。"""
        handler = (handler or "").strip()
        if not handler:
            return {"ok": False, "message": "取件必须提供承办人姓名"}
        case = self.get_case_ref(credential)
        if case is None:
            return {"ok": False, "message": f"处置凭据 {credential} 不存在，无法取件"}
        if case["status"] in (CASE_STATUS_CLAIMED, CASE_STATUS_APPROVED, CASE_STATUS_CLOSED):
            if case.get("handler") == handler:
                return {
                    "ok": True, "duplicate": True,
                    "message": f"承办人 {handler} 已凭凭据 {case['credential']} 取件，沿用原处置关系",
                    "case": self._list_item(case),
                    "detail": self.case_detail(case["case_no"]),
                }
            return {
                "ok": False,
                "message": f"凭据 {case['credential']} 已由 {case.get('handler')} 取件，不能重复取件",
                "case_no": case["case_no"], "handler": case.get("handler"),
            }
        with store.wf_transaction() as tx:
            fresh = tx.get(CASE_KIND, int(case["id"])) or case
            fresh["status"] = CASE_STATUS_CLAIMED
            fresh["handler"] = handler
            fresh["handler_claimed_at"] = now_text()
            fresh["updated_at"] = now_text()
            fresh.setdefault("events", []).append(
                _event("claim", handler, f"维修承办人凭原处置凭据 {fresh['credential']} 取件")
            )
            tx.update(fresh)
        return {
            "ok": True,
            "message": f"取件成功：{handler} 已领取处置单 {case['case_no']}，实际办理对象为 "
                       f"{(case.get('target') or {}).get('summary') or '无'}（受理时已冻结）",
            "case": self._list_item(fresh),
            "detail": self.case_detail(case["case_no"]),
        }

    def approve_case(self, ref: str | int, approver: str, decision: str = "通过") -> dict[str, Any]:
        approver = (approver or "").strip()
        if not approver:
            return {"ok": False, "message": "审批必须提供审批人"}
        case = self.get_case_ref(ref)
        if case is None:
            return {"ok": False, "message": f"处置单 {ref} 不存在"}
        if case["status"] == CASE_STATUS_APPROVED:
            return {"ok": True, "duplicate": True,
                    "message": f"处置单 {case['case_no']} 已由 {case.get('approver')} 审批",
                    "case": self._list_item(case)}
        with store.wf_transaction() as tx:
            fresh = tx.get(CASE_KIND, int(case["id"])) or case
            if decision in ("驳回", "不通过"):
                fresh["status"] = "审批驳回"
            else:
                fresh["status"] = CASE_STATUS_APPROVED
            fresh["approver"] = approver
            fresh["approved_at"] = now_text()
            fresh["approval_decision"] = decision
            fresh["updated_at"] = now_text()
            fresh.setdefault("events", []).append(
                _event("approve", approver, f"审批人按已建立关系审批：{decision}")
            )
            tx.update(fresh)
        return {"ok": True,
                "message": f"审批完成：处置单 {case['case_no']} 关系为 "
                           f"{(case.get('target') or {}).get('summary') or '无'}，结论「{decision}」",
                "case": self._list_item(fresh)}

    # ------------------------------------------------------------------
    # 病害位置更正
    # ------------------------------------------------------------------

    def correct_defect_location(
        self, defect_ref: str | int, *, to_location: str,
        from_location: str | None = None, support_no: str | None = None,
        actor: str = "主管", reason: str | None = None,
    ) -> dict[str, Any]:
        to_location = (to_location or "").strip()
        if not to_location:
            return {"ok": False, "message": "必须提供更正后的位置"}
        defect = None
        if isinstance(defect_ref, int) or str(defect_ref).isdigit():
            defect = store.find("defect_record", int(defect_ref))
        if defect is None:
            defect = store.find_by_field("defect_record", "病害编号", str(defect_ref))
        if defect is None:
            return {"ok": False, "message": f"病害 {defect_ref} 不存在"}

        old_location = defect.get("发现位置", "")
        if from_location and str(from_location) != str(old_location):
            return {"ok": False,
                    "message": f"更正前位置与当前记录不一致：当前为「{old_location}」，请求为「{from_location}」"}
        existing_support = defect.get("支座编号")
        if support_no and existing_support and str(existing_support) != str(support_no):
            return {"ok": False,
                    "message": f"位置更正必须在同一支座内：原支座 {existing_support}，请求支座 {support_no}"}

        with store.wf_transaction() as tx:
            correction_id = tx.next_global_id()
            correction_no = f"LOC-{correction_id:04d}"

            def mutate(row: dict[str, Any]) -> None:
                if support_no:
                    row["支座编号"] = support_no
                record = {
                    "correction_no": correction_no,
                    "from_location": old_location,
                    "to_location": to_location,
                    "support_no": support_no or row.get("支座编号", ""),
                    "actor": actor,
                    "reason": reason or "现场复核后更正到同一支座相邻测点",
                    "at": now_text(),
                }
                row.setdefault("位置更正记录", []).append(record)
                row["发现位置"] = to_location

            updated = tx.patch_module_row("defect_record", int(defect["id"]), mutate)
            correction = {
                "id": correction_id,
                "kind": CORRECTION_KIND,
                "no": correction_no,
                "correction_no": correction_no,
                "defect_id": int(defect["id"]),
                "defect_no": defect.get("病害编号"),
                "bridge": defect.get("对应桥梁"),
                "support_no": support_no or (updated or {}).get("支座编号", ""),
                "from_location": old_location,
                "to_location": to_location,
                "actor": actor,
                "reason": reason,
                "status": "已更正",
                "at": now_text(),
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(correction)
        return {
            "ok": True,
            "message": f"病害 {defect.get('病害编号')} 位置已由「{old_location}」更正为「{to_location}」（同一支座）",
            "correction": correction,
            "defect": summarize_row("defect_record", store.find("defect_record", int(defect["id"]))),
        }

    def list_corrections(self, defect_no: str | None = None) -> list[dict[str, Any]]:
        rows = store.wf_list(CORRECTION_KIND)
        if defect_no:
            rows = [r for r in rows if r.get("defect_no") == defect_no]
        return rows

    # ------------------------------------------------------------------
    # 现场勘察单：预约、到场、补勘授权、资格授予
    # ------------------------------------------------------------------

    def _resolve_defect(self, *, defect_ref: str | int | None = None,
                        case_ref: str | int | None = None,
                        plan_ref: str | int | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        """返回 ``(defect, case, plan)``，按凭据/病害/方案任意入口解析原病害。"""
        case = self.get_case_ref(case_ref) if case_ref is not None else None
        plan = None
        defect = None
        if case is not None:
            target = case.get("target") or {}
            if target.get("module") == "defect_record":
                defect = store.find("defect_record", int(target["id"]))
            elif target.get("module") == "repair_plan":
                plan = store.find("repair_plan", int(target["id"]))
                if plan:
                    defect = store.find_by_field("defect_record", "病害编号", plan.get("对应病害", ""))
        if plan is None and plan_ref is not None:
            if isinstance(plan_ref, int) or str(plan_ref).isdigit():
                plan = store.find("repair_plan", int(plan_ref))
            else:
                plan = store.find_by_field("repair_plan", "方案编号", str(plan_ref))
            if plan:
                defect = store.find_by_field("defect_record", "病害编号", plan.get("对应病害", ""))
        if defect is None and defect_ref is not None:
            if isinstance(defect_ref, int) or str(defect_ref).isdigit():
                defect = store.find("defect_record", int(defect_ref))
            else:
                defect = store.find_by_field("defect_record", "病害编号", str(defect_ref))
        return defect, case, plan

    def book_survey(
        self, *, person: str, location: str,
        credential: str | None = None, case_no: str | None = None,
        defect_no: str | None = None, defect_id: int | None = None,
        support_no: str | None = None, note: str | None = None,
    ) -> dict[str, Any]:
        person = (person or "").strip()
        location = (location or "").strip()
        if not person:
            return {"ok": False, "message": "预约勘察必须提供承办人"}
        if not location:
            return {"ok": False, "message": "预约勘察必须提供勘察点位"}
        ref = credential or case_no
        defect, case, _plan = self._resolve_defect(
            case_ref=ref,
            defect_ref=defect_id if defect_id is not None else defect_no,
        )
        if defect is None:
            return {"ok": False, "message": "无法从处置凭据或病害编号解析到原病害，不能预约勘察"}

        # 同一承办人对同一病害同一点位的未结勘察单视为重复预约，幂等返回。
        for order in store.wf_list(ORDER_KIND):
            if (int(order.get("defect_id") or 0) == int(defect["id"])
                    and order.get("booked_by") == person
                    and order.get("location") == location
                    and order.get("status") not in (ORDER_SUBMITTED, "已取消")):
                return {"ok": True, "duplicate": True,
                        "message": f"{person} 已预约 {location} 的勘察单 {order['order_no']}，无需重复预约",
                        "order": self._order_detail(order)}

        with store.wf_transaction() as tx:
            order_id = tx.next_global_id()
            order_no = f"SURV-{order_id:04d}"
            order = {
                "id": order_id,
                "kind": ORDER_KIND,
                "no": order_no,
                "order_no": order_no,
                "case_no": case["case_no"] if case else None,
                "credential": case["credential"] if case else credential,
                "channel": "defect_credential" if case and (case.get("target") or {}).get("module") == "defect_record"
                else ("case_credential" if case else "defect_direct"),
                "bridge": defect.get("对应桥梁", ""),
                "support_no": support_no or defect.get("支座编号", ""),
                "defect_id": int(defect["id"]),
                "defect_no": defect.get("病害编号"),
                "defect_location_at_booking": defect.get("发现位置", ""),
                "repair_plan": None,
                "location": location,
                "corrected_location": None,
                "location_correction_no": None,
                "note": note,
                "booked_by": person,
                "booked_at": now_text(),
                "arrival_confirmed": False,
                "arrived_at": None,
                "status": ORDER_BOOKED,
                "assignee": None,
                "supplement": None,
                "qualification_nos": [],
                "claim_events": [_event("book", person, f"凭原病害凭据预约现场勘察：{location}")],
                "conflict_no": None,
                "forward_to": None,
                "survey_report_no": None,
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(order)
        return {"ok": True,
                "message": f"勘察单 {order_no} 已预约（{defect.get('病害编号')} / {location}），待到场确认",
                "order": self._order_detail(order)}

    def confirm_arrival(self, order_ref: str | int, person: str) -> dict[str, Any]:
        order = self.get_order_ref(order_ref)
        if order is None:
            return {"ok": False, "message": f"勘察单 {order_ref} 不存在"}
        with store.wf_transaction() as tx:
            fresh = tx.get(ORDER_KIND, int(order["id"])) or order
            if not fresh.get("arrival_confirmed"):
                fresh["arrival_confirmed"] = True
                fresh["arrived_at"] = now_text()
                fresh.setdefault("claim_events", []).append(
                    _event("arrive", person or fresh.get("booked_by"), "提交到场确认"))
                fresh["updated_at"] = now_text()
                tx.update(fresh)
        return {"ok": True, "message": f"勘察单 {fresh['order_no']} 已确认到场", "order": self._order_detail(fresh)}

    def authorize_supplement(self, order_ref: str | int, *, approver: str,
                             person: str | None = None, location: str | None = None,
                             note: str | None = None) -> dict[str, Any]:
        """主管确认：原勘察单可补勘更正后的点位（默认取该病害最近一次位置更正）。"""
        approver = (approver or "").strip()
        if not approver:
            return {"ok": False, "message": "补勘授权必须提供主管"}
        order = self.get_order_ref(order_ref)
        if order is None:
            return {"ok": False, "message": f"勘察单 {order_ref} 不存在"}
        target_location = location
        correction = None
        if not target_location:
            corrections = [
                c for c in store.wf_list(CORRECTION_KIND)
                if int(c.get("defect_id") or 0) == int(order.get("defect_id") or 0)
            ]
            if corrections:
                correction = sorted(corrections, key=lambda c: c["id"])[-1]
                target_location = correction.get("to_location")
        if not target_location:
            return {"ok": False, "message": "未提供补勘点位，且该病害暂无位置更正记录"}
        who = (person or order.get("booked_by") or "").strip()
        with store.wf_transaction() as tx:
            fresh = tx.get(ORDER_KIND, int(order["id"])) or order
            fresh["corrected_location"] = target_location
            if correction is not None:
                fresh["location_correction_no"] = correction.get("correction_no")
            fresh["supplement"] = {
                "approved_by": approver,
                "person": who,
                "location": target_location,
                "note": note or "主管确认可在原勘察单补勘更正点位",
                "at": now_text(),
            }
            if fresh["status"] == ORDER_BOOKED:
                fresh["status"] = ORDER_SUPPLEMENT_APPROVED
            fresh.setdefault("claim_events", []).append(
                _event("authorize_supplement", approver,
                       f"主管批准 {who} 在原单 {fresh['order_no']} 补勘 {target_location}")
            )
            fresh["updated_at"] = now_text()
            tx.update(fresh)
        return {"ok": True,
                "message": f"主管 {approver} 已确认 {who} 在原勘察单 {fresh['order_no']} 补勘 {target_location}",
                "order": self._order_detail(fresh)}

    def grant_qualification(self, *, person: str, location: str,
                            bridge: str | None = None, support_no: str | None = None,
                            repair_plan_ref: str | int | None = None,
                            defect_ref: str | int | None = None,
                            granted_by: str = "主管", scope_note: str | None = None) -> dict[str, Any]:
        """主管给导入新方案的承办人授予同一点位的同等勘察资格。"""
        person = (person or "").strip()
        location = (location or "").strip()
        if not person or not location:
            return {"ok": False, "message": "授予勘察资格必须提供人员与点位"}
        plan = None
        defect = None
        if repair_plan_ref is not None:
            _d, _c, plan = self._resolve_defect(plan_ref=repair_plan_ref)
            defect = _d
        if defect is None and defect_ref is not None:
            defect, _c, _p = self._resolve_defect(defect_ref=defect_ref)
        if bridge is None and defect is not None:
            bridge = defect.get("对应桥梁")
        if support_no is None and defect is not None:
            support_no = defect.get("支座编号", "")
        with store.wf_transaction() as tx:
            qual_id = tx.next_global_id()
            qual_no = f"QUAL-{qual_id:04d}"
            qual = {
                "id": qual_id,
                "kind": QUAL_KIND,
                "no": qual_no,
                "qual_no": qual_no,
                "person": person,
                "bridge": bridge or "",
                "support_no": support_no or "",
                "location": location,
                "defect_no": defect.get("病害编号") if defect else None,
                "repair_plan_id": int(plan["id"]) if plan else None,
                "repair_plan_no": plan.get("方案编号") if plan else None,
                "granted_by": granted_by,
                "scope_note": scope_note or f"授予 {person} 对 {location} 的同等现场勘察资格",
                "status": "有效",
                "granted_at": now_text(),
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(qual)
        return {"ok": True,
                "message": f"主管 {granted_by} 已授予 {person} 对 {bridge or ''} {location} 的同等勘察资格（{qual_no}）",
                "qualification": qual}

    # ------------------------------------------------------------------
    # 开勘抢占与冲突
    # ------------------------------------------------------------------

    def get_order_ref(self, ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or str(ref).isdigit():
            doc = store.wf_get(ORDER_KIND, int(ref))
            if doc:
                return doc
        return store.wf_get_no(ORDER_KIND, str(ref))

    def list_orders(self, *, person: str | None = None, status: str | None = None,
                    defect_no: str | None = None, plan_no: str | None = None,
                    bridge: str | None = None) -> list[dict[str, Any]]:
        orders = store.wf_list(ORDER_KIND)
        if person:
            orders = [o for o in orders if o.get("booked_by") == person or o.get("assignee") == person]
        if status:
            orders = [o for o in orders if o.get("status") == status]
        if defect_no:
            orders = [o for o in orders if o.get("defect_no") == defect_no]
        if plan_no:
            orders = [o for o in orders if (o.get("repair_plan") or {}).get("no") == plan_no]
        if bridge:
            orders = [o for o in orders if o.get("bridge") == bridge]
        orders.sort(key=lambda o: int(o["id"]))
        return [self._order_item(o) for o in orders]

    @staticmethod
    def _order_item(order: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": order["id"],
            "order_no": order["order_no"],
            "case_no": order.get("case_no"),
            "channel": order.get("channel"),
            "bridge": order.get("bridge"),
            "support_no": order.get("support_no"),
            "defect_no": order.get("defect_no"),
            "repair_plan_no": (order.get("repair_plan") or {}).get("no"),
            "location": order.get("location"),
            "corrected_location": order.get("corrected_location"),
            "booked_by": order.get("booked_by"),
            "assignee": order.get("assignee"),
            "status": order.get("status"),
            "arrival_confirmed": order.get("arrival_confirmed"),
            "conflict_no": order.get("conflict_no"),
            "forward_to": order.get("forward_to"),
            "survey_report_no": order.get("survey_report_no"),
        }

    def _order_detail(self, order: dict[str, Any]) -> dict[str, Any]:
        detail = dict(order)
        if order.get("conflict_no"):
            detail["conflict"] = store.wf_get_no(CONFLICT_KIND, order["conflict_no"])
        if order.get("survey_report_no"):
            detail["survey_report"] = store.wf_get_no(REPORT_KIND, order["survey_report_no"])
        detail["trace_endpoint"] = f"/api/survey-orders/{order['order_no']}"
        return detail

    @staticmethod
    def _point_of(order: dict[str, Any]) -> str:
        return (
            order.get("corrected_location")
            or (order.get("supplement") or {}).get("location")
            or order.get("location")
            or ""
        )

    @staticmethod
    def _same_point(a: str, b: str) -> bool:
        """同一勘察点位判定：允许完整位置描述与点位短语（如「东侧四号点」）互相包含。"""
        if not a or not b:
            return False
        if a == b:
            return True
        return a in b or b in a

    @staticmethod
    def _scope_key(order: dict[str, Any], point: str) -> str:
        support = order.get("support_no") or f"defect:{order.get('defect_id')}"
        return f"{order.get('bridge', '')}|{support}|{point}"

    def _same_slot(self, slot: dict[str, Any], order: dict[str, Any], point: str) -> bool:
        if slot.get("bridge") != order.get("bridge"):
            return False
        if not self._same_point(str(slot.get("location", "")), str(point)):
            return False
        slot_scope = slot.get("support_no") or f"defect:{slot.get('defect_id')}"
        order_scope = order.get("support_no") or f"defect:{order.get('defect_id')}"
        if slot_scope == order_scope:
            return True
        return bool(slot.get("defect_id") and order.get("defect_id")
                    and int(slot["defect_id"]) == int(order["defect_id"]))

    def claim_order(self, order_ref: str | int, person: str) -> dict[str, Any]:
        """甲在原单补勘 / 乙从新方案开勘时的统一抢占入口。

        同一勘察点位的槽位只允许一个获准人持有；先原子抢占成功者可填写勘察，
        后来者收到冲突与 ``forward_to``（承接去向）。重复抢占同一单幂等。
        """
        person = (person or "").strip()
        if not person:
            return {"ok": False, "message": "开勘必须提供勘察人"}
        order = self.get_order_ref(order_ref)
        if order is None:
            return {"ok": False, "message": f"勘察单 {order_ref} 不存在"}

        with store.wf_transaction() as tx:
            fresh = tx.get(ORDER_KIND, int(order["id"])) or order
            point = self._point_of(fresh)
            if not point:
                return {"ok": False, "message": "勘察单缺少点位，无法开勘"}
            slot = self._find_slot_tx(tx, fresh, point)

            # 幂等：本单已持有槽位（同一人或本单已是 owner）
            if slot is not None and slot.get("owner_order_no") == fresh["order_no"]:
                if fresh.get("assignee") and fresh["assignee"] != person:
                    return {"ok": False,
                            "message": f"勘察单 {fresh['order_no']} 已由 {fresh['assignee']} 获准办理",
                            "forward_to": self._forward(slot)}
                fresh["status"] = ORDER_SURVEYING if fresh["status"] != ORDER_SUBMITTED else fresh["status"]
                fresh["assignee"] = person
                tx.update(fresh)
                return {"ok": True, "duplicate": True,
                        "message": f"{person} 已持有勘察单 {fresh['order_no']} 的勘察槽位，可填写实地勘察",
                        "order": self._order_detail(fresh), "slot": slot}

            if slot is None:
                slot = self._create_slot_tx(tx, fresh, point, person)
                fresh["status"] = ORDER_SURVEYING
                fresh["assignee"] = person
                fresh["conflict_no"] = None
                fresh["forward_to"] = None
                fresh.setdefault("claim_events", []).append(
                    _event("claim_won", person, f"抢占勘察槽位成功：{point}，获准填写实地勘察")
                )
                fresh["updated_at"] = now_text()
                tx.update(fresh)
                return {"ok": True,
                        "message": f"{person} 获准在勘察单 {fresh['order_no']} 对「{point}」开展实地勘察",
                        "order": self._order_detail(fresh), "slot": slot, "claim_result": "won"}

            # 槽位已被另一张单持有 → 冲突，记录双方并给出承接去向
            conflict = self._register_conflict_tx(tx, slot, fresh, person)
            fresh["status"] = ORDER_CONFLICT
            fresh["conflict_no"] = conflict["no"]
            fresh["forward_to"] = self._forward(slot)
            fresh.setdefault("claim_events", []).append(
                _event("claim_conflict", person,
                       f"开勘冲突：槽位已由 {slot['owner_person']} 的 {slot['owner_order_no']} 持有，"
                       f"承接去向 {slot['owner_order_no']}"))
            fresh["updated_at"] = now_text()
            tx.update(fresh)
            return {
                "ok": False,
                "message": f"开勘冲突：「{point}」已获准由 {slot['owner_person']} 办理（勘察单 {slot['owner_order_no']}）；"
                           f"可凭冲突号 {conflict['conflict_no']} 查询承接去向",
                "claim_result": "conflict",
                "conflict": conflict,
                "forward_to": fresh["forward_to"],
                "order": self._order_detail(fresh),
            }

    def request_open_survey(
        self, *, person: str, repair_plan_ref: str | int,
        location: str | None = None, support_no: str | None = None,
        qualification_ref: str | int | None = None, note: str | None = None,
    ) -> dict[str, Any]:
        """乙从导入的新维修方案请求开勘：建单（关联新方案）并立即参与槽位抢占。"""
        person = (person or "").strip()
        if not person:
            return {"ok": False, "message": "请求开勘必须提供勘察人"}
        _defect, case, plan = self._resolve_defect(plan_ref=repair_plan_ref)
        if plan is None:
            return {"ok": False, "message": f"新维修方案 {repair_plan_ref} 不存在"}
        defect = _defect
        if defect is None:
            return {"ok": False, "message": f"方案 {plan.get('方案编号')} 未关联有效病害，无法开勘"}

        point = location or ""
        correction = None
        if not point:
            corrections = [
                c for c in store.wf_list(CORRECTION_KIND)
                if int(c.get("defect_id") or 0) == int(defect["id"])
            ]
            if corrections:
                correction = sorted(corrections, key=lambda c: c["id"])[-1]
                point = correction.get("to_location") or ""
        if not point:
            return {"ok": False, "message": "未能确定勘察点位（缺少位置更正记录或显式 location）"}

        qual_no = None
        if qualification_ref is not None:
            qual = self.get_qualification_ref(qualification_ref)
            if qual is None:
                return {"ok": False, "message": f"勘察资格 {qualification_ref} 不存在"}
            qual_no = qual["no"]
        else:
            for qual in store.wf_list(QUAL_KIND):
                if (qual.get("person") == person and qual.get("location") == point
                        and qual.get("repair_plan_no") == plan.get("方案编号")
                        and qual.get("status") == "有效"):
                    qual_no = qual["no"]
                    break

        # 新方案对应的新异常受理单（若已发起新异常），用于两个入口互核
        linked_case = None
        for c in store.wf_list(CASE_KIND):
            t = c.get("target") or {}
            if t.get("module") == "repair_plan" and int(t.get("id") or 0) == int(plan["id"]):
                linked_case = c
                break

        with store.wf_transaction() as tx:
            order_id = tx.next_global_id()
            order_no = f"SURV-{order_id:04d}"
            order = {
                "id": order_id,
                "kind": ORDER_KIND,
                "no": order_no,
                "order_no": order_no,
                "case_no": linked_case["case_no"] if linked_case else None,
                "credential": linked_case["credential"] if linked_case else None,
                "channel": "new_plan",
                "bridge": defect.get("对应桥梁", ""),
                "support_no": support_no or defect.get("支座编号", "")
                or (correction or {}).get("support_no", ""),
                "defect_id": int(defect["id"]),
                "defect_no": defect.get("病害编号"),
                "defect_location_at_booking": defect.get("发现位置", ""),
                "repair_plan": {
                    "id": int(plan["id"]), "no": plan.get("方案编号"),
                    "summary": relation_summary("repair_plan", plan),
                    "snapshot": dict(plan),
                },
                "location": point,
                "corrected_location": point if correction else None,
                "location_correction_no": correction.get("correction_no") if correction else None,
                "qualification_nos": [qual_no] if qual_no else [],
                "note": note or f"从新登记方案 {plan.get('方案编号')} 请求开勘",
                "booked_by": person,
                "booked_at": now_text(),
                "arrival_confirmed": False,
                "arrived_at": None,
                "status": ORDER_BOOKED,
                "assignee": None,
                "supplement": None,
                "claim_events": [_event("book_from_plan", person,
                                        f"从新方案 {plan.get('方案编号')} 请求对「{point}」开勘"
                                        + (f"，资格 {qual_no}" if qual_no else ""))],
                "conflict_no": None,
                "forward_to": None,
                "survey_report_no": None,
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(order)

        claim = self.claim_order(order_no, person)
        claim["order_requested"] = self._order_item(self.get_order_ref(order_no))
        return claim

    def get_qualification_ref(self, ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or str(ref).isdigit():
            return store.wf_get(QUAL_KIND, int(ref))
        return store.wf_get_no(QUAL_KIND, str(ref))

    def _find_slot_tx(self, tx, order: dict[str, Any], point: str) -> dict[str, Any] | None:
        for slot in tx.rows(SLOT_KIND):
            if self._same_slot(slot, order, point):
                return slot
        return None

    def _create_slot_tx(self, tx, order: dict[str, Any], point: str, person: str) -> dict[str, Any]:
        slot_id = tx.next_global_id()
        slot_no = self._scope_key(order, point)
        slot = {
            "id": slot_id,
            "kind": SLOT_KIND,
            "no": slot_no,
            "slot_key": slot_no,
            "bridge": order.get("bridge", ""),
            "support_no": order.get("support_no", ""),
            "defect_id": order.get("defect_id"),
            "location": point,
            "owner_order_no": order["order_no"],
            "owner_person": person,
            "status": "勘察中",
            "history": [{
                "at": now_text(), "order_no": order["order_no"], "person": person,
                "action": "claim_won",
            }],
            "created_at": now_text(),
            "updated_at": now_text(),
        }
        tx.insert(slot)
        return slot

    @staticmethod
    def _forward(slot: dict[str, Any]) -> dict[str, Any]:
        return {
            "order_no": slot.get("owner_order_no"),
            "person": slot.get("owner_person"),
            "status": slot.get("status"),
            "slot_key": slot.get("slot_key"),
            "trace_endpoint": f"/api/survey-orders/{slot.get('owner_order_no')}",
            "conflicts_endpoint": "/api/survey-conflicts",
        }

    def _register_conflict_tx(self, tx, slot: dict[str, Any], challenger: dict[str, Any],
                              person: str) -> dict[str, Any]:
        conflict = tx.find(CONFLICT_KIND, slot_key=slot["slot_key"], status=CONFLICT_OPEN)
        winner_attempt = {
            "order_no": slot["owner_order_no"], "person": slot["owner_person"],
            "channel": self._channel_of(tx, slot["owner_order_no"]),
            "at": slot.get("updated_at") or now_text(), "result": "won",
        }
        loser_attempt = {
            "order_no": challenger["order_no"], "person": person,
            "channel": challenger.get("channel"), "at": now_text(), "result": "lost",
        }
        if conflict is None:
            cid = tx.next_global_id()
            cno = f"CONF-{cid:04d}"
            conflict = {
                "id": cid, "kind": CONFLICT_KIND, "no": cno, "conflict_no": cno,
                "slot_key": slot["slot_key"],
                "bridge": slot.get("bridge"), "support_no": slot.get("support_no"),
                "defect_id": slot.get("defect_id"), "location": slot.get("location"),
                "attempts": [winner_attempt, loser_attempt],
                "winner_order_no": slot["owner_order_no"],
                "winner_person": slot["owner_person"],
                "status": CONFLICT_OPEN,
                "resolution": None,
                "created_at": now_text(), "updated_at": now_text(),
            }
            tx.insert(conflict)
        else:
            conflict.setdefault("attempts", [])
            if not any(a.get("order_no") == challenger["order_no"] for a in conflict["attempts"]):
                conflict["attempts"].append(loser_attempt)
            conflict["updated_at"] = now_text()
            tx.update(conflict)
        slot.setdefault("history", []).append({
            "at": now_text(), "order_no": challenger["order_no"], "person": person,
            "action": "claim_conflict", "conflict_no": conflict["no"],
        })
        slot["updated_at"] = now_text()
        tx.update(slot)
        return conflict

    @staticmethod
    def _channel_of(tx, order_no: str) -> str:
        order = tx.get_no(ORDER_KIND, order_no)
        return (order or {}).get("channel", "")

    def list_conflicts(self, *, person: str | None = None, slot_key: str | None = None) -> list[dict[str, Any]]:
        conflicts = store.wf_list(CONFLICT_KIND)
        if slot_key:
            conflicts = [c for c in conflicts if c.get("slot_key") == slot_key]
        if person:
            conflicts = [
                c for c in conflicts
                if c.get("winner_person") == person
                or any(a.get("person") == person for a in c.get("attempts", []))
            ]
        conflicts.sort(key=lambda c: int(c["id"]))
        return conflicts

    def resolve_conflict(self, conflict_ref: str | int, *, winner_order_no: str,
                         decided_by: str = "主管", note: str | None = None) -> dict[str, Any]:
        """主管裁决冲突：指定承接勘察的唯一有效单，并把另一方标记为已转交。"""
        conflict = None
        if isinstance(conflict_ref, int) or str(conflict_ref).isdigit():
            conflict = store.wf_get(CONFLICT_KIND, int(conflict_ref))
        if conflict is None:
            conflict = store.wf_get_no(CONFLICT_KIND, str(conflict_ref))
        if conflict is None:
            return {"ok": False, "message": f"冲突 {conflict_ref} 不存在"}
        winner_order = self.get_order_ref(winner_order_no)
        if winner_order is None:
            return {"ok": False, "message": f"指定的胜出勘察单 {winner_order_no} 不存在"}
        with store.wf_transaction() as tx:
            fresh_c = tx.get(CONFLICT_KIND, int(conflict["id"])) or conflict
            slot = tx.get_no(SLOT_KIND, fresh_c["slot_key"])
            old_owner_no = slot.get("owner_order_no") if slot else fresh_c.get("winner_order_no")
            if slot is not None:
                slot["owner_order_no"] = winner_order["order_no"]
                slot["owner_person"] = winner_order.get("assignee") or winner_order.get("booked_by")
                slot["status"] = "勘察中"
                slot.setdefault("history", []).append({
                    "at": now_text(), "action": "adjudicate",
                    "decided_by": decided_by, "from": old_owner_no,
                    "to": winner_order["order_no"], "note": note,
                })
                slot["updated_at"] = now_text()
                tx.update(slot)
            winner_doc = tx.get(ORDER_KIND, int(winner_order["id"])) or winner_order
            winner_doc["status"] = ORDER_SURVEYING
            winner_doc["assignee"] = winner_doc.get("booked_by")
            winner_doc["conflict_no"] = fresh_c["no"]
            winner_doc["forward_to"] = None
            winner_doc.setdefault("claim_events", []).append(
                _event("adjudicate_won", decided_by,
                       f"主管裁决由 {winner_doc['order_no']} 承接勘察：{note or ''}")
            )
            winner_doc["updated_at"] = now_text()
            tx.update(winner_doc)
            # 原持有方（若与胜出单不同）改为已转交，可查承接去向
            if old_owner_no and old_owner_no != winner_order["order_no"]:
                old = tx.get_no(ORDER_KIND, old_owner_no)
                if old is not None:
                    old["status"] = ORDER_TRANSFERRED
                    old["forward_to"] = self._forward(slot) if slot else {
                        "order_no": winner_order["order_no"],
                        "person": winner_doc.get("assignee"),
                        "trace_endpoint": f"/api/survey-orders/{winner_order['order_no']}",
                    }
                    old.setdefault("claim_events", []).append(
                        _event("transferred", decided_by,
                               f"主管裁决勘察承接去向为 {winner_order['order_no']}")
                    )
                    old["updated_at"] = now_text()
                    tx.update(old)
            fresh_c["status"] = CONFLICT_RESOLVED
            fresh_c["winner_order_no"] = winner_order["order_no"]
            fresh_c["winner_person"] = winner_doc.get("assignee") or winner_doc.get("booked_by")
            fresh_c["resolution"] = {"decided_by": decided_by, "at": now_text(), "note": note}
            fresh_c["updated_at"] = now_text()
            tx.update(fresh_c)
        return {"ok": True,
                "message": f"冲突 {fresh_c['conflict_no']} 已裁决：{winner_order['order_no']}（{fresh_c['winner_person']}）承接勘察",
                "conflict": fresh_c}

    def slot_view(self, *, bridge: str, location: str,
                  support_no: str | None = None, defect_id: int | None = None) -> dict[str, Any]:
        """按点位查当前勘察槽位持有方与历史（另一方查清承接去向）。"""
        for slot in store.wf_list(SLOT_KIND):
            if slot.get("bridge") != bridge:
                continue
            if not self._same_point(str(slot.get("location", "")), location):
                continue
            if support_no and slot.get("support_no") and slot.get("support_no") != support_no:
                continue
            if defect_id and slot.get("defect_id") and int(slot["defect_id"]) != int(defect_id):
                continue
            owner = self.get_order_ref(slot["owner_order_no"])
            return {"slot": slot, "owner_order": self._order_detail(owner) if owner else None}
        return {"slot": None, "owner_order": None,
                "message": f"{bridge} {location} 暂无勘察槽位占用"}

    # ------------------------------------------------------------------
    # 实地勘察提交（唯一有效勘察 + 回交修正位置 + 幂等）
    # ------------------------------------------------------------------

    def submit_survey(self, order_ref: str | int, person: str, *,
                      content: str, measured: Any | None = None,
                      corrected_location: str | None = None) -> dict[str, Any]:
        person = (person or "").strip()
        if not person:
            return {"ok": False, "message": "提交勘察必须提供勘察人"}
        if not str(content or "").strip():
            return {"ok": False, "message": "必须填写实地勘察记录"}
        order = self.get_order_ref(order_ref)
        if order is None:
            return {"ok": False, "message": f"勘察单 {order_ref} 不存在"}

        # 重复提交：只回同一份有效勘察
        if order.get("survey_report_no") or order.get("status") == ORDER_SUBMITTED:
            report = store.wf_get_no(REPORT_KIND, order["survey_report_no"]) if order.get("survey_report_no") else None
            return {
                "ok": True, "duplicate": True,
                "message": f"勘察单 {order['order_no']} 已提交，重复提交只返回同一份有效勘察（{order.get('survey_report_no')}）",
                "order": self._order_detail(order), "survey_report": report,
            }

        # 未抢占槽位时由提交动作代为完成首次抢占；若槽位已属他人则拒绝并给出去向
        claim = self.claim_order(order["order_no"], person)
        if not claim.get("ok"):
            return claim

        with store.wf_transaction() as tx:
            fresh = tx.get(ORDER_KIND, int(order["id"])) or order
            if fresh.get("survey_report_no"):
                report = tx.get_no(REPORT_KIND, fresh["survey_report_no"])
                return {"ok": True, "duplicate": True,
                        "message": "勘察已存在，重复提交只回一份有效勘察",
                        "order": self._order_detail(fresh), "survey_report": report}
            if fresh.get("assignee") and fresh["assignee"] != person:
                return {"ok": False,
                        "message": f"勘察单 {fresh['order_no']} 获准人为 {fresh['assignee']}，仅其可提交",
                        "forward_to": {"order_no": fresh["order_no"], "person": fresh["assignee"]}}

            returned_location = (
                corrected_location
                or self._point_of(fresh)
                or fresh.get("corrected_location")
                or fresh.get("location")
            )
            report_id = tx.next_global_id()
            report_no = f"SURVEY-R-{report_id:04d}"
            report = {
                "id": report_id,
                "kind": REPORT_KIND,
                "no": report_no,
                "report_no": report_no,
                "order_no": fresh["order_no"],
                "case_no": fresh.get("case_no"),
                "bridge": fresh.get("bridge"),
                "support_no": fresh.get("support_no"),
                "defect_no": fresh.get("defect_no"),
                "slot_key": self._scope_key(fresh, returned_location),
                "person": person,
                "content": content,
                "measured": measured or {},
                "location_observed": fresh.get("location"),
                "location_returned": returned_location,
                "status": "有效",
                "submitted_at": now_text(),
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            tx.insert(report)
            fresh["status"] = ORDER_SUBMITTED
            fresh["assignee"] = person
            fresh["survey_report_no"] = report_no
            fresh["corrected_location"] = returned_location
            fresh["updated_at"] = now_text()
            fresh.setdefault("claim_events", []).append(
                _event("submit", person, f"填写实地勘察并回交修正位置「{returned_location}」，报告 {report_no}")
            )
            tx.update(fresh)
            # 把勘察回交位置挂回病害记录，形成“更正-补勘-回交”闭环
            if fresh.get("defect_id"):
                def append_survey(row: dict[str, Any]) -> None:
                    row.setdefault("勘察回交记录", []).append({
                        "report_no": report_no,
                        "order_no": fresh["order_no"],
                        "person": person,
                        "location_returned": returned_location,
                        "at": report["submitted_at"],
                    })
                tx.patch_module_row("defect_record", int(fresh["defect_id"]), append_survey)
        return {"ok": True,
                "message": f"实地勘察已提交（{report_no}），修正位置「{returned_location}」已回交；本点位仅这一份有效勘察",
                "order": self._order_detail(fresh), "survey_report": report}

    # ------------------------------------------------------------------
    # 综合追查：一个凭据/人员视角的完整承接链
    # ------------------------------------------------------------------

    def trace(self, *, credential: str | None = None, person: str | None = None) -> dict[str, Any]:
        result: dict[str, Any] = {"cases": [], "orders": [], "conflicts": [], "qualifications": []}
        if credential:
            detail = self.case_detail(credential)
            if detail:
                result["cases"].append(detail)
        if person:
            result["orders"] = [self._order_detail(o) for o in self.list_orders(person=person)]
            result["conflicts"] = self.list_conflicts(person=person)
            result["qualifications"] = [
                q for q in store.wf_list(QUAL_KIND) if q.get("person") == person
            ]
        if not credential and not person:
            result["cases"] = [self.case_detail(c["case_no"]) for c in store.wf_list(CASE_KIND)]
            result["orders"] = [self._order_detail(o) for o in store.wf_list(ORDER_KIND)]
            result["conflicts"] = self.list_conflicts()
            result["qualifications"] = store.wf_list(QUAL_KIND)
        return result


disposition_service = DispositionService()
