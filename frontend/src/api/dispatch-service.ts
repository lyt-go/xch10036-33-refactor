/** 荷载异常→维修处置关系与现场勘察工作流的接口封装。 */

import { request } from './client'

export type RelationBrief = {
  module?: string | null
  id?: number | null
  no?: string | null
  ref_type?: string | null
  summary?: string | null
}

export type DispositionListItem = {
  id: number
  case_no: string
  credential: string
  source_module: string
  source_id: number
  source_no: string
  bridge: string
  tester?: string
  status: string
  handler?: string | null
  target_kind?: string | null
  relationship: RelationBrief
  selection_rule?: string
  accepted_at?: string
  resubmit_count?: number
}

export type DispositionDetail = {
  ok?: boolean
  case: DispositionCaseDoc
  credential: string
  status: string
  basis: {
    frozen_result: Record<string, string>
    source_entry: Record<string, unknown>
    trace_refs_endpoint: string
    chain_endpoint: string
  }
  relationship: RelationBrief & {
    frozen_snapshot?: Record<string, unknown> | null
    live_target?: Record<string, unknown>
  }
  same_bridge_repair_plans: Array<Record<string, unknown> & {
    方案编号?: string
    is_case_target?: boolean
    bound_case_nos?: string[]
  }>
  survey_orders: SurveyOrderItem[]
  events: Array<{ at: string; type: string; actor: string; detail: string }>
}

export type DispositionCaseDoc = DispositionListItem & {
  result_basis: Record<string, string>
  selection: { rule?: string; rule_label?: string; edge_type?: string; decided_at?: string }
  target: (RelationBrief & { snapshot?: Record<string, unknown> }) | null
  events: Array<{ at: string; type: string; actor: string; detail: string }>
  resubmit_count: number
  handler_claimed_at?: string | null
  approver?: string | null
  approved_at?: string | null
}

export type SurveyOrderItem = {
  id: number
  order_no: string
  case_no?: string | null
  channel?: string
  bridge?: string
  support_no?: string
  defect_no?: string
  repair_plan_no?: string
  location?: string
  corrected_location?: string | null
  booked_by?: string
  assignee?: string | null
  status: string
  arrival_confirmed?: boolean
  conflict_no?: string | null
  forward_to?: ForwardTo | null
  survey_report_no?: string | null
}

export type SurveyOrderDetail = SurveyOrderItem & {
  credential?: string | null
  defect_id?: number
  defect_location_at_booking?: string
  arrived_at?: string | null
  repair_plan?: { id: number; no: string; summary: string } | null
  supplement?: { approved_by: string; person: string; location: string; at: string } | null
  qualification_nos?: string[]
  claim_events?: Array<{ at: string; type: string; actor: string; detail: string }>
  conflict?: SurveyConflict | null
  survey_report?: SurveyReport | null
  trace_endpoint?: string
}

export type ForwardTo = {
  order_no: string
  person: string
  status?: string
  slot_key?: string
  trace_endpoint?: string
  conflicts_endpoint?: string
}

export type SurveyConflict = {
  id: number
  no: string
  conflict_no: string
  slot_key: string
  bridge?: string
  support_no?: string
  location: string
  attempts: Array<{ order_no: string; person: string; channel?: string; at: string; result: string }>
  winner_order_no: string
  winner_person: string
  status: string
  resolution?: unknown
}

export type SurveyReport = {
  id: number
  no: string
  report_no: string
  order_no: string
  person: string
  content: string
  location_observed?: string
  location_returned: string
  submitted_at: string
  status: string
}

export type Qualification = {
  id: number
  no: string
  qual_no: string
  person: string
  location: string
  bridge?: string
  support_no?: string
  repair_plan_no?: string | null
  granted_by: string
  status: string
  granted_at: string
}

export type ActionEnvelope = {
  ok: boolean
  message: string
  duplicate?: boolean
  claim_result?: string
  conflict?: SurveyConflict
  forward_to?: ForwardTo
  case?: DispositionListItem
  detail?: DispositionDetail
  order?: SurveyOrderDetail
  order_requested?: SurveyOrderItem
  survey_report?: SurveyReport
  qualification?: Qualification
  correction?: Record<string, unknown>
  conflict_no?: string
}

async function post<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok && typeof payload.message !== 'string') {
    throw new Error(`接口返回 ${response.status}`)
  }
  return payload as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

// ===== 维修待处理清单 / 处置单 =====

