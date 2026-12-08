"""跨模块关联查询 API：桥梁全景视图、数据溯源、关联链路追踪。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.relations import summarize_row
from app.store import store

router = APIRouter(prefix="/api/cross", tags=["跨模块关联"])


@router.get("/bridge/{bridge_name}/relations")
def bridge_relations(bridge_name: str) -> dict[str, Any]:
    """获取指定桥梁的所有关联业务数据全景视图。"""
    related = store.get_bridge_related(bridge_name)
    bridge = None
    for row in store.rows("bridge_register"):
        if row.get("桥梁名称") == bridge_name:
            bridge = row
            break
    if not bridge:
        raise HTTPException(status_code=404, detail=f"桥梁 '{bridge_name}' 不存在")
    return {
        "bridge": bridge,
        "related": {
            k: [_summarize(k, r) for r in v]
            for k, v in related.items() if v
        },
        "total_links": sum(len(v) for v in related.values() if v),
    }


@router.get("/refs/{module}/{entry_id}")
def entry_refs(module: str, entry_id: int) -> dict[str, Any]:
    """获取某个记录的跨模块引用（入向+出向）。"""
    refs = store.get_cross_refs(module, entry_id)
    entry = store.resolve_ref(module, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"记录 {module}/{entry_id} 不存在")
    return {
        "entry": _summarize(module, entry),
        "refs": refs,
        "total_outgoing": len(refs["outgoing"]),
        "total_incoming": len(refs["incoming"]),
    }


@router.get("/sensor/{sensor_no}/data")
def sensor_data_chain(sensor_no: str) -> dict[str, Any]:
    """获取某个传感器所关联的所有监测数据（应变、振动、位移）。"""
    sensor = store.find_by_field("sensor_deploy", "传感器编号", sensor_no)
    if not sensor:
        raise HTTPException(status_code=404, detail=f"传感器 '{sensor_no}' 不存在")

    data_types = {}
    for module, field in [("strain_data", "传感器编号"), ("vibration_data", "传感器编号"),
                           ("displacement_data", "传感器编号")]:
        matches = store.list_by_field(module, field, sensor_no)
        if matches:
            data_types[module] = [_summarize(module, m) for m in matches]

    return {
        "sensor": _summarize("sensor_deploy", sensor),
        "data_links": data_types,
        "total_data_count": sum(len(v) for v in data_types.values()),
    }


@router.get("/predict/{predict_id}/defects")
def predict_defect_chain(predict_id: int) -> dict[str, Any]:
    """获取某个损伤预测所关联的病害记录。"""
    prediction = store.find("damage_predict", predict_id)
    if not prediction:
        raise HTTPException(status_code=404, detail=f"预测结果 {predict_id} 不存在")

    bridge_name = prediction.get("对应桥梁", "")
    defects = store.list_by_field("defect_record", "对应桥梁", bridge_name)

    return {
        "prediction": _summarize("damage_predict", prediction),
        "linked_defects": [_summarize("defect_record", d) for d in defects],
        "defect_count": len(defects),
    }


@router.get("/load-test/{test_id}/repair-plan")
def load_test_repair_chain(test_id: int) -> dict[str, Any]:
    """获取荷载试验异常受理后建立的维修处置关系（含冻结的处置依据）。"""
    load = store.find("load_test", test_id)
    if not load:
        raise HTTPException(status_code=404, detail=f"荷载试验 {test_id} 不存在")

    refs = store.get_cross_refs("load_test", test_id)
    repair_refs = [r for r in refs["outgoing"] if r["ref_type"] == "test_to_repair"]
    defect_refs = [r for r in refs["outgoing"] if r["ref_type"] == "test_to_defect"]
    case_refs = [r for r in refs["outgoing"] if r["ref_type"] == "test_to_disposition"]

    disposition = None
    if case_refs:
        case = store.wf_get("disposition_case", int(case_refs[0]["id"]))
        if case:
            from app.services.disposition import disposition_service

            disposition = disposition_service.case_detail(case["case_no"])

    return {
        "load_test": _summarize("load_test", load),
        "triggered_repairs": [
            r for r in repair_refs if r.get("summary")
        ],
        "defect_edges": [
            r for r in defect_refs if r.get("summary")
        ],
        "has_repair": len(repair_refs) > 0,
        # 重构后的权威受理关系：凭据、冻结依据、当时绑定的具体对象
        "disposition": disposition,
    }


def _summarize(module: str, row: dict[str, Any]) -> dict[str, Any]:
    """提取记录的关键摘要字段（统一口径见 app.relations）。"""
    return summarize_row(module, row)