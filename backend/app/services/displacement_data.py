"""位移监测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_displacement_reviewed


class DisplacementDataService(BaseModuleService):
    MODULE = "displacement_data"
    ENTITY = "位移记录"
    OPERATION_TERM = "核对数据"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "传感器编号", "水平位移", "竖向位移", "累计位移", "采集时间", "记录人", "备注说明"]
    REQUIRED_FIELDS = ["记录编号", "传感器编号", "水平位移"]
    STATUS_ORDER = ["已采集", "已核对", "阈值告警", "已处理"]
    ACTION_RULES = {"核对数据": "已核对", "标记告警": "阈值告警", "处理完成": "已处理"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "核对数据":
            on_displacement_reviewed(entry)
