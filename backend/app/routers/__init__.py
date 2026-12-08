"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

注意注册顺序：处置/勘察工作流路由含有 ``/api/dispositions`` 等与通用资源路由
``GET /api/{module}`` 同形的字面路径，必须先于 resource 注册，否则会被
``/{module}`` 动态路由抢先匹配成未知模块。
"""
from app.routers import disposition, cross_ref, resource

ROUTERS = [disposition, cross_ref, resource]
