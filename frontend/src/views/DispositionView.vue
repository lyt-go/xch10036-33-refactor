<template>
  <section class="page" data-testid="disposition-page">
    <header class="page-head">
      <div>
        <h2>维修待处理清单</h2>
        <p class="page-desc">
          荷载试验标记异常时，沿既有规则先绑定同一桥梁的既有维修方案，没有方案时保留同桥病害边；
          受理即冻结当时的处置依据与具体关系。旧页面重投按原凭据幂等回放，后登记的方案不会顶替本次办理对象。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/surveys" data-testid="go-surveys">现场勘察处置</RouterLink>
        <button class="btn" type="button" data-testid="refresh-list" @click="reload">刷新清单</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">处置单总数</span><strong class="stat-value">{{ stats.total }}</strong></article>
      <article class="stat-card"><span class="stat-label">已受理待取件</span><strong class="stat-value">{{ stats.accepted }}</strong></article>
      <article class="stat-card"><span class="stat-label">已取件</span><strong class="stat-value">{{ stats.claimed }}</strong></article>
      <article class="stat-card"><span class="stat-label">审批通过</span><strong class="stat-value">{{ stats.approved }}</strong></article>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>关键词（凭据/试验/关系编号/桥梁）</span>
        <input v-model="filters.keyword" data-testid="disp-filter-keyword" placeholder="如 DISP-0001 / LOAD-003 / DEFE-004" />
      </label>
      <label class="filter-item">
        <span>状态</span>
        <select v-model="filters.status" data-testid="disp-filter-status">
          <option value="">全部状态</option>
          <option v-for="s in statusOptions" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <label class="filter-item">
        <span>关系类型</span>
        <select v-model="filters.target_kind" data-testid="disp-filter-kind">
          <option value="">全部关系</option>
          <option value="repair_plan">维修方案</option>
          <option value="defect_record">病害边</option>
        </select>
      </label>
      <button class="btn primary" type="submit" data-testid="disp-query">查询</button>
      <button class="btn ghost" type="button" data-testid="disp-reset" @click="resetFilters">重置</button>
    </form>

    <div class="table-scroll">
      <table class="data-table" data-testid="disposition-table">
        <thead>
          <tr>
            <th>处置凭据</th><th>荷载试验</th><th>对应桥梁</th><th>关系类型</th>
            <th>已建立的具体关系（现有格式）</th><th>状态</th><th>承办人</th>
            <th>重投</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.id" :data-testid="`disp-row-${row.id}`">
            <td><strong>{{ row.credential }}</strong></td>
            <td>{{ row.source_no }}</td>
            <td>{{ row.bridge }}</td>
            <td>
              <span class="badge" :class="row.target_kind === 'repair_plan' ? 'badge-plan' : 'badge-defect'">
                {{ row.target_kind === 'repair_plan' ? '维修方案' : row.target_kind === 'defect_record' ? '病害边' : '无目标' }}
              </span>
            </td>
            <td>{{ row.relationship?.summary || '—' }}</td>
            <td>{{ row.status }}</td>
            <td>{{ row.handler || '—' }}</td>
            <td>{{ row.resubmit_count ?? 0 }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`disp-detail-${row.id}`" @click="openDetail(row)">
                {{ activeId === row.id ? '收起依据' : '查看处置依据' }}
              </button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="9" class="empty-state">暂无处置单；在荷载试验模块对异常结果执行「标记异常」后会自动受理到本清单。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 处置依据与关系详情 -->
    <div v-if="detail" class="detail-panel" data-testid="disposition-detail">
      <div class="detail-head">
        <h3>处置依据与关系详情 · {{ detail.credential }}</h3>
        <span class="badge" :class="statusBadge(detail.status)">{{ detail.status }}</span>
        <button class="btn ghost" type="button" @click="closeDetail">关闭</button>
      </div>

      <p v-if="actionMessage" class="action-message" :class="actionOk ? 'ok' : 'err'" data-testid="disp-action-message">
        {{ actionMessage }}
      </p>

      <div class="detail-grid">
        <section class="detail-card" data-testid="basis-card">
          <h4>① 受理时冻结的荷载结果依据</h4>
          <dl class="kv">
            <template v-for="(value, key) in detail.basis.frozen_result" :key="key">
              <dt>{{ key }}</dt><dd>{{ value || '—' }}</dd>
            </template>
          </dl>
          <div class="detail-actions">
            <button class="btn" type="button" data-testid="load-cross-refs" @click="loadSourceRefs">
              打开荷载试验关联链（/api/cross/refs）
            </button>
            <RouterLink class="link" :to="`/load_test`">回到荷载试验模块</RouterLink>
          </div>
          <div v-if="sourceRefs" class="ref-box" data-testid="source-refs">
            <p class="ref-title">出向关联（{{ sourceRefs.total_outgoing }}）</p>
            <ul>
              <li v-for="ref in sourceRefs.refs.outgoing" :key="`${ref.module}-${ref.id}-${ref.ref_type}`">
                <span class="cross-type">{{ ref.ref_type }}</span>
                <span class="cross-module">{{ ref.module }}</span>
                <span>{{ ref.summary || `#${ref.id}` }}</span>
              </li>
            </ul>
          </div>
        </section>

        <section class="detail-card" data-testid="relation-card">
          <h4>② 本次已建立的实际办理关系</h4>
          <div class="relation-line">
            <span class="badge" :class="detail.relationship.module === 'repair_plan' ? 'badge-plan' : 'badge-defect'">
              {{ detail.relationship.module === 'repair_plan' ? '维修方案' : '病害记录' }}
            </span>
            <strong>{{ detail.relationship.summary || '无关系目标' }}</strong>
            <span class="muted">边类型：{{ detail.relationship.ref_type || '—' }}</span>
          </div>
          <dl class="kv" v-if="snapshotEntries(detail.relationship.frozen_snapshot).length">
            <template v-for="([key, value]) in snapshotEntries(detail.relationship.frozen_snapshot)" :key="key">
              <dt>{{ key }}</dt><dd>{{ String(value ?? '—') }}</dd>
            </template>
          </dl>
          <p class="muted small">该关系在受理时冻结；之后新登记的同桥方案不会改写本单办理对象。</p>

          <h5>凭原处置凭据取件（维修承办人）</h5>
          <div class="inline-form">
            <input v-model="claimHandler" data-testid="claim-handler" placeholder="承办人姓名，如：甲" />
            <button class="btn primary" type="button" data-testid="claim-button" :disabled="claiming" @click="doClaim">
              {{ claiming ? '取件中…' : '凭凭据取件' }}
            </button>
          </div>
          <p v-if="detail.case.handler" class="muted small">当前承办人：{{ detail.case.handler }}（{{ detail.case.handler_claimed_at || '' }}）</p>

          <h5>审批人核对关系后审批</h5>
          <div class="inline-form">
            <input v-model="approverName" data-testid="approver-name" placeholder="审批人姓名" />
            <select v-model="approveDecision" data-testid="approve-decision">
              <option value="通过">通过</option>
              <option value="驳回">驳回</option>
            </select>
            <button class="btn" type="button" data-testid="approve-button" :disabled="approving" @click="doApprove">
              {{ approving ? '提交中…' : '提交审批' }}
            </button>
          </div>
        </section>
      </div>

      <section class="detail-card" data-testid="plans-card">
        <h4>③ 同桥维修方案核对（新登记但未绑定本单的方案在此可见且不会顶替）</h4>
        <div class="table-scroll">
          <table class="data-table compact">
            <thead>
              <tr><th>方案编号</th><th>维修工艺</th><th>编制人</th><th>方案状态</th><th>是否本单目标</th><th>已绑定处置单</th></tr>
            </thead>
            <tbody>
              <tr v-for="plan in detail.same_bridge_repair_plans" :key="String(plan.id)">
                <td>{{ plan['方案编号'] }}</td>
                <td>{{ plan['维修工艺'] }}</td>
                <td>{{ plan['编制人'] }}</td>
                <td>{{ plan['status'] || plan['方案状态'] }}</td>
                <td>
                  <span class="badge" :class="plan.is_case_target ? 'badge-plan' : 'badge-muted'">
                    {{ plan.is_case_target ? '是（本次实际办理）' : '否（未绑定）' }}
                  </span>
                </td>
                <td>{{ (plan.bound_case_nos || []).join('、') || '—' }}</td>
              </tr>
              <tr v-if="!detail.same_bridge_repair_plans.length">
                <td colspan="6" class="empty-state">该桥暂无维修方案</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <div class="detail-grid">
        <section class="detail-card">
          <h4>④ 关联现场勘察单</h4>
          <ul v-if="detail.survey_orders.length" class="plain-list">
            <li v-for="order in detail.survey_orders" :key="order.order_no">
              <RouterLink class="link" :to="`/surveys?order=${order.order_no}`" data-testid="link-survey-order">
                {{ order.order_no }}
              </RouterLink>
              <span class="muted">{{ order.location }} → {{ order.corrected_location || '未更正' }}</span>
              <span class="badge">{{ order.status }}</span>
              <span class="muted">承办：{{ order.assignee || order.booked_by }}</span>
            </li>
          </ul>
          <p v-else class="muted small">尚未预约现场勘察，可前往「现场勘察处置」用本凭据预约。</p>
          <RouterLink class="btn" to="/surveys" data-testid="goto-survey-from-detail">前往勘察处置</RouterLink>
        </section>

        <section class="detail-card">
          <h4>⑤ 受理与重投事件链</h4>
          <ul class="timeline">
            <li v-for="(event, idx) in detail.events" :key="idx">
              <span class="event-at">{{ event.at }}</span>
              <span class="event-type">{{ event.type }}</span>
              <span>{{ event.actor ? `${event.actor}：` : '' }}{{ event.detail }}</span>
            </li>
          </ul>
        </section>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条处置单</span>
      <span v-if="errorMessage" class="error-text" data-testid="disp-error">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { fetchCrossRefs } from '@/api/backend-service'
import {
  approveDisposition,
  claimDisposition,
  fetchDisposition,
  listDispositions,
  type DispositionDetail,
  type DispositionListItem,
} from '@/api/dispatch-service'

const route = useRoute()

const rows = ref<DispositionListItem[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<{ keyword: string; status: string; target_kind: string }>({
  keyword: '', status: '', target_kind: '',
})
const statusOptions = ['已受理', '已取件', '审批通过', '审批驳回', '已办结']

const activeId = ref<number | null>(null)
const detail = ref<DispositionDetail | null>(null)
const sourceRefs = ref<Awaited<ReturnType<typeof fetchCrossRefs>> | null>(null)
const claimHandler = ref('')
const approverName = ref('')
const approveDecision = ref('通过')
const claiming = ref(false)
const approving = ref(false)
const actionMessage = ref('')
const actionOk = ref(true)

const stats = computed(() => ({
  total: total.value,
  accepted: rows.value.filter((r) => r.status === '已受理').length,
  claimed: rows.value.filter((r) => r.status === '已取件').length,
  approved: rows.value.filter((r) => r.status === '审批通过').length,
}))

function statusBadge(status: string): string {
  if (status === '审批通过') return 'badge-plan'
  if (status === '已取件') return 'badge-claimed'
  if (status.includes('驳回')) return 'badge-err'
  return 'badge-muted'
}

function snapshotEntries(snapshot?: Record<string, unknown> | null): Array<[string, unknown]> {
  if (!snapshot) return []
  const allow = ['方案编号', '对应病害', '维修工艺', '编制人', '方案状态', '病害编号', '病害类型',
    '严重等级', '发现位置', '对应桥梁', 'status']
  return Object.entries(snapshot).filter(([key]) => allow.includes(key))
}

async function reload() {
  errorMessage.value = ''
  try {
    const result = await listDispositions({
      keyword: filters.value.keyword,
      status: filters.value.status,
      target_kind: filters.value.target_kind,
      page: 1,
      size: 200,
    })
    rows.value = result.items
    total.value = result.total
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : '处置清单读取失败'
  }
}

function resetFilters() {
  filters.value = { keyword: '', status: '', target_kind: '' }
  void reload()
}

async function openDetail(row: DispositionListItem) {
  if (activeId.value === row.id) {
    closeDetail()
    return
  }
  activeId.value = row.id
  detail.value = null
  sourceRefs.value = null
  actionMessage.value = ''
  claimHandler.value = row.handler || ''
  try {
    detail.value = await fetchDisposition(row.credential)
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : '处置依据加载失败'
  }
}

function closeDetail() {
  activeId.value = null
  detail.value = null
  sourceRefs.value = null
  actionMessage.value = ''
}

async function loadSourceRefs() {
  if (!detail.value) return
  try {
    sourceRefs.value = await fetchCrossRefs('load_test', detail.value.case.source_id)
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : '关联链加载失败'
  }
}

async function doClaim() {
  if (!detail.value) return
  claiming.value = true
  actionMessage.value = ''
  try {
    const result = await claimDisposition(detail.value.credential, claimHandler.value)
    actionOk.value = result.ok
    actionMessage.value = result.message
    if (result.ok) {
      detail.value = await fetchDisposition(detail.value.credential)
      await reload()
    }
  } catch (e) {
    actionOk.value = false
    actionMessage.value = e instanceof Error ? e.message : '取件失败'
  } finally {
    claiming.value = false
  }
}

async function doApprove() {
  if (!detail.value) return
  approving.value = true
  actionMessage.value = ''
  try {
    const result = await approveDisposition(
      detail.value.case.case_no, approverName.value, approveDecision.value)
    actionOk.value = result.ok
    actionMessage.value = result.message
    if (result.ok) {
      detail.value = await fetchDisposition(detail.value.credential)
      await reload()
    }
  } catch (e) {
    actionOk.value = false
    actionMessage.value = e instanceof Error ? e.message : '审批失败'
  } finally {
    approving.value = false
  }
}

onMounted(async () => {
  await reload()
  const credential = route.query.credential
  const caseId = route.query.caseId
  const ref = typeof credential === 'string' && credential ? credential
    : typeof caseId === 'string' && caseId ? caseId : ''
  if (ref) {
    const target = rows.value.find((r) => r.credential === ref || String(r.id) === ref)
    if (target) await openDetail(target)
    else {
      try {
        const d = await fetchDisposition(ref)
        detail.value = d
        activeId.value = d.case.id
        claimHandler.value = d.case.handler || ''
      } catch {
        /* 忽略来自外部链接的无效凭据 */
      }
    }
  }
})
</script>

<style scoped>
.page-actions { display: flex; gap: 8px; }
.badge { display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.badge-plan { background: #dbeafe; color: #1d4ed8; }
.badge-defect { background: #fef3c7; color: #92400e; }
.badge-claimed { background: #dcfce7; color: #15803d; }
.badge-muted { background: #f1f5f9; color: #475569; }
.badge-err { background: #fee2e2; color: #b42318; }
.muted { color: var(--muted); font-size: 12px; }
.small { font-size: 12px; }
.detail-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin: 16px 0; }
.detail-head { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.detail-head h3 { margin: 0; font-size: 16px; flex: 1; }
.action-message { padding: 8px 12px; border-radius: 6px; font-size: 13px; margin: 0 0 12px; }
.action-message.ok { background: #f0fdf4; color: #15803d; border: 1px solid #bbf7d0; }
.action-message.err { background: #fef2f2; color: #b42318; border: 1px solid #fecaca; }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.detail-card { border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; background: #fbfdff; margin-bottom: 12px; }
.detail-card h4 { margin: 0 0 8px; font-size: 14px; color: #1e293b; }
.detail-card h5 { margin: 12px 0 6px; font-size: 13px; color: #334155; }
.kv { display: grid; grid-template-columns: 130px 1fr; gap: 4px 10px; margin: 0; }
.kv dt { color: var(--muted); font-size: 12px; }
.kv dd { margin: 0; font-size: 13px; word-break: break-all; }
.detail-actions { display: flex; align-items: center; gap: 12px; margin-top: 10px; }
.inline-form { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0; }
.inline-form input, .inline-form select { border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; font-size: 13px; min-width: 160px; }
.ref-box { margin-top: 10px; background: #f8fafc; border-radius: 6px; padding: 8px 10px; }
.ref-title { margin: 0 0 6px; font-size: 12px; color: var(--muted); }
.ref-box ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.ref-box li { font-size: 12px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.cross-type { font-size: 11px; padding: 1px 6px; background: rgba(0,0,0,0.06); border-radius: 3px; }
.cross-module { font-weight: 600; }
.relation-line { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.table-scroll { overflow-x: auto; }
.data-table.compact th, .data-table.compact td { padding: 6px 8px; font-size: 12px; }
.plain-list { list-style: none; margin: 0 0 10px; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.plain-list li { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; max-height: 260px; overflow-y: auto; }
.timeline li { font-size: 12px; border-left: 3px solid #bfdbfe; padding: 4px 8px; background: #f8fafc; border-radius: 4px; }
.event-at { color: var(--muted); margin-right: 8px; font-family: monospace; }
.event-type { display: inline-block; font-size: 11px; background: #e0e7ff; color: #3730a3; border-radius: 3px; padding: 0 6px; margin-right: 8px; }
@media (max-width: 1100px) { .detail-grid { grid-template-columns: 1fr; } }
</style>