export function listDispositions(params: Record<string, string | number> = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== '' && value !== undefined && value !== null) query.set(key, String(value))
  }
  const qs = query.toString()
  return getJson<{ items: DispositionListItem[]; total: number; page: number; size: number }>(
    `/api/dispositions${qs ? `?${qs}` : ''}`,
  )
}

export function fetchDisposition(ref: string | number) {
  return getJson<DispositionDetail>(`/api/dispositions/${encodeURIComponent(String(ref))}`)
}

export function claimDisposition(credential: string, handler: string) {
  return post<ActionEnvelope>('/api/dispositions/claim', { credential, handler })
}

export function approveDisposition(caseRef: string | number, approver: string, decision = '通过') {
  return post<ActionEnvelope>(`/api/dispositions/${encodeURIComponent(String(caseRef))}/approve`, {
    approver,
    decision,
  })
}

// ===== 位置更正 =====

export function correctLocation(body: {
  defect_ref: string | number
  to_location: string
  from_location?: string
  support_no?: string
  actor?: string
  reason?: string
}) {
  return post<ActionEnvelope>('/api/location-corrections', body)
}

// ===== 现场勘察单 =====

export function listSurveyOrders(params: Record<string, string> = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v))
  const qs = query.toString()
  return getJson<{ items: SurveyOrderItem[]; total: number }>(
    `/api/survey-orders${qs ? `?${qs}` : ''}`,
  )
}

export function fetchSurveyOrder(ref: string | number) {
  return getJson<{ ok: boolean; order: SurveyOrderDetail }>(
    `/api/survey-orders/${encodeURIComponent(String(ref))}`,
  )
}

export function bookSurvey(body: {
  person: string
  location: string
  credential?: string
  case_no?: string
  defect_no?: string
  defect_id?: number
  support_no?: string
  note?: string
}) {
  return post<ActionEnvelope>('/api/survey-orders', body)
}

export function confirmArrival(orderRef: string | number, person: string) {
  return post<ActionEnvelope>(`/api/survey-orders/${encodeURIComponent(String(orderRef))}/arrive`, {
    person,
  })
}

export function authorizeSupplement(body: {
  order_ref: string | number
  approver: string
  person?: string
  location?: string
  note?: string
}) {
  const { order_ref, ...rest } = body
  return post<ActionEnvelope>(
    `/api/survey-orders/${encodeURIComponent(String(order_ref))}/authorize-supplement`,
    rest,
  )
}

export function claimSurvey(orderRef: string | number, person: string) {
  return post<ActionEnvelope>(`/api/survey-orders/${encodeURIComponent(String(orderRef))}/claim`, {
    person,
  })
}

export function submitSurvey(body: {
  order_ref: string | number
  person: string
  content: string
  measured?: Record<string, unknown>
  corrected_location?: string
}) {
  const { order_ref, ...rest } = body
  return post<ActionEnvelope>(
    `/api/survey-orders/${encodeURIComponent(String(order_ref))}/submit`,
    rest,
  )
}

export function grantQualification(body: {
  person: string
  location: string
  bridge?: string
  support_no?: string
  repair_plan_ref?: string | number
  defect_ref?: string | number
  granted_by?: string
  scope_note?: string
}) {
  return post<ActionEnvelope>('/api/survey-qualifications/grant', body)
}

export function requestOpenSurvey(body: {
  person: string
  repair_plan_ref: string | number
  location?: string
  support_no?: string
  qualification_ref?: string | number
  note?: string
}) {
  return post<ActionEnvelope>('/api/survey-requests', body)
}

export function listConflicts(person?: string) {
  const qs = person ? `?person=${encodeURIComponent(person)}` : ''
  return getJson<{ items: SurveyConflict[]; total: number }>(`/api/survey-conflicts${qs}`)
}

export function adjudicateConflict(
  conflictRef: string | number,
  winnerOrderNo: string,
  decidedBy = '主管',
  note?: string,
) {
  return post<ActionEnvelope>(
    `/api/survey-conflicts/${encodeURIComponent(String(conflictRef))}/adjudicate`,
    { winner_order_no: winnerOrderNo, decided_by: decidedBy, note },
  )
}

export function fetchSlot(bridge: string, location: string, supportNo?: string) {
  const query = new URLSearchParams({ bridge, location })
  if (supportNo) query.set('support_no', supportNo)
  return getJson<{ slot: Record<string, unknown> | null; owner_order?: SurveyOrderDetail | null }>(
    `/api/survey-slots?${query.toString()}`,
  )
}
