"""应变数据领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_strain_checked


class StrainDataService(BaseModuleService):
    MODULE = "strain_data"
    ENTITY = "应变记录"
    OPERATION_TERM = "数据校验"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "传感器编号", "应变值", "温度补偿", "采集时间", "数据来源", "记录人", "备注说明"]
    REQUIRED_FIELDS = ["记录编号", "传感器编号", "应变值"]
    STATUS_ORDER = ["已采集", "已校验", "已标注", "异常数据"]
    ACTION_RULES = {"数据校验": "已校验", "标注异常": "已标注", "重置校验": "异常数据"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action, context=None):
        if action == "数据校验":
            on_strain_checked(entry)
