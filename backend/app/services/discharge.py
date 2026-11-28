"""卸货交接领域服务：关联运单和航次。

计重约定：

* 实卸重量按吨保存；表单里的“4,500 吨”登记时即转成 4,500；
* 完成交接前先校验重量：待称、缺重量或无法解析的单据不能按 0 吨签收，
  保持原状态留给复核（待核）；
* 成功交接回传本次确认的吨数，并附带关联本票的装卸核验凭证。
"""
from __future__ import annotations

from typing import Any

from app.services import verification
from app.services.base import BaseModuleService
from app.weights import format_weight, parse_weight
from app.store import store


class DischargeService(BaseModuleService):
    MODULE = "discharge"
    ENTITY = "卸货单"
    OPERATION_TERM = "完成交接"
    LIST_FIELDS = ["卸货港口", "收货单位", "实卸重量", "交接时间", "登记编号", "负责人", "生效版本", "备注说明"]
    # 重量可以为空：未过磅的交接先登记、留待核，不能按 0 吨签收。
    REQUIRED_FIELDS = ["卸货港口", "收货单位"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"完成交接": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    POSITIVE_ACTIONS = ["完成交接", "提交确认"]
    WEIGHT_FIELDS = ["实卸重量"]

    REF_FIELDS = ["voyage_id", "cargo_manifest_id"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        # 待称或未填重量的交接单允许先登记，但不能伪装成 0 吨。
        if parse_weight(entry.get("实卸重量")) is None:
            entry["实卸重量"] = None
            entry["待称"] = True
        return entry, missing

    def record_weight(self, entry_id: int, raw_weight: Any) -> tuple[dict[str, Any] | None, str]:
        """补称：给待核交接单补录重量，并重新提交确认。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"卸货单 {entry_id} 不存在或已归档"
        weight = parse_weight(raw_weight)
        if weight is None:
            return None, f"补称重量无法识别：{format_weight(raw_weight)}"
        entry["实卸重量"] = weight
        entry.pop("待称", None)
        entry["status"] = "待确认"
        entry["pending"] = True
        entry["abnormal"] = False
        manifest_id = entry.get("cargo_manifest_id")
        certificate = (
            verification.issue_certificate(int(manifest_id))
            if manifest_id not in (None, "") else None
        )
        message = f"卸货单 {entry_id} 已补称 {weight} 吨，待完成交接"
        if certificate is not None:
            entry["凭证编号"] = certificate.get("凭证编号")
        return entry, message

    def prepare_action(
        self, entry: dict[str, Any], action: str,
    ) -> tuple[dict[str, Any] | None, str | None, dict[str, Any]]:
        if action != "完成交接":
            return entry, None, {}

        raw = entry.get("实卸重量")
        weight = parse_weight(raw)
        if weight is None:
            # 缺重量不能等同于有效的 0 吨记录：动作不生效，单据留待核（待确认）。
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = True
            entry["待称"] = True
            return entry, (
                f"卸货单 {entry.get('id')} 缺少可核实的实卸重量"
                f"（当前：{format_weight(raw)}），不能完成交接，已留待核，请补称后再提交"
            ), {}

        entry["实卸重量"] = weight
        entry.pop("待称", None)
        detail: dict[str, Any] = {"weight": weight, "confirmed_weight": weight}
        return entry, None, detail

    def complete_action(
        self, entry: dict[str, Any], action: str, detail: dict[str, Any],
    ) -> dict[str, Any]:
        """交接状态落定后再按本票已提交交接重签凭证。"""
        if action != "完成交接":
            return detail
        entry.pop("待称", None)
        entry["abnormal"] = False
        manifest_id = entry.get("cargo_manifest_id")
        if manifest_id not in (None, ""):
            certificate = verification.issue_certificate(int(manifest_id))
            if certificate is not None:
                detail["certificate"] = verification.certificate_view(certificate)
                detail["manifest_id"] = int(manifest_id)
        return detail

    def get_manifest(self, discharge_id: int) -> dict[str, Any] | None:
        """卸货单关联的运单。"""
        entry = store.find(self.MODULE, discharge_id)
        if not entry:
            return None
        manifest_id = entry.get("cargo_manifest_id")
        return store.find("cargo_manifest", int(manifest_id)) if manifest_id else None
