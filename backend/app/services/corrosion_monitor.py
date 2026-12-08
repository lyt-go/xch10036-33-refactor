"""腐蚀监测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_corrosion_needs_repair


class CorrosionMonitorService(BaseModuleService):
    MODULE = "corrosion_monitor"
    ENTITY = "腐蚀记录"
    OPERATION_TERM = "提交检测"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "对应桥梁", "检测部位", "腐蚀等级", "涂层状态", "检测方法", "检测人", "检测日期"]
    REQUIRED_FIELDS = ["记录编号", "对应桥梁", "检测部位"]
    STATUS_ORDER = ["待检测", "已检测", "需维修", "已处理"]
    ACTION_RULES = {"提交检测": "已检测", "标记维修": "需维修", "处理完成": "已处理"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "标记维修":
            on_corrosion_needs_repair(entry)
