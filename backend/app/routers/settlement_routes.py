"""分批结算路由：凭装卸核验凭证核算可核销吨数，办理核销。

运单级别的核验/结算都挂在 ``/api/settlement/manifest/...`` 下（两段路径），
单条结算申请的读取和动作仍走通用的 ``/api/settlement/{id}`` 资源路由，
避免把 ``/api/settlement/export`` 之类的固定路径抢先匹配掉。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from app.services import settlement, verification

router = APIRouter(prefix="/api/settlement", tags=["分批结算"])


@router.get("/manifest/{manifest_id}")
def manifest_settlement(manifest_id: int) -> dict[str, Any]:
    """运单视角：凭证、可核销吨数、已核销/尚待核吨数与批次清单。"""
    summary = settlement.settlement_summary(manifest_id)
    if not summary.get("found"):
        raise HTTPException(status_code=404, detail=f"运单 {manifest_id} 不存在或已归档")
    return summary


@router.post("/manifest/{manifest_id}/apply")
def apply_settlement(
    manifest_id: int, payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """提交一张分批结算申请：凭装卸核验凭证确认本次可核销吨数。"""
    values = dict(payload)
    values["cargo_manifest_id"] = manifest_id
    entry, problem = settlement.create_settlement(values)
    if problem:
        return {"ok": False, "message": problem, "entry": None}
    return {
        "ok": True,
        "message": f"结算申请 {entry['结算批次']} 已登记：{entry['说明']}",
        "entry": entry,
    }


@router.get("/manifest/{manifest_id}/requests")
def list_settlements(
    manifest_id: int, status: str | None = Query(default=None),
) -> dict[str, Any]:
    items = settlement.list_settlements(manifest_id, status=status)
    return {"items": items, "total": len(items)}


@router.get("/manifest/{manifest_id}/certificate")
def manifest_certificate(manifest_id: int) -> dict[str, Any]:
    """最新的装卸核验凭证。"""
    certificate = verification.issue_certificate(manifest_id)
    if certificate is None:
        raise HTTPException(status_code=404, detail=f"运单 {manifest_id} 不存在或已归档")
    return verification.certificate_view(certificate) or {}
