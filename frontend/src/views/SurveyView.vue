<template>
  <section class="page" data-testid="survey-page">
    <header class="page-head">
      <div>
        <h2>现场勘察处置</h2>
        <p class="page-desc">
          维修承办人凭原病害凭据预约勘察；病害位置在同一支座内更正后，主管可批准原勘察单补勘新点位，
          也可给新方案承办人授予同等资格。同一勘察点位只允许一人有效提交：开勘冲突由槽位抢占裁决，
          获准方填写实地勘察并回交修正位置，另一方按冲突详情查清承接去向；重复提交只回一份有效勘察。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/dispositions" data-testid="go-dispositions">维修待处理清单</RouterLink>
        <button class="btn" type="button" data-testid="survey-refresh" @click="reloadAll">刷新</button>
      </div>
    </header>

    <p v-if="banner.message" class="banner" :class="banner.ok ? 'ok' : 'err'" data-testid="survey-banner">
      {{ banner.message }}
      <span v-if="banner.forward_to" class="forward">
        承接去向：{{ banner.forward_to.person }} / {{ banner.forward_to.order_no }}
        （<button class="link" type="button" @click="openOrder(banner.forward_to.order_no)">查看勘察单</button>）
      </span>
    </p>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">勘察单</span><strong class="stat-value">{{ orders.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">勘察中</span><strong class="stat-value">{{ countStatus('勘察中') }}</strong></article>
      <article class="stat-card"><span class="stat-label">已提交有效勘察</span><strong class="stat-value">{{ countStatus('已提交') }}</strong></article>
      <article class="stat-card"><span class="stat-label">冲突</span><strong class="stat-value">{{ conflicts.length }}</strong></article>
    </div>

    <div class="layout">
      <div class="main-col">
        <section class="panel" data-testid="survey-orders-panel">
          <h3>勘察单列表</h3>
          <div class="filter-bar">
            <label class="filter-item"><span>按承办/获准人筛选</span>
              <input v-model="personFilter" data-testid="survey-person-filter" placeholder="如：甲 / 乙" />
            </label>
            <button class="btn primary" type="button" data-testid="survey-query" @click="loadOrders">查询</button>
          </div>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr><th>勘察单</th><th>入口/凭据</th><th>桥梁·支座</th><th>预约点位 → 更正点位</th>
                  <th>预约人</th><th>获准人</th><th>状态</th><th>去向/报告</th><th>操作</th></tr>
              </thead>
              <tbody>
                <tr v-for="order in filteredOrders" :key="order.order_no" :data-testid="`survey-row-${order.order_no}`">
                  <td><strong>{{ order.order_no }}</strong></td>
                  <td>{{ order.channel === 'new_plan' ? `新方案 ${order.repair_plan_no || ''}` : (order.case_no || '病害凭据') }}</td>
                  <td>{{ order.bridge }}<br /><span class="muted">{{ order.support_no || '—' }}</span></td>
                  <td>{{ order.location }}<br />→ {{ order.corrected_location || '未更正' }}</td>
                  <td>{{ order.booked_by }}</td>
                  <td>{{ order.assignee || '—' }}</td>
                  <td><span class="badge" :class="orderStatusClass(order.status)">{{ order.status }}</span></td>
                  <td>
                    <span v-if="order.forward_to" class="warn">→ {{ order.forward_to.order_no }}（{{ order.forward_to.person }}）</span>
                    <span v-else-if="order.survey_report_no" class="ok-text">{{ order.survey_report_no }}</span>
                    <span v-else>—</span>
                  </td>
                  <td class="row-actions">
                    <button class="link" type="button" :data-testid="`survey-detail-${order.order_no}`" @click="openOrder(order.order_no)">详情/办理</button>
                  </td>
                </tr>
                <tr v-if="!filteredOrders.length"><td colspan="9" class="empty-state">暂无勘察单，请在右侧发起预约或从新方案请求开勘。</td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-if="selected" class="panel" data-testid="survey-detail-panel">
          <div class="detail-head">
            <h3>勘察单 {{ selected.order_no }}</h3>
            <span class="badge" :class="orderStatusClass(selected.status)">{{ selected.status }}</span>
            <button class="btn ghost" type="button" @click="selected = null">关闭</button>
          </div>

          <dl class="kv">
            <dt>关联处置凭据</dt><dd>{{ selected.credential || selected.case_no || '—' }}</dd>
            <dt>来源入口</dt><dd>{{ channelLabel(selected.channel) }}</dd>
            <dt>病害</dt><dd>{{ selected.defect_no }}（{{ selected.defect_location_at_booking || '' }}）</dd>
            <dt>新方案</dt><dd>{{ selected.repair_plan?.no || '—' }}</dd>
            <dt>补勘授权</dt>
            <dd v-if="selected.supplement">{{ selected.supplement.approved_by }} 批准 {{ selected.supplement.person }} 补勘「{{ selected.supplement.location }}」（{{ selected.supplement.at }}）</dd>
            <dd v-else>—</dd>
            <dt>勘察资格</dt><dd>{{ (selected.qualification_nos || []).join('、') || '—' }}</dd>
            <dt>到场确认</dt><dd>{{ selected.arrival_confirmed ? `已到场（${selected.arrived_at || ''}）` : '尚未提交到场确认' }}</dd>
          </dl>

          <div v-if="selected.conflict" class="conflict-box" data-testid="survey-conflict-box">
            <h4>冲突 {{ selected.conflict.conflict_no }}（{{ selected.conflict.status }}）</h4>
            <p>点位：{{ selected.conflict.bridge }} / {{ selected.conflict.support_no }} / {{ selected.conflict.location }}</p>
            <ul>
              <li v-for="attempt in selected.conflict.attempts" :key="`${attempt.order_no}-${attempt.person}`">
                {{ attempt.at }} · {{ attempt.person }} · {{ attempt.order_no }} · {{ attempt.channel || '' }}
                → <strong :class="attempt.result === 'won' ? 'ok-text' : 'warn'">{{ attempt.result === 'won' ? '获准' : '未获准' }}</strong>
              </li>
            </ul>
            <p>承接去向：<strong>{{ selected.conflict.winner_person }}</strong> 的
              <button class="link" type="button" @click="openOrder(selected.conflict!.winner_order_no)">{{ selected.conflict.winner_order_no }}</button>
            </p>
          </div>

          <div v-if="selected.survey_report" class="report-box" data-testid="survey-report-box">
            <h4>有效勘察报告 {{ selected.survey_report.report_no }}</h4>
            <p>勘察人：{{ selected.survey_report.person }}；回交修正位置：<strong>{{ selected.survey_report.location_returned }}</strong></p>
            <p>实地记录：{{ selected.survey_report.content }}</p>
            <p class="muted">提交时间：{{ selected.survey_report.submitted_at }}</p>
          </div>

          <div class="action-grid">
            <div class="action-card">
              <h5>到场确认</h5>
              <div class="inline-form">
                <input v-model="arrivePerson" data-testid="arrive-person" placeholder="到场人" />
                <button class="btn" type="button" data-testid="arrive-button" @click="doArrive">提交到场确认</button>
              </div>
            </div>
            <div class="action-card">
              <h5>开勘 / 原单补勘抢占（唯一槽位）</h5>
              <div class="inline-form">
                <input v-model="claimPerson" data-testid="claim-person" placeholder="勘察人，如：甲" />
                <button class="btn primary" type="button" data-testid="claim-button" @click="doClaim">请求开勘</button>
              </div>
            </div>
            <div class="action-card wide">
              <h5>填写实地勘察并回交修正位置（仅获准人；重复提交只回同一份）</h5>
              <textarea v-model="submitContent" rows="3" data-testid="submit-content" placeholder="实地勘察记录，如：核查东侧四号点，支座状态正常，实测位移3mm"></textarea>
              <div class="inline-form">
                <input v-model="submitLocation" data-testid="submit-location" placeholder="回交位置，如：东侧四号点" />
                <input v-model="submitPerson" data-testid="submit-person" placeholder="提交人" />
                <button class="btn primary" type="button" data-testid="submit-button" @click="doSubmit">提交勘察</button>
              </div>
            </div>
          </div>

          <h4>办理事件</h4>
          <ul class="timeline">
            <li v-for="(event, idx) in selected.claim_events || []" :key="idx">
              <span class="event-at">{{ event.at }}</span><span class="event-type">{{ event.type }}</span>
              <span>{{ event.actor ? `${event.actor}：` : '' }}{{ event.detail }}</span>
            </li>
          </ul>
        </section>

        <section class="panel" data-testid="conflicts-panel">
          <h3>冲突与承接去向</h3>
          <div class="table-scroll">
            <table class="data-table compact">
              <thead><tr><th>冲突号</th><th>点位</th><th>获胜单/人</th><th>状态</th><th>主管裁决</th></tr></thead>
              <tbody>
                <tr v-for="c in conflicts" :key="c.no">
                  <td>{{ c.conflict_no }}</td>
                  <td>{{ c.bridge }} / {{ c.location }}</td>
                  <td>{{ c.winner_order_no }}（{{ c.winner_person }}）</td>
                  <td><span class="badge" :class="c.status === '已裁决' ? 'badge-plan' : 'badge-err'">{{ c.status }}</span></td>
                  <td class="row-actions">
                    <input v-model="adjudicateWinner[c.conflict_no]" :placeholder="c.winner_order_no" data-testid="adjudicate-winner" />
                    <button class="link" type="button" :data-testid="`adjudicate-${c.conflict_no}`"
                            @click="doAdjudicate(c.conflict_no)">裁决给该单</button>
                  </td>
                </tr>
                <tr v-if="!conflicts.length"><td colspan="5" class="empty-state">暂无开勘冲突</td></tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <aside class="side-col">
        <section class="panel form-panel" data-testid="book-form-panel">
          <h3>① 预约现场勘察（原病害凭据）</h3>
          <label>承办人<input v-model="bookForm.person" data-testid="book-person" placeholder="甲" /></label>
          <label>勘察点位<input v-model="bookForm.location" data-testid="book-location" placeholder="东侧三号点" /></label>
          <label>原处置凭据<input v-model="bookForm.credential" data-testid="book-credential" placeholder="DISP-0001" /></label>
          <label>支座编号<input v-model="bookForm.support_no" data-testid="book-support" placeholder="B-P04" /></label>
          <button class="btn primary" type="button" data-testid="book-submit" @click="doBook">预约勘察</button>
        </section>

        <section class="panel form-panel" data-testid="correct-form-panel">
          <h3>② 病害位置同一支座更正</h3>
          <label>病害编号或 id<input v-model="correctForm.defect_ref" data-testid="correct-defect" placeholder="DEFE-004 / 4" /></label>
          <label>更正后位置<input v-model="correctForm.to_location" data-testid="correct-to" placeholder="东侧四号点" /></label>
          <label>更正前位置（可选，校验一致）<input v-model="correctForm.from_location" data-testid="correct-from" placeholder="东侧三号点" /></label>
          <label>支座编号（同一支座校验）<input v-model="correctForm.support_no" data-testid="correct-support" placeholder="B-P04" /></label>
          <label>操作人<input v-model="correctForm.actor" data-testid="correct-actor" placeholder="主管" /></label>
          <button class="btn primary" type="button" data-testid="correct-submit" @click="doCorrect">提交位置更正</button>
        </section>

        <section class="panel form-panel" data-testid="supplement-form-panel">
          <h3>③ 主管批准原单补勘</h3>
          <label>勘察单号<input v-model="supplementForm.order_ref" data-testid="supplement-order" placeholder="SURV-0001" /></label>
          <label>主管<input v-model="supplementForm.approver" data-testid="supplement-approver" placeholder="主管" /></label>
          <label>补勘点位<input v-model="supplementForm.location" data-testid="supplement-location" placeholder="东侧四号点" /></label>
          <label>补勘人（默认预约人）<input v-model="supplementForm.person" data-testid="supplement-person" placeholder="甲" /></label>
          <button class="btn primary" type="button" data-testid="supplement-submit" @click="doSupplement">批准补勘</button>
        </section>

        <section class="panel form-panel" data-testid="qual-form-panel">
          <h3>④ 授予新方案承办人勘察资格</h3>
          <label>人员<input v-model="qualForm.person" data-testid="qual-person" placeholder="乙" /></label>
          <label>点位<input v-model="qualForm.location" data-testid="qual-location" placeholder="东侧四号点" /></label>
          <label>新方案编号<input v-model="qualForm.repair_plan_ref" data-testid="qual-plan" placeholder="REPA-009" /></label>
          <label>支座编号<input v-model="qualForm.support_no" data-testid="qual-support" placeholder="B-P04" /></label>
          <label>授予人<input v-model="qualForm.granted_by" data-testid="qual-grantedby" placeholder="主管" /></label>
          <button class="btn primary" type="button" data-testid="qual-submit" @click="doGrantQual">授予同等资格</button>
        </section>

        <section class="panel form-panel" data-testid="open-form-panel">
          <h3>⑤ 乙从新方案请求开勘</h3>
          <label>勘察人<input v-model="openForm.person" data-testid="open-person" placeholder="乙" /></label>
          <label>新方案编号 / id<input v-model="openForm.repair_plan_ref" data-testid="open-plan" placeholder="REPA-009" /></label>
          <label>点位<input v-model="openForm.location" data-testid="open-location" placeholder="东侧四号点" /></label>
          <label>支座编号<input v-model="openForm.support_no" data-testid="open-support" placeholder="B-P04" /></label>
          <label>资格号（可选）<input v-model="openForm.qualification_ref" data-testid="open-qual" placeholder="QUAL-0004" /></label>
          <button class="btn primary" type="button" data-testid="open-submit" @click="doOpen">请求开勘</button>
        </section>
      </aside>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  adjudicateConflict,
  authorizeSupplement,
  bookSurvey,
  claimSurvey,
  confirmArrival,
  correctLocation,
  grantQualification,
  listConflicts,
  listSurveyOrders,
  fetchSurveyOrder,
  requestOpenSurvey,
  submitSurvey,
  type ActionEnvelope,
  type SurveyConflict,
  type SurveyOrderDetail,
  type SurveyOrderItem,
} from '@/api/dispatch-service'

