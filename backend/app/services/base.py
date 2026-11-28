"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。"""
from __future__ import annotations

from typing import Any

from app.store import store
from app.weights import parse_weight


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    REF_FIELDS: list[str] = []
    # 需要先校验再落状态的动作（例如交接前先校验重量）。
    POSITIVE_ACTIONS: list[str] = []
    # 以吨计重的字段：登记时把表单字符串转成吨数，动作时再校验一次。
    WEIGHT_FIELDS: list[str] = []

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # 重量字段统一按吨数保存：表单里的“4,500 吨”不能原样存成字符串。
        for field in self.WEIGHT_FIELDS:
            if field in entry:
                entry[field] = parse_weight(entry.get(field))
        # 跨模块引用字段也写入
        for field in self.REF_FIELDS:
            if field in values:
                val = values.get(field)
                if val is not None and val != "":
                    try:
                        entry[field] = int(val)
                    except (ValueError, TypeError):
                        entry[field] = val
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message, _detail = self.run_action_detail(entry_id, action)
        return entry, message

    def run_action_detail(
        self, entry_id: int, action: str,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        """执行动作并附带需要回传的业务明细（如本次确认吨数）。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", {}
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围", {}
        detail: dict[str, Any] = {}
        if action in self.POSITIVE_ACTIONS:
            entry, problem, detail = self.prepare_action(entry, action)
            if problem:
                return None, problem, {}
        entry["status"] = target
        entry["pending"] = target != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        detail = self.complete_action(entry, action, detail)
        return entry, f"{self.ENTITY}已{action}", detail

    def prepare_action(
        self, entry: dict[str, Any], action: str,
    ) -> tuple[dict[str, Any] | None, str | None, dict[str, Any]]:
        """动作前校验与规整；返回 (记录, 错误说明, 回传明细)。子类按业务补强。"""
        return entry, None, {}

    def complete_action(
        self, entry: dict[str, Any], action: str, detail: dict[str, Any],
    ) -> dict[str, Any]:
        """状态落定后的收尾（例如按新状态重签凭证）；返回回传明细。"""
        return detail

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
