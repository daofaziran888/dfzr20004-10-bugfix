<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">
            <template v-if="isWeightField(column)">{{ weightText(row[column]) }}</template>
            <template v-else>{{ row[column] ?? '—' }}</template>
          </td>
          <td>
            {{ row.status }}
            <span v-if="row['待称']" class="tag tag-pending">待称</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'discharge' && row['待称']"
              class="link"
              type="button"
              :data-testid="`weigh-${row.id}`"
              @click="openWeigh(row)"
            >
              补称
            </button>
            <button
              v-if="meta.key === 'cargo_manifest'"
              class="link"
              type="button"
              :data-testid="`verify-${row.id}`"
              @click="showVerification(row)"
            >
              装卸核验
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <!-- 装卸核验 / 结算凭证面板 -->
    <section v-if="verification" class="verify-panel" data-testid="verification-panel">
      <header class="verify-head">
        <div>
          <h3>装卸核验凭证 <span class="mono">{{ verification.凭证编号 }}</span></h3>
          <p class="page-desc">
            运单 {{ verification.manifest_id }} · {{ verification.goods }} ·
            签发 {{ verification.签发时间 }}
          </p>
        </div>
        <button class="btn ghost" type="button" @click="verification = null">关闭</button>
      </header>

      <dl class="verify-grid">
        <div><dt>托运重量</dt><dd>{{ weightText(verification.shipped_weight) }} 吨</dd></div>
        <div><dt>实卸吨数</dt><dd>{{ weightText(verification.total_discharged) }} 吨</dd></div>
        <div><dt>余量吨数</dt><dd>{{ weightText(verification.remaining_weight) }} 吨</dd></div>
        <div>
          <dt>核验结论</dt>
          <dd :class="verification.weight_match ? 'ok' : 'warn'">
            {{ verification.weight_match ? '已核平' : '未核平' }}
          </dd>
        </div>
        <div><dt>待核交接单</dt><dd>{{ verification.pending_count }} 张</dd></div>
      </dl>

      <h4>纳入了哪些已提交交接单（{{ verification.纳入了交接单.length }} 张）</h4>
      <table class="data-table compact">
        <thead>
          <tr><th>交接单</th><th>登记编号</th><th>收货单位</th><th>卸货港口</th><th>实卸重量</th></tr>
        </thead>
        <tbody>
          <tr v-for="line in verification.included_discharges" :key="line.discharge_id">
            <td>{{ line.discharge_id }}</td>
            <td>{{ line.登记编号 ?? '—' }}</td>
            <td>{{ line.收货单位 }}</td>
            <td>{{ line.卸货港口 }}</td>
            <td>{{ weightText(line.实卸重量) }} 吨</td>
          </tr>
          <tr v-if="!verification.included_discharges.length">
            <td colspan="5" class="empty-state">暂无已提交且已称重的交接单</td>
          </tr>
        </tbody>
      </table>
      <p v-if="verification.待核交接单.length" class="pending-note">
        待核交接单 {{ verification.待核交接单.join('、') }} 缺少重量，未按 0 吨计入实卸。
      </p>

      <div v-if="settlement" class="settle-block">
        <h4>分批结算</h4>
        <dl class="verify-grid">
          <div><dt>可核销吨数</dt><dd>{{ weightText(settlement.可核销吨数) }} 吨</dd></div>
          <div><dt>已核销吨数</dt><dd>{{ weightText(settlement.已核销吨数) }} 吨</dd></div>
          <div><dt>办理中吨数</dt><dd>{{ weightText(settlement.办理中吨数) }} 吨</dd></div>
          <div>
            <dt>尚待核吨数</dt>
            <dd>{{ settlement.尚待核吨数 === null ? settlement.待核说明 : `${weightText(settlement.尚待核吨数)} 吨` }}</dd>
          </div>
        </dl>
        <div class="page-actions">
          <input v-model="applyWeight" class="weight-input" placeholder="本次申请吨数（留空按可核销）" />
          <button class="btn primary" type="button" data-testid="apply-settlement" @click="submitSettlement">
            提交结算申请
          </button>
        </div>
        <table class="data-table compact">
          <thead>
            <tr><th>批次</th><th>状态</th><th>凭证</th><th>可核销</th><th>已核销</th><th>尚待核</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="batch in settlement.batches" :key="batch.id">
              <td>{{ batch.结算批次 }}</td>
              <td>{{ batch.status }}</td>
              <td>{{ batch.凭证编号 }}</td>
              <td>{{ weightText(batch.可核销吨数) }}</td>
              <td>{{ weightText(batch.已核销吨数) }}</td>
              <td>{{ batch.尚待核吨数 === null ? '—' : weightText(batch.尚待核吨数) }}</td>
              <td>{{ batch.说明 }}</td>
            </tr>
            <tr v-if="!settlement.batches.length">
              <td colspan="7" class="empty-state">尚未提交结算申请</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>
            {{ field }}
            <em v-if="isWeightField(field)" class="field-hint">（按吨填写，待称可留空）</em>
          </span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="isRequired(field)"
            :inputmode="isWeightField(field) ? 'decimal' : undefined"
            :placeholder="isWeightField(field) ? '例如 100 吨' : undefined"
          />
        </label>
        <!-- 跨模块引用字段输入 -->
        <label v-for="ref in refFields" :key="ref" class="create-field">
          <span>{{ ref }}</span>
          <input v-model="createValues[ref]" :data-testid="`create-${ref}`" :placeholder="`关联${ref}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showWeigh" class="modal-backdrop" data-testid="weigh-modal">
      <form class="modal" @submit.prevent="submitWeigh">
        <h3>补称卸货交接</h3>
        <p class="page-desc">补录吨数后再执行「完成交接」；缺重量的交接不会按 0 吨签收。</p>
        <label class="create-field">
          <span>实卸重量（吨）</span>
          <input v-model="weighValue" data-testid="weigh-input" inputmode="decimal" placeholder="例如 40 吨" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showWeigh = false">取消</button>
          <button class="btn primary" data-testid="submit-weigh" type="submit">确认补称</button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-else-if="noticeMessage" class="notice-text">{{ noticeMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  applySettlement,
  createEntry,
  downloadEntries,
  listEntries,
  loadManifestSettlement,
  loadManifestVerification,
  moduleMeta,
  recordDischargeWeight,
  runAction as applyAction,
} from '@/api/backend-service'
import type {
  EntryRow,
  SettlementSummary,
  VerificationResult,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const noticeMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const verification = ref<VerificationResult | null>(null)
const settlement = ref<SettlementSummary | null>(null)
const applyWeight = ref('')
const showWeigh = ref(false)
const weighValue = ref('')
const weighRow = ref<EntryRow | null>(null)

const WEIGHT_FIELDS: Record<string, string[]> = {
  cargo_manifest: ['托运重量'],
  discharge: ['实卸重量'],
  load_plan: [],
  settlement: ['可核销吨数', '已核销吨数', '尚待核吨数'],
}

// 必填字段：重量在交接/运单里允许留空（待称），其余按模块配置。
const OPTIONAL_WEIGHT_FIELDS = new Set(['实卸重量'])
const REQUIRED_FIELDS: Record<string, string[]> = {
  cargo_manifest: ['货物品名', '托运重量', '装货港', '卸货港'],
  discharge: ['卸货港口', '收货单位'],
}

// 跨模块引用字段（从模块配置读取）
const refFieldMap: Record<string, string[]> = {
  vessel: [],
  crew: ['vessel_id'],
  route: [],
  voyage: ['vessel_id', 'route_id'],
  lock_booking: ['voyage_id'],
  cargo_manifest: ['voyage_id'],
  load_plan: ['voyage_id', 'cargo_manifest_id'],
  fuel_supply: ['vessel_id', 'voyage_id'],
  port_berth: ['vessel_id', 'voyage_id'],
  water_gauge: ['route_id'],
  weather_alert: ['route_id'],
  cargo_damage: ['voyage_id', 'cargo_manifest_id'],
  maintenance: ['vessel_id'],
  toll_fee: ['voyage_id', 'vessel_id'],
  ais_track: ['voyage_id', 'vessel_id'],
  incident_log: ['voyage_id', 'route_id'],
  discharge: ['voyage_id', 'cargo_manifest_id'],
  season_ban: ['route_id'],
}
const refFields = computed(() => refFieldMap[meta.key] ?? [])

function isWeightField(field: string): boolean {
  return (WEIGHT_FIELDS[meta.key] ?? []).includes(field)
}

function isRequired(field: string): boolean {
  if (OPTIONAL_WEIGHT_FIELDS.has(field)) return false
  return (REQUIRED_FIELDS[meta.key] ?? []).includes(field)
}

function weightText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '待称'
  return String(value)
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  noticeMessage.value = ''
  showCreate.value = true
}

function openWeigh(row: EntryRow) {
  weighRow.value = row
  weighValue.value = ''
  showWeigh.value = true
}

async function submitWeigh() {
  if (!weighRow.value) return
  errorMessage.value = ''
  try {
    const result = await recordDischargeWeight(Number(weighRow.value.id), weighValue.value)
    if (!result.ok) throw new Error(result.message)
    showWeigh.value = false
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补称失败'
  }
}

async function showVerification(row: EntryRow) {
  errorMessage.value = ''
  try {
    verification.value = await loadManifestVerification(Number(row.id))
    settlement.value = await loadManifestSettlement(Number(row.id))
    applyWeight.value = ''
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '装卸核验读取失败'
  }
}

async function submitSettlement() {
  if (!verification.value) return
  errorMessage.value = ''
  try {
    const result = await applySettlement(verification.value.manifest_id, applyWeight.value)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    settlement.value = await loadManifestSettlement(verification.value.manifest_id)
    verification.value = await loadManifestVerification(verification.value.manifest_id)
    applyWeight.value = ''
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '结算申请失败'
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    if (result.confirmed_weight !== undefined && result.confirmed_weight !== null) {
      noticeMessage.value = `${result.message}：本次确认 ${result.confirmed_weight} 吨`
    }
    if (meta.key === 'cargo_manifest' && verification.value
        && verification.value.manifest_id === Number(row.id)) {
      verification.value = await loadManifestVerification(Number(row.id))
      settlement.value = await loadManifestSettlement(Number(row.id))
    }
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
    await reload()
  }
}

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.verify-panel {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
}
.verify-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.verify-head h3 { margin: 0; }
.verify-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin: 12px 0;
}
.verify-grid dt { font-size: 12px; color: var(--muted); }
.verify-grid dd { margin: 2px 0 0; font-size: 16px; font-weight: 600; }
.verify-grid dd.ok { color: #15803d; }
.verify-grid dd.warn { color: #b45309; }
.data-table.compact th,
.data-table.compact td { padding: 6px 8px; font-size: 12px; }
.pending-note { color: #b45309; font-size: 13px; }
.settle-block { margin-top: 16px; border-top: 1px solid var(--border); padding-top: 12px; }
.weight-input {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 6px 10px;
  min-width: 220px;
}
.tag { font-size: 11px; padding: 1px 6px; border-radius: 999px; margin-left: 4px; }
.tag-pending { background: #fef3c7; color: #92400e; }
.mono { font-family: monospace; }
.field-hint { color: var(--muted); font-style: normal; font-weight: normal; }
.notice-text { color: #15803d; }
</style>