const route = useRoute()

const orders = ref<SurveyOrderItem[]>([])
const conflicts = ref<SurveyConflict[]>([])
const personFilter = ref('')
const selected = ref<SurveyOrderDetail | null>(null)
const banner = ref<{ ok: boolean; message: string; forward_to?: ActionEnvelope['forward_to'] }>({ ok: true, message: '' })
const adjudicateWinner = reactive<Record<string, string>>({})

const arrivePerson = ref('')
const claimPerson = ref('')
const submitPerson = ref('')
const submitContent = ref('')
const submitLocation = ref('')

const bookForm = reactive({ person: '', location: '', credential: '', support_no: '' })
const correctForm = reactive({ defect_ref: '', to_location: '', from_location: '', support_no: '', actor: '主管' })
const supplementForm = reactive({ order_ref: '', approver: '主管', location: '', person: '' })
const qualForm = reactive({ person: '', location: '', repair_plan_ref: '', support_no: '', granted_by: '主管' })
const openForm = reactive({ person: '', repair_plan_ref: '', location: '', support_no: '', qualification_ref: '' })

const filteredOrders = computed(() => {
  const kw = personFilter.value.trim()
  if (!kw) return orders.value
  return orders.value.filter((o) =>
    [o.booked_by, o.assignee, o.order_no, o.defect_no, o.repair_plan_no]
      .some((v) => v && v.includes(kw)))
})

