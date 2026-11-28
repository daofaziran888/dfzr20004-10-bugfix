"""运单装卸核验路由：单据视图与核验凭证入口。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import verification


def _build(prefix: str, tag: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    @router.get("/{manifest_id}/verification")
    def manifest_verification(manifest_id: int) -> dict[str, Any]:
        """运单装卸核验：按关联本票的已提交交接回执计算实卸与余量。"""
        result = verification.verify_manifest(manifest_id)
        if not result.get("found"):
            raise HTTPException(status_code=404, detail=f"运单 {manifest_id} 不存在或已归档")
        return result

    @router.get("/{manifest_id}/certification")
    def manifest_certification(manifest_id: int) -> dict[str, Any]:
        """同上，别名入口。"""
        return manifest_verification(manifest_id)

    @router.get("/{manifest_id}/certificates")
    def manifest_certificates(manifest_id: int) -> dict[str, Any]:
        """本票已签发的全部装卸核验凭证（历史快照）。"""
        items = verification.list_certificates(manifest_id)
        return {"items": items, "total": len(items)}

    @router.get("/{manifest_id}/certificate")
    def manifest_certificate(manifest_id: int) -> dict[str, Any]:
        """最近一次签发的装卸核验凭证。"""
        certificate = verification.issue_certificate(manifest_id)
        if certificate is None:
            raise HTTPException(status_code=404, detail=f"运单 {manifest_id} 不存在或已归档")
        return verification.certificate_view(certificate) or {}

    return router


router = _build("/api/manifest", "装卸核验")
ROUTERS = [router, _build("/api/cargo_manifest", "装卸核验")]
