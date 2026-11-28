"""分批结算申请领域服务：凭装卸核验凭证确认本次可核销吨数。

规则：

* 结算申请必须先有装卸核验凭证，只认凭证里“纳入了交接单”的已提交交接；
* 同一张交接单的重量只能被一个结算批次核销：已被其他办理中/已办结批次
  占用的交接单不会再次参与可核销吨数；
* 没有可核销重量时，申请仍可登记，但状态记为「待核」，并记明尚未核销；
* 办结后回写已核销吨数；撤回会释放占用的交接单重量。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from app.services import verification
from app.services.base import BaseModuleService
from app.store import store
from app.weights import parse_weight

SETTLEMENT_TABLE = "settlement_request"

STATUS_IN_PROGRESS = "办理中"
STATUS_PENDING = "待核"
STATUS_DONE = "已办结"
STATUS_WITHDRAWN = "已撤回"

CLAIMING_STATUSES = (STATUS_IN_PROGRESS, STATUS_DONE)

ACTION_CLOSE = {"确认核销", "办结", "完成结算", "核销", "办理结算"}
ACTION_WITHDRAW = {"撤回记录", "撤回申请", "撤回结算"}

_lock = threading.RLock()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id() -> int:
    return max((int(row.get("id", 0)) for row in store.rows(SETTLEMENT_TABLE)), default=0) + 1


def _number(value: int) -> str:
    return f"SETL-{value:04d}"


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _as_number(value: float) -> int | float:
    rounded = round(float(value), 6)
    return int(rounded) if rounded.is_integer() else rounded


def _claims(manifest_id: int, *, exclude_id: int | None = None) -> set[Any]:
    """本票已被办理中/已办结批次占用的交接单 id。"""
    claimed: set[Any] = set()
    for row in store.rows(SETTLEMENT_TABLE):
        if str(row.get("cargo_manifest_id")) != str(manifest_id):
            continue
        if row.get("status") not in CLAIMING_STATUSES:
            continue
        if exclude_id is not None and int(row.get("id", 0)) == int(exclude_id):
            continue
        claimed.update(row.get("纳入了交接单", []))
    return claimed


def _available_lines(manifest_id: int, certificate: dict[str, Any]) -> list[dict[str, Any]]:
    """凭证里尚未被其他结算批次占用的交接单行。"""
    claimed = _claims(manifest_id)
    return [
        line for line in certificate.get("included_discharges", [])
        if line.get("discharge_id") not in claimed
    ]


def _settlement_view(row: dict[str, Any]) -> dict[str, Any]:
    view = {
        "id": row.get("id"),
        "settlement_id": row.get("id"),
        "结算批次": row.get("结算批次"),
        "batch_no": row.get("结算批次"),
        "cargo_manifest_id": row.get("cargo_manifest_id"),
        "manifest_id": row.get("cargo_manifest_id"),
        "status": row.get("status"),
        "凭证id": row.get("凭证id"),
        "certificate_id": row.get("凭证id"),
        "凭证编号": row.get("凭证编号"),
        "certificate_no": row.get("凭证编号"),
        "纳入了交接单": list(row.get("纳入了交接单", [])),
        "included_discharge_ids": list(row.get("纳入了交接单", [])),
        "可核销吨数": row.get("可核销吨数", 0),
        "reconcilable_weight": row.get("可核销吨数", 0),
        "requested_weight": row.get("可核销吨数", 0),
        "已核销吨数": row.get("已核销吨数", 0),
        "reconciled_weight": row.get("已核销吨数", 0),
        "尚待核吨数": row.get("尚待核吨数"),
        "pending_weight": row.get("尚待核吨数"),
        "待核单数": row.get("待核单数", 0),
        "pending_count": row.get("待核单数", 0),
        "说明": row.get("说明", ""),
        "note": row.get("说明", ""),
        "备注说明": row.get("备注说明", ""),
        "登记时间": row.get("登记时间", ""),
        "created_at": row.get("登记时间", ""),
        "办结时间": row.get("办结时间"),
        "settled_at": row.get("办结时间"),
        "pending": row.get("pending", False),
        "abnormal": row.get("abnormal", False),
    }
    return view


def list_settlements(
    manifest_id: int, *, status: str | None = None,
) -> list[dict[str, Any]]:
    rows = [
        row for row in store.rows(SETTLEMENT_TABLE)
        if str(row.get("cargo_manifest_id")) == str(manifest_id)
    ]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    return [_settlement_view(row) for row in rows]


def get_settlement(settlement_id: int) -> dict[str, Any] | None:
    row = store.find(SETTLEMENT_TABLE, settlement_id)
    return _settlement_view(row) if row else None


def settlement_summary(manifest_id: int) -> dict[str, Any]:
    """运单视角的结算汇总：可核销、已核销、尚待核和实际办结批次。"""
    manifest = store.find("cargo_manifest", manifest_id)
    if manifest is None:
        return {"found": False, "manifest_id": manifest_id}

    certificate = verification.issue_certificate(manifest_id)
    assert certificate is not None
    batches = list_settlements(manifest_id)
    done_batches = [item for item in batches if item["status"] == STATUS_DONE]
    active_batches = [item for item in batches if item["status"] == STATUS_IN_PROGRESS]
    pending_batches = [item for item in batches if item["status"] == STATUS_PENDING]

    claimed = _claims(manifest_id)
    available = [
        line for line in certificate.get("included_discharges", [])
        if line.get("discharge_id") not in claimed
    ]
    available_weight = _as_number(sum(parse_weight(line.get("weight")) or 0 for line in available))
    done_weight = _as_number(sum(float(item.get("已核销吨数") or 0) for item in done_batches))
    in_progress_weight = _as_number(
        sum(float(item.get("可核销吨数") or 0) for item in active_batches))
    shipped = certificate.get("shipped_weight")
    pending_handovers = int(certificate.get("pending_count") or 0)
    # 尚待核吨数 = 本票尚未卸足/尚未核验的余量（托运重量 - 实卸）。
    # 缺重量的交接单吨数未定，单列待核单数说明，不把它算成有效的 0 吨。
    pending_weight = certificate.get("remaining_weight")
    remaining = (
        _as_number(max(float(shipped) - done_weight, 0.0)) if shipped is not None else None
    )
    unsettled = (
        _as_number(max(float(shipped) - done_weight - in_progress_weight, 0.0))
        if shipped is not None else None
    )
    pending_note = (
        f"另有 {pending_handovers} 张交接单待称待核，吨数未定"
        if pending_handovers else "无待称交接单"
    )

    return {
        "found": True,
        "manifest_id": manifest_id,
        "goods": manifest.get("货物品名", "—"),
        "shipped_weight": shipped,
        "托运重量": shipped,
        "total_discharged": certificate.get("total_discharged"),
        "实卸吨数": certificate.get("total_discharged"),
        "remaining_weight": certificate.get("remaining_weight"),
        "余量吨数": certificate.get("remaining_weight"),
        "certificate_id": certificate.get("id"),
        "凭证编号": certificate.get("凭证编号"),
        "纳入了交接单": list(certificate.get("纳入了交接单", [])),
        "待核交接单": list(certificate.get("待核交接单", [])),
        "可核销吨数": available_weight,
        "reconcilable_weight": available_weight,
        "已核销吨数": done_weight,
        "reconciled_weight": done_weight,
        "办理中吨数": in_progress_weight,
        "in_progress_weight": in_progress_weight,
        "尚待核吨数": pending_weight,
        "pending_weight": pending_weight,
        "待核吨数": pending_weight,
        "待核单数": pending_handovers,
        "pending_count": pending_handovers,
        "待核说明": pending_note,
        "待结算吨数": unsettled,
        "unsettled_weight": unsettled,
        "已办结批次": done_batches,
        "completed_batches": done_batches,
        "办理中批次": active_batches,
        "待核批次": pending_batches,
        "batch_count": len(batches),
        "batches": batches,
        "结算申请": batches,
        "settlements": batches,
        "剩余待结吨数": remaining,
        "certificate": verification.certificate_view(certificate),
    }


def create_settlement(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """登记一张分批结算申请，按凭证确认本次可核销吨数。"""
    manifest_id = values.get("cargo_manifest_id") or values.get("manifest_id")
    if manifest_id in (None, ""):
        return None, "缺少必填字段：cargo_manifest_id"
    try:
        manifest_id = int(manifest_id)
    except (TypeError, ValueError):
        return None, f"运单引用无效：{manifest_id}"
    manifest = store.find("cargo_manifest", manifest_id)
    if manifest is None:
        return None, f"运单 {manifest_id} 不存在或已归档"

    with _lock:
        certificate = verification.issue_certificate(manifest_id)
        assert certificate is not None
        available = _available_lines(manifest_id, certificate)

        requested = values.get("申请吨数") or values.get("requested_weight")
        requested_weight = parse_weight(requested) if requested not in (None, "") else None
        selected: list[dict[str, Any]] = []
        selected_weight = 0.0
        for line in available:
            weight = parse_weight(line.get("weight")) or 0
            if requested_weight is not None and selected and selected_weight + weight > requested_weight:
                break
            selected.append(line)
            selected_weight += float(weight)
            if requested_weight is not None and selected_weight >= requested_weight:
                break

        # 指定吨数但一张交接单都装不下（例如要求少于首张重量）时，按整张交接单计入，
        # 不拆分单张交接单，避免同一重量被两个批次共用。
        if requested_weight is not None and requested_weight > 0 and not selected and available:
            selected = [available[0]]
            selected_weight = float(parse_weight(available[0].get("weight")) or 0)

        weight = _as_number(selected_weight)
        pending_count = int(certificate.get("pending_count") or 0)
        ship_pending = certificate.get("remaining_weight")

        if weight > 0:
            status = STATUS_IN_PROGRESS
            note = f"凭装卸核验凭证 {certificate.get('凭证编号')} 可核销 {weight} 吨"
        else:
            status = STATUS_PENDING
            note = (
                f"尚未核销：装卸核验凭证 {certificate.get('凭证编号')} "
                "没有未被其他批次占用的已提交交接重量"
            )
            if pending_count:
                note += f"，另有 {pending_count} 张交接单待称待核"

        entry_id = _next_id()
        row = {
            "id": entry_id,
            "status": status,
            "pending": status in (STATUS_IN_PROGRESS, STATUS_PENDING),
            "abnormal": status == STATUS_PENDING,
            "cargo_manifest_id": manifest_id,
            "voyage_id": manifest.get("voyage_id"),
            "结算批次": _number(entry_id),
            "凭证id": certificate.get("id"),
            "凭证编号": certificate.get("凭证编号"),
            "纳入了交接单": [line.get("discharge_id") for line in selected],
            "可核销吨数": weight,
            "已核销吨数": 0,
            "尚待核吨数": ship_pending,
            "待核单数": pending_count,
            "说明": note,
            "备注说明": _text(values.get("备注说明")),
            "登记时间": _now(),
            "办结时间": None,
        }
        store.rows(SETTLEMENT_TABLE).append(row)
        return _settlement_view(row), None


def run_settlement_action(
    settlement_id: int, action: str,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    row = store.find(SETTLEMENT_TABLE, settlement_id)
    if row is None:
        return None, f"结算申请 {settlement_id} 不存在或已归档", {}

    if action in ACTION_CLOSE:
        if row.get("status") == STATUS_WITHDRAWN:
            return None, "已撤回的结算申请不能再办结", {}
        weight = float(row.get("可核销吨数") or 0)
        if weight <= 0:
            return None, "本次申请没有可核销吨数，尚未核销，不能办结", {}
        with _lock:
            # 再核对一次：交接单不能被两个批次重复核销。
            others = _claims(int(row.get("cargo_manifest_id") or 0), exclude_id=settlement_id)
            overlap = set(row.get("纳入了交接单", [])) & others
            if overlap:
                return None, (
                    "交接单 " + "、".join(str(item) for item in sorted(overlap))
                    + " 已被其他结算批次核销，不能重复核销"
                ), {}
            row["status"] = STATUS_DONE
            row["pending"] = False
            row["abnormal"] = False
            row["已核销吨数"] = _as_number(weight)
            row["办结时间"] = _now()
            row["说明"] = f"已凭凭证 {row.get('凭证编号')} 核销 {row.get('可核销吨数')} 吨"
        summary = settlement_summary(int(row.get("cargo_manifest_id") or 0))
        return _settlement_view(row), "结算申请已办结", {
            "weight": row.get("可核销吨数"),
            "confirmed_weight": row.get("已核销吨数"),
            "certificate": summary.get("certificate"),
            "settlement": _settlement_view(row),
        }

    if action in ACTION_WITHDRAW:
        if row.get("status") == STATUS_DONE:
            return None, "已办结的结算申请不能撤回；如确需冲正请走红冲流程", {}
        row["status"] = STATUS_WITHDRAWN
        row["pending"] = False
        row["abnormal"] = False
        row["说明"] = "结算申请已撤回，占用的交接单重量已释放"
        return _settlement_view(row), "结算申请已撤回", {"settlement": _settlement_view(row)}

    return None, f"动作「{action}」不属于结算申请可执行范围", {}


class SettlementService(BaseModuleService):
    MODULE = SETTLEMENT_TABLE
    ENTITY = "结算申请"
    LIST_FIELDS = ["结算批次", "可核销吨数", "已核销吨数", "尚待核吨数", "凭证编号", "说明", "备注说明"]
    REQUIRED_FIELDS = ["cargo_manifest_id"]
    STATUS_ORDER = [STATUS_IN_PROGRESS, STATUS_PENDING, STATUS_DONE, STATUS_WITHDRAWN]
    ACTION_RULES = {
        "确认核销": STATUS_DONE,
        "办结": STATUS_DONE,
        "完成结算": STATUS_DONE,
        "核销": STATUS_DONE,
        "办理结算": STATUS_DONE,
        "撤回记录": STATUS_WITHDRAWN,
        "撤回申请": STATUS_WITHDRAWN,
    }
    NEGATIVE_ACTIONS = []
    REF_FIELDS = ["cargo_manifest_id", "voyage_id"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, problem = create_settlement(values)
        if problem:
            # 复用通用登记接口的“缺少必填字段”提示，但把业务原因一并带出。
            if "cargo_manifest_id" in problem:
                return None, [problem]
            return None, [f"cargo_manifest_id（{problem}）"]
        return entry, []

    def run_action_detail(
        self, entry_id: int, action: str,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        return run_settlement_action(entry_id, action)
