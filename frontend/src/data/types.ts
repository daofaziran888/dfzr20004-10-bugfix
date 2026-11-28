/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  /** 签收/交接成功时本次确认的吨数 */
  weight?: number | null
  confirmed_weight?: number | null
  certificate?: VerificationCertificate | null
}

/** 装卸核验凭证：固定说明纳入了哪几张已提交交接单。 */
export type VerificationCertificate = {
  id: number
  certificate_id: number
  凭证编号: string
  manifest_id: number
  纳入了交接单: number[]
  included_discharge_ids: number[]
  纳入说明: string
  待核交接单: number[]
  included_discharges: VerificationLine[]
  pending_discharges: VerificationLine[]
  shipped_weight: number | null
  total_discharged: number | null
  remaining_weight: number | null
  pending_count: number
  weight_match: boolean
  签发时间: string
}

export type VerificationLine = {
  discharge_id: number
  实卸重量: number | null
  收货单位: string
  卸货港口: string
  登记编号: string | null
  待核?: boolean
}

/** 运单装卸核验结果（/api/manifest/{id}/verification）。 */
export type VerificationResult = VerificationCertificate & {
  found: boolean
  goods: string
  pending_discharges: VerificationLine[]
  certificate: VerificationCertificate
}

/** 结算申请批次。 */
export type SettlementBatch = {
  id: number
  结算批次: string
  status: string
  凭证编号: string | null
  纳入了交接单: number[]
  可核销吨数: number
  已核销吨数: number
  尚待核吨数: number | null
  待核单数: number
  说明: string
}

export type SettlementSummary = {
  found: boolean
  manifest_id: number
  shipped_weight: number | null
  total_discharged: number | null
  remaining_weight: number | null
  凭证编号: string | null
  纳入了交接单: number[]
  待核交接单: number[]
  可核销吨数: number
  已核销吨数: number
  办理中吨数: number
  尚待核吨数: number | null
  待核单数: number
  待核说明: string
  待结算吨数: number | null
  已办结批次: SettlementBatch[]
  办理中批次: SettlementBatch[]
  batches: SettlementBatch[]
  certificate: VerificationCertificate
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
