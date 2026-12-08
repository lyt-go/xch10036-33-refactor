"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from app.seed import SEED_ROWS

# 荷载异常 -> 维修处置 重构后新增的工作流对象种类。
# 它们不是第 21 个业务模块（20 个模块契约保持不变），而是与 cross_refs 同级的
# 持久化工作流文档：处置受理单、现场勘察单、勘察资格、位置更正、冲突、勘察报告、槽位锁。
WORKFLOW_KINDS = (
    "disposition_case",
    "survey_order",
    "survey_qualification",
    "location_correction",
    "survey_conflict",
    "survey_report",
    "survey_slot",
)

WORKFLOW_TITLE_FIELDS = {
    "disposition_case": "no",
    "survey_order": "no",
    "survey_qualification": "no",
    "location_correction": "no",
    "survey_conflict": "no",
    "survey_report": "no",
    "survey_slot": "no",
}


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS cross_refs ("
                "  source_module TEXT NOT NULL, source_id INTEGER NOT NULL,"
                "  target_module TEXT NOT NULL, target_id INTEGER NOT NULL,"
                "  ref_type TEXT NOT NULL,"
                "  PRIMARY KEY (source_module, source_id, target_module, target_id, ref_type)"
                ")"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS workflow_docs ("
                "  id INTEGER PRIMARY KEY,"
                "  kind TEXT NOT NULL,"
                "  doc_no TEXT,"
                "  doc TEXT NOT NULL,"
                "  created_at TEXT,"
                "  updated_at TEXT,"
                "  UNIQUE (kind, doc_no)"
                ")"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    # ===== 处置/勘察工作流文档 =====

    @contextmanager
    def wf_transaction(self):
        """工作流写事务。

        若外层正处于 ``store.edit(module)`` 事务（例如荷载动作钩子内受理异常），
        则复用同一连接与事务，保证“试验状态 + 处置单 + 关系边”一次提交；
        否则开启独立的 IMMEDIATE 事务，使勘察槽位抢占等读-判-写串行化。
        """
        active = self.active.get()
        if active is not None:
            yield WorkflowUnit(active[0], self, owns_connection=False)
            return
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield WorkflowUnit(db, self, owns_connection=True)

    def wf_list(self, kind: str) -> list[dict]:
        active = self.active.get()
        if active is not None:
            db = active[0]
            rows = db.execute(
                "SELECT doc FROM workflow_docs WHERE kind=? ORDER BY id", (kind,)
            ).fetchall()
            return [json.loads(r[0]) for r in rows]
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT doc FROM workflow_docs WHERE kind=? ORDER BY id", (kind,)
            ).fetchall()
            return [json.loads(r[0]) for r in rows]

    def wf_get(self, kind: str, doc_id: int) -> dict | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT doc FROM workflow_docs WHERE kind=? AND id=?",
                (kind, doc_id),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def wf_get_no(self, kind: str, doc_no: str) -> dict | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT doc FROM workflow_docs WHERE kind=? AND doc_no=?",
                (kind, str(doc_no)),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def resolve_ref(self, module: str, entry_id: int) -> dict | None:
        """跨模块引用解析：20 个业务模块走 modules 表，工作流对象走 workflow_docs。"""
        if module in WORKFLOW_KINDS:
            return self.wf_get(module, entry_id)
        return self.find(module, entry_id)

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def find_by_field(self, module, field: str, value: str):
        """按字段值查找记录（返回第一条匹配项）。"""
        for row in self.rows(module):
            if str(row.get(field, "")) == value:
                return row
        return None

    def list_by_field(self, module, field: str, value: str):
        """按字段值查找所有匹配记录。"""
        return [
            row for row in self.rows(module)
            if str(row.get(field, "")) == value
        ]

    def add_cross_ref(self, source_module: str, source_id: int,
                      target_module: str, target_id: int, ref_type: str):
        """添加跨模块引用关系。"""
        active = self.active.get()
        if active:
            db = active[0]
            db.execute(
                "INSERT OR IGNORE INTO cross_refs VALUES (?,?,?,?,?)",
                (source_module, source_id, target_module, target_id, ref_type),
            )
            return
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO cross_refs VALUES (?,?,?,?,?)",
                (source_module, source_id, target_module, target_id, ref_type),
            )

    def remove_cross_ref(self, source_module: str, source_id: int,
                         target_module: str, target_id: int, ref_type: str):
        with closing(self.connect()) as db, db:
            db.execute(
                "DELETE FROM cross_refs WHERE source_module=? AND source_id=? "
                "AND target_module=? AND target_id=? AND ref_type=?",
                (source_module, source_id, target_module, target_id, ref_type),
            )

    def get_cross_refs(self, module: str, entry_id: int):
        """获取某个记录的所有跨模块引用（出向+入向）。"""
        with closing(self.connect()) as db:
            outgoing = db.execute(
                "SELECT target_module, target_id, ref_type FROM cross_refs "
                "WHERE source_module=? AND source_id=?",
                (module, entry_id),
            ).fetchall()
            incoming = db.execute(
                "SELECT source_module, source_id, ref_type FROM cross_refs "
                "WHERE target_module=? AND target_id=?",
                (module, entry_id),
            ).fetchall()
        result = {"outgoing": [], "incoming": []}
        for tm, tid, rt in outgoing:
            target = self.resolve_ref(tm, tid) if tid else None
            result["outgoing"].append({
                "module": tm, "id": tid, "ref_type": rt,
                "summary": self._summary(tm, target) if target else None,
            })
        for sm, sid, rt in incoming:
            source = self.resolve_ref(sm, sid) if sid else None
            result["incoming"].append({
                "module": sm, "id": sid, "ref_type": rt,
                "summary": self._summary(sm, source) if source else None,
            })
        return result

    @staticmethod
    def _summary(module, row):
        """从记录中提取摘要信息。"""
        title_fields = {
            "bridge_register": "桥梁名称",
            "sensor_deploy": "传感器编号",
            "strain_data": "记录编号",
            "vibration_data": "记录编号",
            "displacement_data": "记录编号",
            "inspection_task": "任务编号",
            "defect_record": "病害编号",
            "repair_plan": "方案编号",
            "load_test": "试验编号",
            "corrosion_monitor": "记录编号",
            "cable_force": "记录编号",
            "temperature_monitor": "记录编号",
            "tendon_monitor": "记录编号",
            "damage_predict": "预测编号",
            "bearing_monitor": "记录编号",
            "wind_monitor": "记录编号",
            "expansion_joint": "记录编号",
            "crack_monitor": "记录编号",
            "ai_model_config": "模型名称",
            "report_generate": "报告编号",
        }
        field = title_fields.get(module) or WORKFLOW_TITLE_FIELDS.get(module)
        if field:
            return f"{row.get(field, '')} ({row.get('status', '')})"
        return f"id={row.get('id')} ({row.get('status', '')})"

    def get_bridge_related(self, bridge_name: str):
        """获取某个桥梁的所有关联业务数据。"""
        modules_to_check = [
            "sensor_deploy", "strain_data", "vibration_data", "displacement_data",
            "inspection_task", "defect_record", "repair_plan", "load_test",
            "corrosion_monitor", "cable_force", "temperature_monitor",
            "tendon_monitor", "damage_predict", "bearing_monitor",
            "wind_monitor", "expansion_joint", "crack_monitor",
            "report_generate",
        ]
        # 模块匹配桥梁名称的字段
        match_fields = {
            "sensor_deploy": ["安装位置", "备注说明"],
            "repair_plan": ["对应病害"],  # 需要二次匹配
        }
        result = {}
        with closing(self.connect()) as db:
            for m_name in modules_to_check:
                rows = self.read(db, m_name)
                fields_to_check = match_fields.get(m_name, ["对应桥梁", "桥梁名称"])
                matches = []
                for row in rows:
                    if any(
                        bridge_name in str(row.get(f, ""))
                        for f in fields_to_check
                    ):
                        matches.append(row)
                if matches:
                    result[m_name] = matches
        # 维修方案需要二次匹配：通过对应病害 -> 病害的对应桥梁
        if "repair_plan" not in result:
            defect_by_bridge = result.get("defect_record", [])
            defect_nos = {d.get("病害编号") for d in defect_by_bridge}
            repair_rows = [
                row for row in store.rows("repair_plan")
                if row.get("对应病害", "") in defect_nos
            ]
            if repair_rows:
                result["repair_plan"] = repair_rows
        return result

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


