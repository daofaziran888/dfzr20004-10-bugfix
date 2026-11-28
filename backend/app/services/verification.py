"""装卸核验与凭证：把已提交的卸货交接回执汇总成本票的实卸与余量。

核验口径：

* 只有状态为「待确认」或「已确认」的交接单算已提交，草稿和已撤回不参与；
* 缺少重量的交接单（待称、空值、无法解析）不能按 0 吨计入实卸，
  它会被列进待核清单，凭证也不会因此判为核平；
* 重量一律按吨解析：历史数值记录原样按吨计重，表单里的“4,500 吨”也能识别；
* 每次核验都会签发（或复用）一张装卸核验凭证，凭证固定说明纳入了哪几张
  已提交交接单，后续结算只能凭这张快照核销。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from app.store import store
from app.weights import parse_weight

CERTIFICATE_TABLE = "handover_certificate"

# 已提交的交接状态：待确认（提交确认）和已确认（完成交接）。
SUBMITTED_STATUSES = ("待确认", "已确认")
WITHDRAWN_STATUS = "已撤回"

# 结算占用交接单重量后，这些状态的结算申请不能再被别的批次重复核销。
SETTLEMENT_ACTIVE_STATUSES = ("办理中", "已办结")

_issue_lock = threading.RLock()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(table: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(table)), default=0) + 1


def _number(prefix: str, value: int, width: int = 4) -> str:
    return f"{prefix}-{value:0{width}d}"


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _as_number(value: int | float) -> int | float:
    rounded = round(float(value), 6)
    return int(rounded) if rounded.is_integer() else rounded


def manifest_discharges(manifest_id: int) -> list[dict[str, Any]]:
    """本票运单关联的全部卸货交接单，按登记先后排列。"""
    return [
        row for row in store.rows("discharge")
        if str(row.get("cargo_manifest_id")) == str(manifest_id)
    ]


def submitted(discharge: dict[str, Any]) -> bool:
    return _text(discharge.get("status")) in SUBMITTED_STATUSES


def discharge_weight(discharge: dict[str, Any]) -> int | float | None:
    """交接单的吨数；返回 ``None`` 表示还没有可用的称重结果。"""
    return parse_weight(discharge.get("实卸重量"))


def classify(manifest_id: int) -> dict[str, Any]:
    """把本票交接单分成已提交可用、已提交待称、草稿、已撤回四类。"""
    included: list[tuple[dict[str, Any], int | float]] = []
    missing: list[dict[str, Any]] = []
    drafts: list[dict[str, Any]] = []
    withdrawn: list[dict[str, Any]] = []

    for row in manifest_discharges(manifest_id):
        status = _text(row.get("status"))
        if status == WITHDRAWN_STATUS:
            withdrawn.append(row)
            continue
        if not submitted(row):
            drafts.append(row)
            continue
        weight = discharge_weight(row)
        if weight is None:
            missing.append(row)
            continue
        included.append((row, weight))

    return {
        "included": included,
        "missing": missing,
        "drafts": drafts,
        "withdrawn": withdrawn,
    }


def _line(row: dict[str, Any], weight: int | float) -> dict[str, Any]:
    return {
        "discharge_id": row.get("id"),
        "交接单id": row.get("id"),
        "实卸重量": weight,
        "weight": weight,
        "收货单位": row.get("收货单位", ""),
        "卸货港口": row.get("卸货港口", ""),
        "交接时间": row.get("交接时间", ""),
        "批次号": row.get("批次号", ""),
        "登记编号": row.get("登记编号", ""),
        "status": row.get("status", ""),
    }


def _pending_line(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "discharge_id": row.get("id"),
        "交接单id": row.get("id"),
        "实卸重量": None,
        "weight": None,
        "待核": True,
        "收货单位": row.get("收货单位", ""),
        "卸货港口": row.get("卸货港口", ""),
        "交接时间": row.get("交接时间", ""),
        "登记编号": row.get("登记编号", ""),
        "status": row.get("status", ""),
    }


def _fingerprint(
    included: list[tuple[dict[str, Any], int | float]],
    missing: list[dict[str, Any]],
    shipped: int | float | None = None,
) -> str:
    parts = [f"{row.get('id')}:{weight}" for row, weight in included]
    parts += [f"{row.get('id')}:pending" for row in missing]
    # 托运重量变化也要重签，否则旧凭证的余量会对不上。
    return f"shipped={shipped}|" + "|".join(parts)


def _certificate_view(certificate: dict[str, Any]) -> dict[str, Any]:
    """凭证对外视图：中文业务字段和英文别名都给出，方便页面和接口共用。"""
    return {
        "id": certificate.get("id"),
        "certificate_id": certificate.get("id"),
        "凭证编号": certificate.get("凭证编号"),
        "certificate_no": certificate.get("凭证编号"),
        "manifest_id": certificate.get("manifest_id"),
        "voyage_id": certificate.get("voyage_id"),
        "status": certificate.get("status"),
        "纳入了交接单": list(certificate.get("纳入了交接单", [])),
        "included_discharge_ids": list(certificate.get("纳入了交接单", [])),
        "纳入说明": certificate.get("纳入说明", ""),
        "待核交接单": list(certificate.get("待核交接单", [])),
        "pending_discharge_ids": list(certificate.get("待核交接单", [])),
        "included_discharges": [dict(item) for item in certificate.get("included_discharges", [])],
        "pending_discharges": [dict(item) for item in certificate.get("pending_discharges", [])],
        "shipped_weight": certificate.get("shipped_weight"),
        "托运重量": certificate.get("shipped_weight"),
        "total_discharged": certificate.get("total_discharged"),
        "实卸吨数": certificate.get("total_discharged"),
        "actual_discharged": certificate.get("total_discharged"),
        "delivered_weight": certificate.get("total_discharged"),
        "remaining_weight": certificate.get("remaining_weight"),
        "余量吨数": certificate.get("remaining_weight"),
        "remaining": certificate.get("remaining_weight"),
        "difference": certificate.get("difference"),
        "差额": certificate.get("difference"),
        "pending_weight": certificate.get("pending_weight"),
        "待核吨数": certificate.get("pending_weight"),
        "pending_count": certificate.get("pending_count"),
        "待核单数": certificate.get("pending_count"),
        "weight_match": certificate.get("weight_match"),
        "是否核平": certificate.get("weight_match"),
        "issued_at": certificate.get("issued_at"),
        "签发时间": certificate.get("issued_at"),
    }


def build_certificate(manifest: dict[str, Any]) -> dict[str, Any]:
    """按当前已提交交接单生成一张凭证快照（不落库）。"""
    manifest_id = int(manifest.get("id", 0))
    groups = classify(manifest_id)
    included = groups["included"]
    missing = groups["missing"]
    shipped = parse_weight(manifest.get("托运重量"))
    actual = _as_number(sum(weight for _, weight in included))
    pending_count = len(missing)
    difference = _as_number(shipped - actual) if shipped is not None else None
    remaining = (
        _as_number(max(float(shipped) - float(actual), 0.0))
        if shipped is not None else None
    )
    weight_match = bool(
        shipped is not None
        and pending_count == 0
        and abs(float(actual) - float(shipped)) < 0.01
    )
    included_lines = [_line(row, weight) for row, weight in included]
    pending_lines = [_pending_line(row) for row in missing]
    included_ids = [row.get("id") for row, _ in included]
    pending_ids = [row.get("id") for row in missing]

    if included_ids:
        include_note = "、".join(
            f"{row.get('登记编号') or ('交接单' + str(row.get('id')))}（{weight}吨）"
            for row, weight in included
        )
    else:
        include_note = "本票暂无已提交且已称重的交接单"
    if pending_ids:
        include_note += "；待核：" + "、".join(str(item) for item in pending_ids)

    return {
        "manifest_id": manifest_id,
        "voyage_id": manifest.get("voyage_id"),
        "status": "已签发",
        "fingerprint": _fingerprint(included, missing, shipped),
        "纳入了交接单": included_ids,
        "待核交接单": pending_ids,
        "纳入说明": include_note,
        "included_discharges": included_lines,
        "pending_discharges": pending_lines,
        "shipped_weight": shipped,
        "total_discharged": actual,
        "remaining_weight": remaining,
        "difference": difference,
        # 尚待核吨数 = 托运重量 - 已计入实卸的吨数；待称交接单的重量未定，
        # 不能按 0 吨计入实卸，只能体现在余量和待核单数里。
        "pending_weight": remaining,
        "pending_count": pending_count,
        "weight_match": weight_match,
    }


def issue_certificate(manifest_id: int) -> dict[str, Any] | None:
    """签发或复用本票的装卸核验凭证。

    只要纳入的交接单和重量没有变化，就复用已有凭证；一旦有新的交接单
    提交或重量变化，就签发新的凭证，旧凭证仍按原快照保留。
    """
    manifest = store.find("cargo_manifest", int(manifest_id))
    if manifest is None:
        return None

    with _issue_lock:
        snapshot = build_certificate(manifest)
        for row in reversed(store.rows(CERTIFICATE_TABLE)):
            if (row.get("manifest_id") == snapshot["manifest_id"]
                    and row.get("fingerprint") == snapshot["fingerprint"]):
                return row

        cert_id = _next_id(CERTIFICATE_TABLE)
        certificate = {
            "id": cert_id,
            "凭证编号": _number("VCHK", cert_id),
            **snapshot,
            "签发时间": _now(),
            "issued_at": _now(),
            "pending": False,
            "abnormal": bool(snapshot["pending_count"]) or not snapshot["weight_match"],
        }
        store.rows(CERTIFICATE_TABLE).append(certificate)
        return certificate


def verify_manifest(manifest_id: int) -> dict[str, Any]:
    """运单装卸核验：按关联本票的、已提交的交接回执计算实卸和余量。"""
    manifest = store.find("cargo_manifest", int(manifest_id))
    if manifest is None:
        return {"found": False, "manifest_id": manifest_id}

    certificate = issue_certificate(manifest_id)
    assert certificate is not None
    groups = classify(manifest_id)
    shipped = certificate.get("shipped_weight")
    actual = certificate.get("total_discharged")
    remaining = certificate.get("remaining_weight")
    pending_count = certificate.get("pending_count")
    weight_match = certificate.get("weight_match")
    view = _certificate_view(certificate)

    result = dict(view)
    result.update({
        "found": True,
        "manifest_id": manifest_id,
        "goods": manifest.get("货物品名", "—"),
        "voyage_id": manifest.get("voyage_id"),
        "voyage": _voyage_view(manifest.get("voyage_id")),
        "shipped_weight": shipped,
        "托运重量": shipped,
        "total_discharged": actual,
        "实卸吨数": actual,
        "actual_discharged": actual,
        "delivered_weight": actual,
        "remaining_weight": remaining,
        "余量吨数": remaining,
        "remaining": remaining,
        "difference": certificate.get("difference"),
        "差额": certificate.get("difference"),
        "pending_weight": remaining,
        "待核吨数": remaining,
        "pending_count": pending_count,
        "待核单数": pending_count,
        "weight_match": weight_match,
        "是否核平": weight_match,
        "certificate": view,
        "certificate_id": certificate.get("id"),
        "certificate_no": certificate.get("凭证编号"),
        "凭证编号": certificate.get("凭证编号"),
        "纳入了交接单": list(certificate.get("纳入了交接单", [])),
        "纳入说明": certificate.get("纳入说明", ""),
        "待核交接单": list(certificate.get("待核交接单", [])),
        "included_discharges": [dict(row) for row, _ in groups["included"]],
        "pending_discharges": [dict(row) for row in groups["missing"]],
        "draft_discharges": [dict(row) for row in groups["drafts"]],
        "withdrawn_discharges": [dict(row) for row in groups["withdrawn"]],
        # 兼容原装卸核验接口：discharges 仍返回本票全部交接单。
        "discharges": manifest_discharges(manifest_id),
        "load_plans": [
            row for row in store.rows("load_plan")
            if str(row.get("cargo_manifest_id")) == str(manifest_id)
        ],
    })
    return result


def _voyage_view(voyage_id: Any) -> dict[str, Any] | None:
    if not voyage_id:
        return None
    voyage = store.find("voyage", int(voyage_id))
    if voyage is None:
        return None
    return {"id": voyage.get("id"), "no": voyage.get("航次编号")}


def active_certificate(manifest_id: int) -> dict[str, Any] | None:
    """本票最近一次签发的凭证。"""
    rows = [
        row for row in store.rows(CERTIFICATE_TABLE)
        if str(row.get("manifest_id")) == str(manifest_id)
    ]
    return rows[-1] if rows else None


def get_certificate(certificate_id: int) -> dict[str, Any] | None:
    for row in store.rows(CERTIFICATE_TABLE):
        if int(row.get("id", 0)) == int(certificate_id):
            return row
    return None


def find_certificate(manifest_id: int, reference: Any = None) -> dict[str, Any] | None:
    """按凭证 id 或凭证编号找到本票的凭证；不给引用时取最近一张。"""
    if reference in (None, ""):
        return active_certificate(manifest_id)
    text = _text(reference)
    for row in store.rows(CERTIFICATE_TABLE):
        if str(row.get("manifest_id")) != str(manifest_id):
            continue
        if text in (str(row.get("id")), _text(row.get("凭证编号"))):
            return row
    return None


def certificate_view(certificate: dict[str, Any] | None) -> dict[str, Any] | None:
    return _certificate_view(certificate) if certificate else None


def list_certificates(manifest_id: int | None = None) -> list[dict[str, Any]]:
    rows = list(store.rows(CERTIFICATE_TABLE))
    if manifest_id is not None:
        rows = [row for row in rows if str(row.get("manifest_id")) == str(manifest_id)]
    return [_certificate_view(row) for row in rows]
