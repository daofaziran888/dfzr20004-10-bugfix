"""货物运单领域服务：关联航次，运单随某航次运输。

运单的托运重量按吨计重：登记弹窗里的“100 吨”会存成 100，
历史数值记录（如 4500、4495）原样按吨保留。

签收运单时回传本次确认的吨数，并附上按关联本票的已提交交接回执
签发的装卸核验凭证，结算申请据此核销。
"""
from __future__ import annotations

from typing import Any

from app.services import verification
from app.services.base import BaseModuleService
from app.store import store
from app.weights import format_weight, parse_weight


class CargoManifestService(BaseModuleService):
    MODULE = "cargo_manifest"
    ENTITY = "运单"
    OPERATION_TERM = "签收运单"
    LIST_FIELDS = ["货物品名", "托运重量", "装货港", "卸货港", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["货物品名", "托运重量", "装货港", "卸货港"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"签收运单": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    POSITIVE_ACTIONS = ["签收运单"]
    WEIGHT_FIELDS = ["托运重量"]

    REF_FIELDS = ["voyage_id"]

    # ── 跨模块读操作 ──

    def get_load_plans(self, manifest_id: int) -> list[dict[str, Any]]:
        """获取该运单的配载方案。"""
        return [r for r in store.rows("load_plan") if r.get("cargo_manifest_id") == manifest_id]

    def get_discharges(self, manifest_id: int) -> list[dict[str, Any]]:
        """获取该运单的卸货记录。"""
        return [r for r in store.rows("discharge") if r.get("cargo_manifest_id") == manifest_id]

    def get_cargo_damages(self, manifest_id: int) -> list[dict[str, Any]]:
        """获取该运单的货损记录。"""
        return [r for r in store.rows("cargo_damage") if r.get("cargo_manifest_id") == manifest_id]

    def get_submitted_discharges(self, manifest_id: int) -> list[dict[str, Any]]:
        """获取该运单已提交（待确认/已确认）的卸货交接单。"""
        return [
            row for row in self.get_discharges(manifest_id)
            if verification.submitted(row)
        ]

    def get_certificates(self, manifest_id: int) -> list[dict[str, Any]]:
        """获取该运单已签发的装卸核验凭证。"""
        return verification.list_certificates(manifest_id)

    # ── 计重与核验 ──

    def prepare_action(
        self, entry: dict[str, Any], action: str,
    ) -> tuple[dict[str, Any] | None, str | None, dict[str, Any]]:
        if action != "签收运单":
            return entry, None, {}

        weight = parse_weight(entry.get("托运重量"))
        if weight is None:
            return entry, (
                f"运单 {entry.get('id')} 的托运重量无法识别"
                f"（当前：{format_weight(entry.get('托运重量'))}），不能签收"
            ), {}
        entry["托运重量"] = weight

        detail: dict[str, Any] = {"weight": weight, "confirmed_weight": weight}
        certificate = verification.issue_certificate(int(entry.get("id", 0)))
        if certificate is not None:
            detail["certificate"] = verification.certificate_view(certificate)
        return entry, None, detail

    def verify(self, manifest_id: int) -> dict[str, Any]:
        """装卸核验：按关联本票的已提交回执计算实卸和余量，并签发凭证。"""
        return verification.verify_manifest(manifest_id)

    def delivery_check(self, manifest_id: int) -> dict[str, Any]:
        """装卸核验凭证视图（含纳入的交接单清单）。"""
        return verification.verify_manifest(manifest_id)
