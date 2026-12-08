"""病害记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_defect_confirmed


class DefectRecordService(BaseModuleService):
    MODULE = "defect_record"
    ENTITY = "病害记录"
    OPERATION_TERM = "确认病害"
    ACTION_HOLD = None
    LIST_FIELDS = ["病害编号", "对应桥梁", "病害类型", "严重等级", "发现位置", "影像编号", "记录人", "记录日期"]
    REQUIRED_FIELDS = ["病害编号", "对应桥梁", "病害类型"]
    STATUS_ORDER = ["待确认", "已确认", "制定方案", "已修复"]
    ACTION_RULES = {"确认病害": "已确认", "制定方案": "制定方案", "修复完成": "已修复"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "确认病害":
            on_defect_confirmed(entry)