class WorkflowUnit:
    """单个工作流事务内的读写单元：所有读-判-写与关系边写入共用同一连接。"""

    def __init__(self, db: sqlite3.Connection, store: "Store", owns_connection: bool):
        self.db = db
        self.store = store
        self.owns_connection = owns_connection

    def rows(self, kind: str) -> list[dict]:
        cur = self.db.execute(
            "SELECT doc FROM workflow_docs WHERE kind=? ORDER BY id", (kind,)
        )
        return [json.loads(r[0]) for r in cur.fetchall()]

    def get(self, kind: str, doc_id: int) -> dict | None:
        row = self.db.execute(
            "SELECT doc FROM workflow_docs WHERE kind=? AND id=?",
            (kind, doc_id),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def get_no(self, kind: str, doc_no: str) -> dict | None:
        row = self.db.execute(
            "SELECT doc FROM workflow_docs WHERE kind=? AND doc_no=?",
            (kind, str(doc_no)),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def find(self, kind: str, **filters: Any) -> dict | None:
        for doc in self.rows(kind):
            if all(str(doc.get(k)) == str(v) for k, v in filters.items()):
                return doc
        return None

    def next_global_id(self) -> int:
        row = self.db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM workflow_docs").fetchone()
        return int(row[0])

    def insert(self, doc: dict) -> dict:
        doc = dict(doc)
        doc.setdefault("id", self.next_global_id())
        doc["kind"] = doc.get("kind") or getattr(self, "_kind", "")
        self.db.execute(
            "INSERT INTO workflow_docs (id, kind, doc_no, doc, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                doc["id"], doc["kind"], doc.get("no"),
                json.dumps(doc, ensure_ascii=False),
                doc.get("created_at"), doc.get("updated_at"),
            ),
        )
        return doc

    def update(self, doc: dict) -> dict:
        self.db.execute(
            "UPDATE workflow_docs SET doc_no=?, doc=?, updated_at=? "
            "WHERE id=? AND kind=?",
            (
                doc.get("no"),
                json.dumps(doc, ensure_ascii=False),
                doc.get("updated_at"),
                doc["id"], doc["kind"],
            ),
        )
        return doc

    def add_cross_ref(self, source_module: str, source_id: int,
                      target_module: str, target_id: int, ref_type: str):
        """在当前事务连接内写关系边（INSERT OR IGNORE，天然幂等）。"""
        self.db.execute(
            "INSERT OR IGNORE INTO cross_refs VALUES (?,?,?,?,?)",
            (source_module, source_id, target_module, target_id, ref_type),
        )

    def patch_module_row(self, module: str, entry_id: int, mutate) -> dict | None:
        """在同一事务内读取并改写某个业务模块的一行 JSON 记录。"""
        row = self.db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        if not row:
            return None
        records = json.loads(row[0])
        for item in records:
            if item.get("id") == entry_id:
                mutate(item)
                self.db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
                return item
        return None


store = Store()