function countStatus(status: string): number {
  return orders.value.filter((o) => o.status === status).length
}

function orderStatusClass(status: string): string {
  if (status === '已提交') return 'badge-plan'
  if (status === '勘察中' || status === '补勘已批准') return 'badge-claimed'
  if (status === '开勘冲突') return 'badge-err'
  if (status === '已转交') return 'badge-muted'
  return 'badge-muted'
}

function channelLabel(channel?: string): string {
  return {
    defect_credential: '原病害处置凭据',
    case_credential: '处置凭据',
    defect_direct: '病害直接预约',
    new_plan: '新维修方案入口',
  }[channel || ''] || channel || '—'
}

function showResult(result: ActionEnvelope): void {
  banner.value = { ok: result.ok, message: result.message || (result.ok ? '操作完成' : '操作未通过'), forward_to: result.forward_to }
}

async function loadOrders(): Promise<void> {
  try {
    const result = await listSurveyOrders()
    orders.value = result.items
  } catch (e) {
    banner.value = { ok: false, message: e instanceof Error ? e.message : '勘察单读取失败' }
  }
}

async function loadConflicts(): Promise<void> {
  try {
    const result = await listConflicts()
    conflicts.value = result.items
  } catch (e) {
    banner.value = { ok: false, message: e instanceof Error ? e.message : '冲突列表读取失败' }
  }
}

