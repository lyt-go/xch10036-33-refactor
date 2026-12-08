"""重构验收测试：荷载异常 → 维修处置关系选择/查看入口 + 勘察冲突处置。

覆盖任务描述中的完整情景：
- 标记异常沿用既有优先级（先同桥既有维修方案，无方案保留同桥病害边）；
- 正常工况不写处置清单；
- 受理后响应中断、旧页面重投幂等，后登记的同桥方案不得顶替原办理对象；
- 凭原处置凭据取件、从清单关联详情追查原处置依据；
- 新的合法异常按原优先级采用新方案，两个入口核对不同处置；
- 病害位置同一支座更正、原勘察单补勘授权、新方案承办人同等资格；
- 开勘冲突唯一获准、失败者查清承接去向、胜者提交并回交修正位置；
- 重复提交只回一份有效勘察；其他试验新异常仍可采用新方案。

运行：
    cd backend && .venv/bin/python -m pytest tests/test_disposition_scenario.py -q
"""

from __future__ import annotations

import os
import sys
import tempfile
import uuid

# 独立运行时使用临时数据库；与 test_cross_module 同会话运行时复用其 store 单例，
# 本文件全部使用带唯一标记的实体编号，避免相互干扰。
if "WORKBENCH_DB" not in os.environ:
    tmpdir = tempfile.mkdtemp(prefix="test_disp_")
    os.environ["WORKBENCH_DB"] = os.path.join(tmpdir, "workbench.sqlite3")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from app.store import store  # noqa: E402
from app.services.bridge_register import BridgeRegisterService  # noqa: E402
from app.services.defect_record import DefectRecordService  # noqa: E402
from app.services.load_test import LoadTestService  # noqa: E402
from app.services.repair_plan import RepairPlanService  # noqa: E402
from app.services.disposition import DispositionService  # noqa: E402


@pytest.fixture(scope="module")
def services():
    return {
        "bridge": BridgeRegisterService(),
        "defect": DefectRecordService(),
        "load": LoadTestService(),
        "plan": RepairPlanService(),
        "disp": DispositionService(),
    }


def _build_chain(services, tag: str, *, with_initial_plan: bool = False):
    """建立一座专用桥 + 一个东侧三号点病害 + 一笔待试验荷载。"""
    bridge, missing = services["bridge"].create_entry({
        "桥梁编号": f"BRID-{tag}", "桥梁名称": f"情景桥-{tag}", "结构类型": "连续梁桥",
        "跨度等级": "大型", "建成年代": "2026年", "管养单位": "情景管养局",
        "登记人": "主管", "备注说明": "处置重构验收专用",
    })
    assert bridge is not None and not missing, missing
    services["bridge"].run_action(bridge["id"], "确认建档")

    defect, missing = services["defect"].create_entry({
        "病害编号": f"DEFE-{tag}", "对应桥梁": f"情景桥-{tag}", "病害类型": "支座偏位",
        "严重等级": "3级", "发现位置": f"情景桥-{tag} B-{tag}支座东侧三号点",
        "影像编号": f"IMG-{tag}", "记录人": "刘技师", "记录日期": "2026-12-08",
    })
    assert defect is not None and not missing, missing
    services["defect"].run_action(defect["id"], "确认病害")

    plan = None
    if with_initial_plan:
        plan, missing = services["plan"].create_entry({
            "方案编号": f"REPA-{tag}-OLD", "对应病害": f"DEFE-{tag}",
            "维修工艺": "常规支座加固", "材料清单": "材料A", "工期预估": "4天",
            "编制人": "周工", "方案状态": "已批准", "备注说明": "受理前已存在的同桥方案",
        })
        assert plan is not None and not missing, missing

    load, missing = services["load"].create_entry({
        "试验编号": f"LOAD-{tag}-1", "对应桥梁": f"情景桥-{tag}", "试验类型": "静载试验",
        "加载工况": "偏载工况", "最大挠度": "62mm", "残余变形": "8.5mm",
        "试验人": "冯工", "试验日期": "2026-12-08",
    })
    assert load is not None and not missing, missing
    return {"bridge": bridge, "defect": defect, "plan_old": plan, "load": load}


