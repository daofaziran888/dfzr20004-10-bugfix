import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  OverviewResult,
  PageResult,
  SettlementSummary,
  VerificationResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export async function loadManifestVerification(
  manifestId: number,
): Promise<VerificationResult> {
  const response = await request(`/api/manifest/${manifestId}/verification`)
  if (!response.ok) throw new Error('装卸核验读取失败')
  return await response.json()
}

export async function loadManifestSettlement(
  manifestId: number,
): Promise<SettlementSummary> {
  const response = await request(`/api/settlement/manifest/${manifestId}`)
  if (!response.ok) throw new Error('结算核算读取失败')
  return await response.json()
}

export async function applySettlement(
  manifestId: number,
  requestedWeight?: string,
): Promise<ActionResult> {
  const payload: Record<string, string> = {}
  if (requestedWeight) payload['申请吨数'] = requestedWeight
  const response = await request(`/api/settlement/manifest/${manifestId}/apply`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function recordDischargeWeight(
  dischargeId: number,
  weight: string,
): Promise<ActionResult> {
  const response = await request(`/api/discharge/${dischargeId}/weight`, {
    method: 'POST',
    body: JSON.stringify({ weight }),
  })
  return await response.json()
}