async function reloadAll(): Promise<void> {
  await Promise.all([loadOrders(), loadConflicts()])
}

async function openOrder(ref: string | number): Promise<void> {
  try {
    const result = await fetchSurveyOrder(ref)
    selected.value = result.order
    claimPerson.value = result.order.assignee || result.order.booked_by || ''
    arrivePerson.value = result.order.booked_by || ''
    submitPerson.value = result.order.assignee || result.order.booked_by || ''
    submitLocation.value = result.order.corrected_location || result.order.location || ''
  } catch (e) {
    banner.value = { ok: false, message: e instanceof Error ? e.message : '勘察单详情加载失败' }
  }
}

async function doBook(): Promise<void> {
  const result = await bookSurvey({
    person: bookForm.person, location: bookForm.location,
    credential: bookForm.credential || undefined, support_no: bookForm.support_no || undefined,
  })
  showResult(result)
  await reloadAll()
  if (result.order) await openOrder(result.order.order_no)
}

async function doCorrect(): Promise<void> {
  const result = await correctLocation({
    defect_ref: correctForm.defect_ref,
    to_location: correctForm.to_location,
    from_location: correctForm.from_location || undefined,
    support_no: correctForm.support_no || undefined,
    actor: correctForm.actor || '主管',
  })
  showResult(result)
}