class TestDispositionRelationRefactor:
    """关系选择、冻结、重投幂等与双入口核对。"""

    def test_normal_result_writes_no_disposition(self, services):
        tag = uuid.uuid4().hex[:8]
        chain = _build_chain(services, tag)
        entry, msg = services["load"].run_action(chain["load"]["id"], "确认正常")
        assert entry is not None and entry["status"] == "结果正常", msg
        cases = services["disp"].list_cases(keyword=f"LOAD-{tag}")
        assert cases["total"] == 0, "正常工况不应写入维修处置清单"

    def test_anomaly_prefers_existing_plan_then_defect_edge(self, services):
        tag = uuid.uuid4().hex[:8]
        # 桥在受理前已有同桥方案 -> 优先绑定方案
        chain = _build_chain(services, tag, with_initial_plan=True)
        entry, msg = services["load"].run_action(chain["load"]["id"], "标记异常")
        assert entry is not None, msg
        cases = services["disp"].list_cases(keyword=f"LOAD-{tag}-1")
        assert cases["total"] == 1
        item = cases["items"][0]
        assert item["target_kind"] == "repair_plan"
        assert item["relationship"]["no"] == f"REPA-{tag}-OLD"
        refs = store.get_cross_refs("load_test", chain["load"]["id"])["outgoing"]
        assert any(r["ref_type"] == "test_to_repair" and r["id"] == chain["plan_old"]["id"]
                   for r in refs)

        # 另一座没有方案的桥 -> 保留病害边
        tag2 = uuid.uuid4().hex[:8]
        chain2 = _build_chain(services, tag2)
        services["load"].run_action(chain2["load"]["id"], "标记异常")
        item2 = services["disp"].list_cases(keyword=f"LOAD-{tag2}-1")["items"][0]
        assert item2["target_kind"] == "defect_record"
        assert item2["relationship"]["no"] == f"DEFE-{tag2}"
        refs2 = store.get_cross_refs("load_test", chain2["load"]["id"])["outgoing"]
        assert any(r["ref_type"] == "test_to_defect" and r["id"] == chain2["defect"]["id"]
                   for r in refs2)

    def test_replay_after_new_plan_keeps_original_binding_and_trace(self, services):
        tag = uuid.uuid4().hex[:8]
        chain = _build_chain(services, tag)  # 受理时同桥无方案
        services["load"].run_action(chain["load"]["id"], "标记异常")
        cred = services["disp"].list_cases(keyword=f"LOAD-{tag}-1")["items"][0]["credential"]

        # 另一窗口登记同桥新方案（乙导入）
        new_plan, missing = services["plan"].create_entry({
            "方案编号": f"REPA-{tag}-NEW", "对应病害": f"DEFE-{tag}",
            "维修工艺": "支座更换+东侧四号点复位", "材料清单": "新支座",
            "工期预估": "3天", "编制人": "乙", "方案状态": "编制中",
            "备注说明": "响应中断期间另一窗口登记",
        })
        assert new_plan is not None and not missing, missing

        # 旧页面重投
        entry, msg = services["load"].run_action(chain["load"]["id"], "标记异常")
        assert entry is not None, msg
        all_cases = [c for c in store.wf_list("disposition_case")
                     if c.get("source_no") == f"LOAD-{tag}-1"]
        assert len(all_cases) == 1, "重投不得产生第二张受理单"
        case = services["disp"].get_case_ref(cred)
        assert case["target"]["module"] == "defect_record"
        assert case["target"]["id"] == chain["defect"]["id"], "原受理仍指原病害"
        assert case["resubmit_count"] == 1

        refs = store.get_cross_refs("load_test", chain["load"]["id"])["outgoing"]
        assert not any(r["ref_type"] == "test_to_repair" and r["id"] == new_plan["id"]
                       for r in refs), "新登记未绑定方案不得成为本次办理对象"
        assert sum(1 for r in refs if r["ref_type"] == "test_to_defect"
                   and r["id"] == chain["defect"]["id"]) == 1

        # 凭原凭据取件 + 关联详情追溯
        claim = services["disp"].claim_case(cred, "甲")
        assert claim["ok"], claim.get("message")
        detail = services["disp"].case_detail(cred)
        assert detail["basis"]["frozen_result"]["试验编号"] == f"LOAD-{tag}-1"
        assert detail["basis"]["trace_refs_endpoint"].endswith(
            f"/api/cross/refs/load_test/{chain['load']['id']}")
        new_view = [p for p in detail["same_bridge_repair_plans"]
                    if p["方案编号"] == f"REPA-{tag}-NEW"][0]
        assert new_view["is_case_target"] is False
        assert new_view["bound_case_nos"] == []

        # 新的合法异常按原优先级采用新方案；两个入口核对不同处置
        load2, missing = services["load"].create_entry({
            "试验编号": f"LOAD-{tag}-2", "对应桥梁": f"情景桥-{tag}", "试验类型": "静载试验",
            "加载工况": "正载工况", "最大挠度": "55mm", "残余变形": "4mm",
            "试验人": "冯工", "试验日期": "2026-12-08",
        })
        assert load2 is not None and not missing, missing
        services["load"].run_action(load2["id"], "标记异常")
        new_item = services["disp"].list_cases(keyword=f"LOAD-{tag}-2")["items"][0]
        assert new_item["target_kind"] == "repair_plan"
        assert new_item["relationship"]["no"] == f"REPA-{tag}-NEW"

        old_detail = services["disp"].case_detail(cred)
        new_detail = services["disp"].case_detail(new_item["credential"])
        assert old_detail["relationship"]["no"] == f"DEFE-{tag}"
        assert new_detail["relationship"]["no"] == f"REPA-{tag}-NEW"
        assert old_detail["credential"] != new_detail["credential"]

        # 其他试验的新异常仍可采用新方案
        load3, _ = services["load"].create_entry({
            "试验编号": f"LOAD-{tag}-3", "对应桥梁": f"情景桥-{tag}", "试验类型": "动载试验",
            "加载工况": "刹车工况", "最大挠度": "--", "残余变形": "--",
            "试验人": "冯工", "试验日期": "2026-12-08",
        })
        services["load"].run_action(load3["id"], "标记异常")
        third = services["disp"].list_cases(keyword=f"LOAD-{tag}-3")["items"][0]
        assert third["relationship"]["no"] == f"REPA-{tag}-NEW"

        # 审批人按现有格式拿到关系
        approved = services["disp"].approve_case(new_item["credential"], "审批主管")
        assert approved["ok"], approved.get("message")
        approved_items = services["disp"].list_cases(status="审批通过")["items"]
        assert any(i["case_no"] == new_item["case_no"]
                   and i["relationship"]["summary"] == f"REPA-{tag}-NEW (编制中)"
                   for i in approved_items)


