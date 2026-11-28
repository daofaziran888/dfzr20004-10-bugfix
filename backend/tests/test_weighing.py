"""装卸核验与分批结算：表单计重、待称留核、凭证纳单、跨批次不重复核销。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _manifest(shipped, *, voyage_id: int | None = 1) -> int:
    values = {
        "货物品名": "测试动力煤", "托运重量": shipped,
        "装货港": "重庆朝天门", "卸货港": "武汉阳逻港",
    }
    if voyage_id is not None:
        values["voyage_id"] = voyage_id
    resp = client.post("/api/cargo_manifest", json={"values": values})
    assert resp.status_code == 200 and resp.json()["ok"], resp.text
    return resp.json()["entry"]["id"]


def _discharge(manifest_id: int, weight, *, unit: str = "武汉钢铁集团") -> int:
    resp = client.post("/api/discharge", json={"values": {
        "卸货港口": "武汉阳逻港", "收货单位": unit, "实卸重量": weight,
        "cargo_manifest_id": manifest_id, "voyage_id": 1,
    }})
    assert resp.status_code == 200 and resp.json()["ok"], resp.text
    return resp.json()["entry"]["id"]


def _handover(discharge_id: int) -> dict:
    resp = client.post(f"/api/discharge/{discharge_id}/actions", json={"action": "完成交接"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _verify(manifest_id: int) -> dict:
    resp = client.get(f"/api/manifest/{manifest_id}/verification")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _settlement(manifest_id: int) -> dict:
    resp = client.get(f"/api/settlement/manifest/{manifest_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _apply(manifest_id: int, **payload) -> dict:
    resp = client.post(f"/api/settlement/manifest/{manifest_id}/apply", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── 表单计重 ─────────────────────────────────────────────────────────

def test_form_weight_strings_count_as_tonnes():
    manifest_id = _manifest("100 吨")
    assert client.get(f"/api/cargo_manifest/{manifest_id}").json()["托运重量"] == 100

    discharge_id = _discharge(manifest_id, "60吨")
    assert client.get(f"/api/discharge/{discharge_id}").json()["实卸重量"] == 60

    # 千分位表单写法也按吨计重
    other = _manifest("4,500")
    assert client.get(f"/api/cargo_manifest/{other}").json()["托运重量"] == 4500


def test_numeric_seed_manifest_and_discharge_stay_tonnes():
    """seed 中数值保存的运单/卸货单仍按吨计重，不被换算或归零。"""
    check = client.get("/api/pipeline/manifest/1/delivery-check").json()
    assert check["found"]
    assert check["shipped_weight"] == 4500
    assert check["total_discharged"] == 4495
    assert check["remaining_weight"] == 5
    assert check["weight_match"] is False
    assert check["纳入了交接单"] == [1]

    manifest_id = _manifest(4500)
    discharge_id = _discharge(manifest_id, 4495)
    _handover(discharge_id)
    check = _verify(manifest_id)
    assert check["shipped_weight"] == 4500
    assert check["total_discharged"] == 4495
    assert check["weight_match"] is False


# ── 分批交接与核验 ───────────────────────────────────────────────────

def test_first_handover_60_of_100_reports_remaining_40():
    manifest_id = _manifest("100 吨")
    signed = client.post(
        f"/api/cargo_manifest/{manifest_id}/actions", json={"action": "签收运单"})
    assert signed.json()["ok"]
    assert signed.json()["confirmed_weight"] == 100

    first = _handover(_discharge(manifest_id, "60 吨"))
    assert first["ok"]
    assert first["confirmed_weight"] == 60
    assert first["certificate"]["total_discharged"] == 60

    check = _verify(manifest_id)
    assert check["total_discharged"] == 60
    assert check["remaining_weight"] == 40
    assert check["weight_match"] is False
    # 凭证说明纳入了哪几张已提交交接单
    assert check["纳入了交接单"] == [check["included_discharges"][0]["id"]]
    assert check["certificate"]["included_discharge_ids"] == check["纳入了交接单"]


def test_pending_discharge_is_held_not_signed_as_zero():
    manifest_id = _manifest(100)
    discharge_id = _discharge(manifest_id, "待称")

    blocked = _handover(discharge_id)
    assert blocked["ok"] is False
    assert "缺少可核实" in blocked["message"]
    assert blocked["entry"] is None

    held = client.get(f"/api/discharge/{discharge_id}").json()
    assert held["实卸重量"] is None
    assert held["status"] == "待确认"
    assert held["待称"] is True

    check = _verify(manifest_id)
    assert check["total_discharged"] == 0
    assert check["pending_count"] == 1
    assert check["待核交接单"] == [discharge_id]
    # 缺重量不能等同于有效的 0 吨记录，也不能被当成核平
    assert check["weight_match"] is False


def test_missing_weight_is_not_a_valid_zero():
    manifest_id = _manifest(5)
    discharge_id = _discharge(manifest_id, "待称")
    _handover(discharge_id)
    check = _verify(manifest_id)
    assert check["pending_count"] == 1
    assert check["total_discharged"] == 0
    # 只要还有缺重量的交接，就不能判为核平，也不能把 0 当成实卸结论
    assert check["weight_match"] is False
    assert check["待核交接单"] == [discharge_id]


def test_completing_handover_returns_confirmed_tonnage():
    manifest_id = _manifest(100)
    result = _handover(_discharge(manifest_id, "60 吨"))
    assert result["weight"] == 60
    assert result["confirmed_weight"] == 60


# ── 结算申请 ─────────────────────────────────────────────────────────

def test_settlement_requires_certificate_and_records_unsettled():
    manifest_id = _manifest(100)
    empty = _apply(manifest_id)
    assert empty["ok"]
    assert empty["entry"]["status"] == "待核"
    assert empty["entry"]["可核销吨数"] == 0
    assert "尚未核销" in empty["entry"]["说明"]

    _handover(_discharge(manifest_id, 60))
    first = _apply(manifest_id)
    assert first["ok"]
    assert first["entry"]["status"] == "办理中"
    assert first["entry"]["可核销吨数"] == 60
    assert first["entry"]["凭证编号"].startswith("VCHK-")


def test_same_handover_not_reconciled_twice():
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 100))

    first = _apply(manifest_id)
    second = _apply(manifest_id)
    assert first["entry"]["可核销吨数"] == 100
    assert second["entry"]["可核销吨数"] == 0
    assert second["entry"]["status"] == "待核"
    summary = _settlement(manifest_id)
    assert summary["可核销吨数"] == 0
    assert summary["办理中吨数"] == 100
    assert second["entry"]["说明"].startswith("尚未核销")


def test_in_progress_apply_then_supplement_40():
    """首张签 60 → 申请留在办理中 → 补签 40 → 查办结与可核销/待核吨数。"""
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 60))

    first = _apply(manifest_id)
    first_id = first["entry"]["id"]
    assert first["entry"]["status"] == "办理中"
    assert first["entry"]["可核销吨数"] == 60

    supplement = _handover(_discharge(manifest_id, "40吨"))
    assert supplement["confirmed_weight"] == 40

    check = _verify(manifest_id)
    assert check["total_discharged"] == 100
    assert check["remaining_weight"] == 0
    assert check["weight_match"] is True
    assert len(check["纳入了交接单"]) == 2
    assert check["纳入了交接单"] == [
        line["id"] for line in check["included_discharges"]]

    summary = _settlement(manifest_id)
    assert summary["办理中吨数"] == 60
    assert summary["可核销吨数"] == 40
    assert summary["已核销吨数"] == 0

    second = _apply(manifest_id)
    assert second["entry"]["可核销吨数"] == 40

    closed = client.post(
        f"/api/settlement/{first_id}/actions", json={"action": "确认核销"}).json()
    assert closed["ok"]
    assert closed["confirmed_weight"] == 60

    summary = _settlement(manifest_id)
    assert [item["id"] for item in summary["已办结批次"]] == [first_id]
    assert summary["已核销吨数"] == 60
    assert summary["可核销吨数"] == 0


def test_pending_handover_blocks_match_but_allows_partial_reconcile():
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 60))
    _discharge(manifest_id, "待称")  # 草稿，尚未提交

    first = _apply(manifest_id)
    assert first["entry"]["可核销吨数"] == 60

    pending_id = _discharge(manifest_id, "待称")
    _handover(pending_id)  # 缺重量，留待核

    check = _verify(manifest_id)
    assert check["total_discharged"] == 60
    assert check["pending_count"] == 1
    assert check["weight_match"] is False


def test_reweigh_held_handover_then_complete():
    manifest_id = _manifest(50)
    discharge_id = _discharge(manifest_id, "待称")
    assert _handover(discharge_id)["ok"] is False

    fixed = client.post(
        f"/api/discharge/{discharge_id}/weight", json={"weight": "50吨"})
    assert fixed.json()["ok"]
    assert fixed.json()["entry"]["实卸重量"] == 50

    done = _handover(discharge_id)
    assert done["ok"] and done["confirmed_weight"] == 50
    check = _verify(manifest_id)
    assert check["total_discharged"] == 50
    assert check["weight_match"] is True
    assert check["pending_count"] == 0


def test_certificate_records_included_handovers():
    manifest_id = _manifest(100)
    first = _handover(_discharge(manifest_id, 60, unit="甲单位"))
    second = _handover(_discharge(manifest_id, "40吨", unit="乙单位"))
    for result in (first, second):
        assert result["certificate"]["manifest_id"] == manifest_id

    check = _verify(manifest_id)
    certificate = client.get(
        f"/api/manifest/{manifest_id}/certificate").json()
    assert certificate["凭证编号"] == check["凭证编号"]
    assert certificate["纳入了交接单"] == check["纳入了交接单"]
    assert len(certificate["纳入了交接单"]) == 2
    assert {line["收货单位"] for line in certificate["included_discharges"]} == {"甲单位", "乙单位"}
    # 凭证文本能说明纳入了哪些交接单
    assert "吨" in certificate["纳入说明"]


def test_withdrawn_batch_releases_handover_weight():
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 100))

    first = _apply(manifest_id)
    sid = first["entry"]["id"]
    assert first["entry"]["可核销吨数"] == 100
    assert _apply(manifest_id)["entry"]["可核销吨数"] == 0

    withdrawn = client.post(
        f"/api/settlement/{sid}/actions", json={"action": "撤回记录"}).json()
    assert withdrawn["ok"]
    assert withdrawn["entry"]["status"] == "已撤回"
    assert _settlement(manifest_id)["可核销吨数"] == 100

    again = _apply(manifest_id)
    assert again["entry"]["可核销吨数"] == 100


def test_closed_batch_cannot_be_withdrawn():
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 100))
    sid = _apply(manifest_id)["entry"]["id"]
    assert client.post(
        f"/api/settlement/{sid}/actions", json={"action": "确认核销"}).json()["ok"]
    blocked = client.post(
        f"/api/settlement/{sid}/actions", json={"action": "撤回记录"}).json()
    assert blocked["ok"] is False


def test_generic_settlement_resource_roundtrip():
    """结算申请也能走通用登记/查询/动作/导出接口。"""
    manifest_id = _manifest(100)
    _handover(_discharge(manifest_id, 100))

    created = client.post(
        "/api/settlement", json={"values": {"cargo_manifest_id": manifest_id}})
    assert created.status_code == 200
    body = created.json()
    assert body["ok"], body
    entry_id = body["entry"]["id"]
    assert body["entry"]["可核销吨数"] == 100

    assert client.get(f"/api/settlement/{entry_id}").status_code == 200
    listed = client.get("/api/settlement").json()
    assert any(item["id"] == entry_id for item in listed["items"])
    assert client.get("/api/settlement/export").status_code == 200