async function doSupplement(): Promise<void> {
  const result = await authorizeSupplement({
    order_ref: supplementForm.order_ref, approver: supplementForm.approver || '主管',
    location: supplementForm.location || undefined, person: supplementForm.person || undefined,
  })
  showResult(result)
  await reloadAll()
  if (result.order) await openOrder(result.order.order_no)
}

async function doGrantQual(): Promise<void> {
  const result = await grantQualification({
    person: qualForm.person, location: qualForm.location,
    repair_plan_ref: qualForm.repair_plan_ref || undefined,
    support_no: qualForm.support_no || undefined, granted_by: qualForm.granted_by || '主管',
  })
  showResult(result)
}

async function doOpen(): Promise<void> {
  const result = await requestOpenSurvey({
    person: openForm.person, repair_plan_ref: openForm.repair_plan_ref,
    location: openForm.location || undefined, support_no: openForm.support_no || undefined,
    qualification_ref: openForm.qualification_ref || undefined,
  })
  showResult(result)
  await reloadAll()
  if (result.order_requested) await openOrder(result.order_requested.order_no)
}

async function doArrive(): Promise<void> {
  if (!selected.value) return
  const result = await confirmArrival(selected.value.order_no, arrivePerson.value)
  showResult(result)
  await openOrder(selected.value.order_no)
  await loadOrders()
}

async function doClaim(): Promise<void> {
  if (!selected.value) return
  const result = await claimSurvey(selected.value.order_no, claimPerson.value)
  showResult(result)
  await reloadAll()
  await loadConflicts()
  await openOrder(selected.value.order_no)
}

