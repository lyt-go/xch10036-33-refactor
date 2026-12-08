# 桥梁健康监测智能分析系统

桥梁工程师、检测技师和结构分析师共同监测桥梁健康状态，采集传感器数据，AI模型分析结构损伤趋势后按规范生成评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 桥梁档案 | `bridge_register` | 桥梁档案 | 桥梁编号、桥梁名称、结构类型 |
| 传感器部署 | `sensor_deploy` | 传感器档案 | 传感器编号、传感器类型、安装位置 |
| 应变数据 | `strain_data` | 应变记录 | 记录编号、传感器编号、应变值 |
| 振动数据 | `vibration_data` | 振动记录 | 记录编号、传感器编号、振动频率 |
| 位移监测 | `displacement_data` | 位移记录 | 记录编号、传感器编号、水平位移 |
| 巡检任务 | `inspection_task` | 巡检任务 | 任务编号、对应桥梁、巡检类型 |
| 病害记录 | `defect_record` | 病害记录 | 病害编号、对应桥梁、病害类型 |
| 维修方案 | `repair_plan` | 维修方案 | 方案编号、对应病害、维修工艺 |
| 荷载试验 | `load_test` | 试验记录 | 试验编号、对应桥梁、试验类型 |
| 腐蚀监测 | `corrosion_monitor` | 腐蚀记录 | 记录编号、对应桥梁、检测部位 |
| 索力监测 | `cable_force` | 索力记录 | 记录编号、对应桥梁、拉索编号 |
| 温度监测 | `temperature_monitor` | 温度记录 | 记录编号、对应桥梁、测点位置 |
| 预应力监测 | `tendon_monitor` | 预应力记录 | 记录编号、对应桥梁、钢束编号 |
| 损伤预测 | `damage_predict` | 预测结果 | 预测编号、对应桥梁、预测模型 |
| 支座监测 | `bearing_monitor` | 支座记录 | 记录编号、对应桥梁、支座编号 |
| 风振监测 | `wind_monitor` | 风振记录 | 记录编号、对应桥梁、风速值 |
| 伸缩缝监测 | `expansion_joint` | 伸缩缝记录 | 记录编号、对应桥梁、缝编号 |
| 裂缝监测 | `crack_monitor` | 裂缝记录 | 记录编号、对应桥梁、裂缝位置 |
| AI模型配置 | `ai_model_config` | 模型配置 | 模型编号、模型名称、预测目标 |
| 报告生成 | `report_generate` | 评估报告 | 报告编号、对应桥梁、报告类型 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 荷载异常 → 维修处置关系重构

荷载试验「标记异常」后的关系选择与查看入口集中在 `app/services/disposition.py`
（`DispositionService`）与 `app/routers/disposition.py`，持久化使用 SQLite 中独立的
`workflow_docs` 表（不新增第 21 个业务模块，20 个模块契约不变），并继续写既有
`cross_refs` 关系边（`test_to_repair` / `test_to_defect` / `test_to_disposition`），
旧的 `/api/cross/refs/...` 与 `/api/cross/load-test/{id}/repair-plan` 入口保持可用。

核心语义（验收脚本见 `backend/tests/test_disposition_scenario.py`）：

- **选择规则不变**：标记异常时先找同一桥梁下既有维修方案（方案.对应病害 → 病害.对应桥梁），
  没有方案时保留同桥病害边；「确认正常」不产生处置单。
- **受理即冻结**：首次异常生成处置受理单与处置凭据（`DISP-xxxx`），冻结当时的荷载结果
  依据与关系目标快照；审批人在 `GET /api/dispositions` 按既有摘要格式拿到
  `relationship: { module, id, ref_type, summary, no }`。
- **重投幂等**：旧页面中断后重发同一「标记异常」动作，按来源试验找回原单，只追加
  `resubmit` 事件，不重新选择；受理后新登记但未绑定的同桥方案不会成为本次办理对象。
- **新异常走新规则**：另一笔合法异常是新受理单，按原优先级自然采用新方案；两张凭据、
  两个入口可分别核对不同实际处置。
- **凭据取件与追溯**：`POST /api/dispositions/claim`（`{credential, handler}`）凭原凭据
  取件；`GET /api/dispositions/{credential}` 返回冻结依据、当前关系、同桥方案绑定情况与事件链。
- **现场勘察互斥**：`POST /api/survey-orders` 凭凭据预约；
  `POST /api/defect_record/{id}/correct-location` 在同一支座内更正位置；
  `POST /api/survey-orders/{no}/authorize-supplement` 批准原单补勘；
  `POST /api/survey-qualifications/grant` 授予新方案承办人同等资格；
  `POST /api/survey-orders/{no}/claim` 与 `POST /api/survey-requests`
  对同一（桥梁/支座/点位）槽位原子抢占，唯一获准；冲突返回 `conflict` 与 `forward_to`
  承接去向，可用 `GET /api/survey-conflicts`、`GET /api/survey-slots` 追查，
  主管可经 `POST /api/survey-conflicts/{no}/adjudicate` 裁决。
- **唯一有效勘察**：`POST /api/survey-orders/{no}/submit` 仅获准人可提交并回交修正位置；
  重复提交返回同一份报告（`duplicate: true`），冲突方提交被拒。

前端新增两个入口（侧边导航）：`/dispositions`（维修待处理清单：关系核对、凭据取件、
审批、依据追溯、同桥方案绑定核对）与 `/surveys`（现场勘察：预约、更正、补勘授权、
资格授予、开勘冲突、提交与承接去向）；荷载试验工作台的「查看关联」面板中，
处置单边可直接跳回处置详情。