class TestSurveyConflictAndReturn:
    """现场勘察预约、位置更正、资格授予、单胜者提交与去向追查。"""

    def test_full_survey_conflict_one_valid_report(self, services):
        tag = uuid.uuid4().hex[:8]
        chain = _build_chain(services, tag)  # 病害位置=东侧三号点
        services["load"].run_action(chain["load"]["id"], "标记异常")
        cred = services["disp"].list_cases(keyword=f"LOAD-{tag}-1")["items"][0]["credential"]
        services["disp"].claim_case(cred, "甲")

        # 乙导入的同桥新方案
        new_plan, missing = services["plan"].create_entry({
            "方案编号": f"REPA-{tag}-B", "对应病害": f"DEFE-{tag}",
            "维修工艺": "支座更换", "材料清单": "支座", "工期预估": "2天",
            "编制人": "乙", "方案状态": "编制中", "备注说明": "乙导入",
        })
        assert new_plan is not None and not missing, missing

        # 甲用原病害凭据预约勘察（三号点），尚未到场确认
        book = services["disp"].book_survey(
            person="甲", location="东侧三号点", credential=cred, support_no=f"B-{tag}")
        assert book["ok"], book.get("message")
        order_a = book["order"]["order_no"]
        assert book["order"]["status"] == "已预约"
        assert book["order"]["arrival_confirmed"] is False
        assert services["disp"].book_survey(
            person="甲", location="东侧三号点", credential=cred,
            support_no=f"B-{tag}").get("duplicate") is True

        # 位置在同一支座内更正到东侧四号点；跨支座必须拒绝
        corr = services["disp"].correct_defect_location(
            chain["defect"]["id"],
            to_location=f"情景桥-{tag} B-{tag}支座东侧四号点",
            from_location=f"情景桥-{tag} B-{tag}支座东侧三号点",
            support_no=f"B-{tag}", actor="主管")
        assert corr["ok"], corr.get("message")
        bad = services["disp"].correct_defect_location(
            chain["defect"]["id"], to_location="其他支座东侧一号点", support_no="B-OTHER")
        assert bad["ok"] is False

        # 主管：甲在原单补勘四号点；乙获同等资格
        sup = services["disp"].authorize_supplement(
            order_a, approver="主管", location="东侧四号点")
        assert sup["ok"] and sup["order"]["supplement"]["person"] == "甲"
        qual = services["disp"].grant_qualification(
            person="乙", location="东侧四号点", support_no=f"B-{tag}",
            repair_plan_ref=f"REPA-{tag}-B", granted_by="主管")
        assert qual["ok"], qual.get("message")
        qual_no = qual["qualification"]["qual_no"]

        # 甲先在原单补勘开勘并胜出
        claim_a = services["disp"].claim_order(order_a, "甲")
        assert claim_a["ok"] and claim_a.get("claim_result") == "won", claim_a.get("message")

        # 乙从新方案请求开勘 -> 冲突，能查清承接去向
        req_b = services["disp"].request_open_survey(
            person="乙", repair_plan_ref=f"REPA-{tag}-B",
            location="东侧四号点", support_no=f"B-{tag}", qualification_ref=qual_no)
        assert req_b["ok"] is False and req_b.get("claim_result") == "conflict", req_b.get("message")
        assert req_b["forward_to"]["order_no"] == order_a
        assert req_b["forward_to"]["person"] == "甲"
        order_b = req_b["order_requested"]["order_no"]
        conflict_no_b = req_b["conflict"]["conflict_no"]

        own_conflicts = [c for c in services["disp"].list_conflicts()
                         if c["conflict_no"] == conflict_no_b]
        assert len(own_conflicts) == 1
        assert own_conflicts[0]["winner_order_no"] == order_a
        slot = services["disp"].slot_view(
            bridge=f"情景桥-{tag}", location="东侧四号点", support_no=f"B-{tag}")
        assert slot["slot"]["owner_order_no"] == order_a
        b_detail = services["disp"].get_order_ref(order_b)
        assert b_detail["status"] == "开勘冲突"
        assert b_detail["forward_to"]["order_no"] == order_a

        # 获准方甲填写实地勘察并回交修正位置
        submitted = services["disp"].submit_survey(
            order_a, "甲",
            content="实地核查东侧四号点，支座状态确认，实测位移3mm",
            measured={"水平位移mm": 3}, corrected_location="东侧四号点")
        assert submitted["ok"], submitted.get("message")
        report_no = submitted["survey_report"]["report_no"]
        assert submitted["survey_report"]["location_returned"] == "东侧四号点"
        assert submitted["order"]["status"] == "已提交"

        # 重复提交只回一份有效勘察；冲突方乙提交被拒
        dup = services["disp"].submit_survey(order_a, "甲", content="重复提交")
        assert dup["ok"] and dup.get("duplicate")
        assert dup["survey_report"]["report_no"] == report_no
        blocked = services["disp"].submit_survey(order_b, "乙", content="乙强交")
        assert blocked["ok"] is False

        reports = [r for r in store.wf_list("survey_report")
                   if r.get("order_no") in (order_a, order_b)]
        assert len(reports) == 1 and reports[0]["report_no"] == report_no

        # 原受理始终指向原病害（凭据详情不受勘察冲突影响）
        final_case = services["disp"].case_detail(cred)
        assert final_case["relationship"]["module"] == "defect_record"
        assert final_case["relationship"]["id"] == chain["defect"]["id"]

    def test_conflict_can_be_adjudicated_and_transfer_traced(self, services):
        tag = uuid.uuid4().hex[:8]
        chain = _build_chain(services, tag)
        services["load"].run_action(chain["load"]["id"], "标记异常")
        cred = services["disp"].list_cases(keyword=f"LOAD-{tag}-1")["items"][0]["credential"]
        services["disp"].claim_case(cred, "甲")
        services["plan"].create_entry({
            "方案编号": f"REPA-{tag}-B", "对应病害": f"DEFE-{tag}",
            "维修工艺": "换支座", "材料清单": "x", "工期预估": "1天",
            "编制人": "乙", "方案状态": "编制中",
        })
        book_a = services["disp"].book_survey(
            person="甲", location="东侧四号点", credential=cred, support_no=f"S-{tag}")
        order_a = book_a["order"]["order_no"]
        # 乙先抢
        req_b = services["disp"].request_open_survey(
            person="乙", repair_plan_ref=f"REPA-{tag}-B",
            location="东侧四号点", support_no=f"S-{tag}")
        assert req_b["ok"] is True
        order_b = req_b["order_requested"]["order_no"]
        # 甲冲突并查到去向
        conflict_a = services["disp"].claim_order(order_a, "甲")
        assert conflict_a["ok"] is False
        assert conflict_a["forward_to"]["order_no"] == order_b
        # 主管裁决由原单甲承接（定位本点位本次冲突，避免取到历史冲突）
        conflict_no = conflict_a["conflict"]["conflict_no"]
        adj = services["disp"].resolve_conflict(
            conflict_no, winner_order_no=order_a, decided_by="主管",
            note="原安排现场责任仍可办理")
        assert adj["ok"], adj.get("message")
        slot = services["disp"].slot_view(
            bridge=f"情景桥-{tag}", location="东侧四号点", support_no=f"S-{tag}")
        assert slot["slot"]["owner_order_no"] == order_a
        assert services["disp"].get_order_ref(order_b)["status"] == "已转交"
        assert services["disp"].get_order_ref(order_b)["forward_to"]["order_no"] == order_a
        # 裁决后甲可以提交
        sub = services["disp"].submit_survey(order_a, "甲", content="补勘完成",
                                              corrected_location="东侧四号点")
        assert sub["ok"], sub.get("message")

    def test_conflict_matches_when_location_wording_differs(self, services):
        """完整位置描述与点位短语（东侧四号点）指向同一点位时仍应判冲突。"""
        tag = uuid.uuid4().hex[:8]
        chain = _build_chain(services, tag)
        bridge_name = f"情景桥-{tag}"
        support = f"B-{tag}"
        services["load"].run_action(chain["load"]["id"], "标记异常")
        cred = services["disp"].list_cases(keyword=f"LOAD-{tag}-1")["items"][0]["credential"]
        services["disp"].claim_case(cred, "甲")
        services["plan"].create_entry({
            "方案编号": f"REPA-{tag}-B", "对应病害": f"DEFE-{tag}",
            "维修工艺": "换支座", "材料清单": "x", "工期预估": "1天",
            "编制人": "乙", "方案状态": "编制中",
        })
        book_a = services["disp"].book_survey(
            person="甲", location="东侧三号点", credential=cred, support_no=support)
        order_a = book_a["order"]["order_no"]
        long_point = f"{bridge_name} {support}支座东侧四号点"
        corr = services["disp"].correct_defect_location(
            chain["defect"]["id"], to_location=long_point,
            from_location=f"{bridge_name} {support}支座东侧三号点",
            support_no=support)
        assert corr["ok"], corr.get("message")
        # 补勘授权不显式给点位 -> 取最近更正的完整位置
        sup = services["disp"].authorize_supplement(order_a, approver="主管")
        assert sup["ok"], sup.get("message")
        assert sup["order"]["corrected_location"] == long_point
        services["disp"].grant_qualification(
            person="乙", location="东侧四号点", support_no=support,
            repair_plan_ref=f"REPA-{tag}-B")
        claim_a = services["disp"].claim_order(order_a, "甲")
        assert claim_a["ok"] and claim_a.get("claim_result") == "won"
        # 乙用点位短语请求，仍应与甲的完整位置槽位冲突
        req_b = services["disp"].request_open_survey(
            person="乙", repair_plan_ref=f"REPA-{tag}-B",
            location="东侧四号点", support_no=support)
        assert req_b["ok"] is False and req_b.get("claim_result") == "conflict", req_b
        assert req_b["forward_to"]["order_no"] == order_a
        slot = services["disp"].slot_view(
            bridge=bridge_name, location="东侧四号点", support_no=support)
        assert slot["slot"] is not None and slot["slot"]["owner_order_no"] == order_a


class TestExistingCrossRefContract:
    """重构后既有跨模块查询契约不被破坏。"""

    def test_chain6_style_refs_remain(self, services):
        # 直接复用种子 LOAD-003 / DEFE-004 的链路口径（独立 DB 或共享库均可）
        defect_service = services["defect"]
        defect_service.run_action(4, "确认病害")
        entry, msg = services["load"].run_action(3, "标记异常")
        assert entry is not None, msg
        refs = store.get_cross_refs("load_test", 3)["outgoing"]
        assert len(refs) >= 1
        assert any(r["ref_type"] in ("test_to_repair", "test_to_defect", "test_to_disposition")
                   for r in refs)
        assert len(refs) >= 1