async function doSubmit(): Promise<void> {
  if (!selected.value) return
  const result = await submitSurvey({
    order_ref: selected.value.order_no, person: submitPerson.value,
    content: submitContent.value, corrected_location: submitLocation.value || undefined,
  })
  showResult(result)
  await reloadAll()
  await loadConflicts()
  await openOrder(selected.value.order_no)
}

async function doAdjudicate(conflictNo: string): Promise<void> {
  const winner = adjudicateWinner[conflictNo]?.trim()
  if (!winner) {
    banner.value = { ok: false, message: `请先填写裁决承接的勘察单号（${conflictNo}）` }
    return
  }
  const result = await adjudicateConflict(conflictNo, winner, '主管')
  showResult(result)
  await reloadAll()
  if (selected.value) await openOrder(selected.value.order_no)
}

onMounted(async () => {
  await reloadAll()
  const order = route.query.order
  if (typeof order === 'string' && order) await openOrder(order)
})
</script>

<style scoped>
.page-actions { display: flex; gap: 8px; }
.layout { display: grid; grid-template-columns: 1fr 340px; gap: 14px; align-items: start; }
.main-col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.side-col { display: flex; flex-direction: column; gap: 14px; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.panel h3 { margin: 0 0 10px; font-size: 15px; }
.form-panel h3 { font-size: 14px; }
.form-panel label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); margin-bottom: 8px; }
.form-panel input { border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; font-size: 13px; }
.form-panel .btn { width: 100%; }
.banner { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin-bottom: 12px; }
.banner.ok { background: #f0fdf4; color: #15803d; border: 1px solid #bbf7d0; }
.banner.err { background: #fef2f2; color: #b42318; border: 1px solid #fecaca; }
.forward { display: block; margin-top: 4px; }
.badge { display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.badge-plan { background: #dbeafe; color: #1d4ed8; }
.badge-claimed { background: #dcfce7; color: #15803d; }
.badge-muted { background: #f1f5f9; color: #475569; }
.badge-err { background: #fee2e2; color: #b42318; }
.muted { color: var(--muted); font-size: 12px; }
.warn { color: #b45309; font-size: 12px; }
.ok-text { color: #15803d; font-size: 12px; }
.table-scroll { overflow-x: auto; }
.data-table.compact th, .data-table.compact td { padding: 6px 8px; font-size: 12px; }
.detail-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.detail-head h3 { margin: 0; flex: 1; font-size: 16px; }
.kv { display: grid; grid-template-columns: 130px 1fr; gap: 4px 10px; margin: 0 0 12px; }
.kv dt { color: var(--muted); font-size: 12px; }
.kv dd { margin: 0; font-size: 13px; word-break: break-all; }
.conflict-box, .report-box { border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; font-size: 13px; }
.conflict-box { background: #fef2f2; border: 1px solid #fecaca; }
.report-box { background: #f0fdf4; border: 1px solid #bbf7d0; }
.conflict-box h4, .report-box h4 { margin: 0 0 6px; font-size: 13px; }
.conflict-box ul { margin: 0 0 6px; padding-left: 18px; }
.action-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 12px; }
.action-card { border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; background: #fbfdff; }
.action-card.wide { grid-column: 1 / -1; }
.action-card h5 { margin: 0 0 6px; font-size: 13px; }
.inline-form { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.inline-form input { border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; font-size: 13px; min-width: 140px; flex: 1; }
textarea { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 6px; padding: 8px; font-size: 13px; resize: vertical; margin-bottom: 8px; }
.timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; max-height: 240px; overflow-y: auto; }
.timeline li { font-size: 12px; border-left: 3px solid #bfdbfe; padding: 4px 8px; background: #f8fafc; border-radius: 4px; }
.event-at { color: var(--muted); margin-right: 8px; font-family: monospace; }
.event-type { display: inline-block; font-size: 11px; background: #e0e7ff; color: #3730a3; border-radius: 3px; padding: 0 6px; margin-right: 8px; }
@media (max-width: 1200px) { .layout { grid-template-columns: 1fr; } .action-grid { grid-template-columns: 1fr; } }
</style>
