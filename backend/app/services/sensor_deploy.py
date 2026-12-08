"""传感器部署领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.domain import on_sensor_confirmed


class SensorDeployService(BaseModuleService):
    MODULE = "sensor_deploy"
    ENTITY = "传感器档案"
    OPERATION_TERM = "确认部署"
    ACTION_HOLD = None
    LIST_FIELDS = ["传感器编号", "传感器类型", "安装位置", "量程范围", "采样频率", "部署日期", "责任人", "备注说明"]
    REQUIRED_FIELDS = ["传感器编号", "传感器类型", "安装位置"]
    STATUS_ORDER = ["待部署", "运行中", "数据异常", "已停用"]
    ACTION_RULES = {"确认部署": "运行中", "标记异常": "数据异常", "停用设备": "已停用"}
    NEGATIVE_ACTIONS = ["停用设备"]

    def _post_action(self, entry, action, context=None):
        if action == "确认部署":
            on_sensor_confirmed(entry)
