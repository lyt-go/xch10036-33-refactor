"""巡检任务领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_inspection_done


class InspectionTaskService(BaseModuleService):
    MODULE = "inspection_task"
    ENTITY = "巡检任务"
    OPERATION_TERM = "派发任务"
    ACTION_HOLD = None
    LIST_FIELDS = ["任务编号", "对应桥梁", "巡检类型", "计划日期", "检查部位", "指派技师", "任务状态", "备注说明"]
    REQUIRED_FIELDS = ["任务编号", "对应桥梁", "巡检类型"]
    STATUS_ORDER = ["待派发", "已派发", "执行中", "已完成"]
    ACTION_RULES = {"派发任务": "已派发", "开始执行": "执行中", "完成任务": "已完成"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "完成任务":
            on_inspection_done(entry)
