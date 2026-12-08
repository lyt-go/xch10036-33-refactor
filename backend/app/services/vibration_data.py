"""振动数据领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_vibration_analyzed


class VibrationDataService(BaseModuleService):
    MODULE = "vibration_data"
    ENTITY = "振动记录"
    OPERATION_TERM = "频谱分析"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "传感器编号", "振动频率", "振幅峰值", "阻尼比", "采集时间", "记录人", "备注说明"]
    REQUIRED_FIELDS = ["记录编号", "传感器编号", "振动频率"]
    STATUS_ORDER = ["已采集", "已分析", "振型异常", "已归档"]
    ACTION_RULES = {"频谱分析": "已分析", "标记异常": "振型异常", "归档数据": "已归档"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "频谱分析":
            on_vibration_analyzed(entry)
