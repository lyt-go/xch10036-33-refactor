"""跨模块关系的“现有格式”摘要：路由与处置工作流共用同一套字段口径。

维修待处理清单里的审批人看到的具体关系，与既有 ``/api/cross/refs`` 返回的
摘要保持一致：``{id, 编号类字段..., status}``。
"""

from __future__ import annotations

from typing import Any

KEY_FIELDS: dict[str, list[str]] = {
    "bridge_register": ["id", "桥梁编号", "桥梁名称", "结构类型", "status"],
    "sensor_deploy": ["id", "传感器编号", "传感器类型", "安装位置", "status"],
    "strain_data": ["id", "记录编号", "传感器编号", "应变值", "温度补偿", "status"],
    "vibration_data": ["id", "记录编号", "传感器编号", "振动频率", "振幅峰值", "status"],
    "displacement_data": ["id", "记录编号", "传感器编号", "水平位移", "竖向位移", "status"],
    "inspection_task": ["id", "任务编号", "对应桥梁", "巡检类型", "status"],
    "defect_record": ["id", "病害编号", "对应桥梁", "病害类型", "严重等级", "发现位置", "支座编号", "status"],
    "repair_plan": ["id", "方案编号", "对应病害", "维修工艺", "编制人", "方案状态", "status"],
    "load_test": ["id", "试验编号", "对应桥梁", "试验类型", "加载工况", "最大挠度", "残余变形", "试验人", "试验日期", "status"],
    "corrosion_monitor": ["id", "记录编号", "对应桥梁", "检测部位", "腐蚀等级", "status"],
    "cable_force": ["id", "记录编号", "对应桥梁", "拉索编号", "偏差率", "status"],
    "temperature_monitor": ["id", "记录编号", "对应桥梁", "箱梁温度", "温差效应", "status"],
    "tendon_monitor": ["id", "记录编号", "对应桥梁", "钢束编号", "损失率", "status"],
    "damage_predict": ["id", "预测编号", "对应桥梁", "损伤类型", "发生概率", "status"],
    "bearing_monitor": ["id", "记录编号", "对应桥梁", "支座编号", "水平位移", "status"],
    "wind_monitor": ["id", "记录编号", "对应桥梁", "风速值", "涡振振幅", "status"],
    "expansion_joint": ["id", "记录编号", "对应桥梁", "缝编号", "开合量", "status"],
    "crack_monitor": ["id", "记录编号", "对应桥梁", "裂缝位置", "裂缝宽度", "status"],
    "ai_model_config": ["id", "模型编号", "模型名称", "预测目标", "status"],
    "report_generate": ["id", "报告编号", "对应桥梁", "报告类型", "评估等级", "status"],
    # 处置工作流对象
    "disposition_case": ["id", "no", "case_no", "credential", "source_no", "bridge",
                          "target_kind", "status", "handler"],
    "survey_order": ["id", "no", "order_no", "case_no", "channel", "bridge",
                     "support_no", "location", "corrected_location", "booked_by",
                     "assignee", "status", "conflict_no"],
    "survey_qualification": ["id", "no", "person", "bridge", "support_no",
                             "location", "repair_plan_no", "granted_by", "status"],
    "location_correction": ["id", "no", "defect_no", "support_no",
                            "from_location", "to_location", "actor", "status"],
    "survey_conflict": ["id", "no", "slot_key", "bridge", "support_no", "location",
                        "winner_order_no", "winner_person", "status"],
    "survey_report": ["id", "no", "order_no", "person", "location_returned", "submitted_at"],
    "survey_slot": ["id", "no", "slot_key", "bridge", "support_no", "location",
                    "owner_order_no", "owner_person", "status"],
}

TITLE_FIELDS = {
    "bridge_register": "桥梁名称",
    "sensor_deploy": "传感器编号",
    "strain_data": "记录编号",
    "vibration_data": "记录编号",
    "displacement_data": "记录编号",
    "inspection_task": "任务编号",
    "defect_record": "病害编号",
    "repair_plan": "方案编号",
    "load_test": "试验编号",
    "corrosion_monitor": "记录编号",
    "cable_force": "记录编号",
    "temperature_monitor": "记录编号",
    "tendon_monitor": "记录编号",
    "damage_predict": "预测编号",
    "bearing_monitor": "记录编号",
    "wind_monitor": "记录编号",
    "expansion_joint": "记录编号",
    "crack_monitor": "记录编号",
    "ai_model_config": "模型名称",
    "report_generate": "报告编号",
    "disposition_case": "no",
    "survey_order": "no",
    "survey_qualification": "no",
    "location_correction": "no",
    "survey_conflict": "no",
    "survey_report": "no",
    "survey_slot": "no",
}


def summarize_row(module: str, row: dict[str, Any] | None) -> dict[str, Any]:
    """提取记录的关键摘要字段（接口“现有格式”）。"""
    if not row:
        return {}
    fields = KEY_FIELDS.get(module, ["id", "status"])
    return {k: row.get(k) for k in fields if k in row}


def relation_summary(module: str, row: dict[str, Any] | None) -> str:
    """与 store.Store._summary 同口径的单行文本摘要。"""
    if not row:
        return ""
    field = TITLE_FIELDS.get(module)
    title = row.get(field, "") if field else row.get("no", "")
    return f"{title} ({row.get('status', '')})"
