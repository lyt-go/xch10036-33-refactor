"""荷载试验领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_load_test_result


class LoadTestService(BaseModuleService):
    MODULE = "load_test"
    ENTITY = "试验记录"
    OPERATION_TERM = "开始试验"
    ACTION_HOLD = None
    LIST_FIELDS = ["试验编号", "对应桥梁", "试验类型", "加载工况", "最大挠度", "残余变形", "试验人", "试验日期"]
    REQUIRED_FIELDS = ["试验编号", "对应桥梁", "试验类型"]
    STATUS_ORDER = ["待试验", "试验中", "结果正常", "结果异常"]
    ACTION_RULES = {"开始试验": "试验中", "确认正常": "结果正常", "标记异常": "结果异常"}
    NEGATIVE_ACTIONS = ["标记异常"]

    def _post_action(self, entry, action, context=None):
        if action == "确认正常":
            on_load_test_result(entry, abnormal=False)
        elif action == "标记异常":
            on_load_test_result(entry, abnormal=True)
