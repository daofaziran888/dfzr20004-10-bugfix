"""卸货交接补称路由：给待称/缺重量的交接单补录重量。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services import verification
from app.services.discharge import DischargeService

router = APIRouter(prefix="/api/discharge", tags=["卸货交接"])
service = DischargeService()


@router.post("/{discharge_id}/weight")
def record_weight(
    discharge_id: int, payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """补称：给待核交接单补录吨数，随后可再执行「完成交接」。"""
    raw = payload.get("weight", payload.get("实卸重量"))
    if raw in (None, ""):
        raise HTTPException(status_code=400, detail="请提供 weight 或 实卸重量")
    entry, message = service.record_weight(discharge_id, raw)
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.get("/{discharge_id}/verification")
def discharge_verification(discharge_id: int) -> dict[str, Any]:
    """按交接单找到本票运单的装卸核验结果。"""
    entry = service.get_entry(discharge_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"卸货单 {discharge_id} 不存在或已归档")
    manifest_id = entry.get("cargo_manifest_id")
    if manifest_id in (None, ""):
        raise HTTPException(status_code=404, detail=f"卸货单 {discharge_id} 未关联运单")
    return verification.verify_manifest(int(manifest_id))
