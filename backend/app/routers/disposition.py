"""荷载异常→维修处置关系与现场勘察工作流接口。

路由保持薄：所有状态流转、幂等与冲突仲裁都在
``app.services.disposition.DispositionService`` 中完成。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.disposition import disposition_service as svc

router = APIRouter(prefix="/api", tags=["维修处置与现场勘察"])


# ===== 请求体契约 =====

class ClaimPayload(BaseModel):
    credential: str = Field(..., description="原处置凭据（DISP-xxxx）或处置单编号")
    handler: str = Field(..., description="维修承办人姓名")


class ApprovePayload(BaseModel):
    approver: str
    decision: str = "通过"


class CorrectLocationPayload(BaseModel):
    defect_ref: str | int | None = None
    to_location: str
    from_location: str | None = None
    support_no: str | None = None
    actor: str = "主管"
    reason: str | None = None


class BookSurveyPayload(BaseModel):
    person: str
    location: str
    credential: str | None = None
    case_no: str | None = None
    defect_no: str | None = None
    defect_id: int | None = None
    support_no: str | None = None
    note: str | None = None


class PersonPayload(BaseModel):
    person: str


class SupplementPayload(BaseModel):
    approver: str = "主管"
    person: str | None = None
    location: str | None = None
    note: str | None = None


class QualificationPayload(BaseModel):
    person: str
    location: str
    bridge: str | None = None
    support_no: str | None = None
    repair_plan_ref: str | int | None = None
    defect_ref: str | int | None = None
    granted_by: str = "主管"
    scope_note: str | None = None


class ClaimSurveyPayload(BaseModel):
    person: str


class OpenSurveyPayload(BaseModel):
    person: str
    repair_plan_ref: str | int
    location: str | None = None
    support_no: str | None = None
    qualification_ref: str | int | None = None
    note: str | None = None


class SubmitSurveyPayload(BaseModel):
    person: str
    content: str
    measured: Any | None = None
    corrected_location: str | None = None


class AdjudicatePayload(BaseModel):
    winner_order_no: str
    decided_by: str = "主管"
    note: str | None = None


# ===== 维修待处理清单 / 处置单 =====

@router.get("/dispositions")
@router.get("/repair-dispositions")
@router.get("/repair-todo")
def list_dispositions(
    bridge: str | None = None,
    status: str | None = None,
    target_kind: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    size: int = 50,
) -> dict[str, Any]:
    return svc.list_cases(
        bridge=bridge, status=status, target_kind=target_kind, keyword=keyword,
        page=page, size=size,
    )


@router.get("/dispositions/by-credential/{credential}")
def disposition_by_credential(credential: str) -> dict[str, Any]:
    detail = svc.case_detail(credential)
    if detail is None:
        return {"ok": False, "message": f"处置凭据 {credential} 不存在"}
    return detail


@router.post("/dispositions/claim")
@router.post("/repair-dispositions/claim")
def claim_disposition(payload: ClaimPayload) -> dict[str, Any]:
    return svc.claim_case(payload.credential, payload.handler)


@router.get("/dispositions/{case_ref}")
@router.get("/repair-dispositions/{case_ref}")
def disposition_detail(case_ref: str) -> dict[str, Any]:
    detail = svc.case_detail(case_ref)
    if detail is None:
        return {"ok": False, "message": f"处置单 {case_ref} 不存在"}
    return detail


@router.post("/dispositions/{case_ref}/approve")
@router.post("/repair-dispositions/{case_ref}/approve")
def approve_disposition(case_ref: str, payload: ApprovePayload) -> dict[str, Any]:
    return svc.approve_case(case_ref, payload.approver, payload.decision)


# ===== 病害位置更正（同一支座内） =====

@router.post("/defect_record/{defect_ref}/correct-location")
def correct_defect_location(defect_ref: str, payload: CorrectLocationPayload) -> dict[str, Any]:
    ref: str | int = int(defect_ref) if defect_ref.isdigit() else defect_ref
    return svc.correct_defect_location(
        ref,
        to_location=payload.to_location,
        from_location=payload.from_location,
        support_no=payload.support_no,
        actor=payload.actor,
        reason=payload.reason,
    )


@router.post("/location-corrections")
def create_location_correction(payload: CorrectLocationPayload) -> dict[str, Any]:
    # 兼容把病害引用放在请求体里的调用方
    if payload.defect_ref is None:
        return {"ok": False, "message": "缺少 defect_ref（病害编号或 id）"}
    ref: str | int = (
        int(payload.defect_ref)
        if isinstance(payload.defect_ref, str) and payload.defect_ref.isdigit()
        else payload.defect_ref
    )
    return svc.correct_defect_location(
        ref,
        to_location=payload.to_location,
        from_location=payload.from_location,
        support_no=payload.support_no,
        actor=payload.actor,
        reason=payload.reason,
    )


@router.get("/location-corrections")
def list_location_corrections(defect_no: str | None = None) -> dict[str, Any]:
    return {"items": svc.list_corrections(defect_no), "total": len(svc.list_corrections(defect_no))}


# ===== 现场勘察单 =====

@router.post("/survey-orders")
def book_survey(payload: BookSurveyPayload) -> dict[str, Any]:
    return svc.book_survey(
        person=payload.person,
        location=payload.location,
        credential=payload.credential,
        case_no=payload.case_no,
        defect_no=payload.defect_no,
        defect_id=payload.defect_id,
        support_no=payload.support_no,
        note=payload.note,
    )


@router.get("/survey-orders")
def list_survey_orders(
    person: str | None = None,
    status: str | None = None,
    defect_no: str | None = None,
    plan_no: str | None = None,
    bridge: str | None = None,
) -> dict[str, Any]:
    items = svc.list_orders(
        person=person, status=status, defect_no=defect_no, plan_no=plan_no, bridge=bridge
    )
    return {"items": items, "total": len(items)}


@router.get("/survey-orders/{order_ref}")
def survey_order_detail(order_ref: str) -> dict[str, Any]:
    order = svc.get_order_ref(int(order_ref) if order_ref.isdigit() else order_ref)
    if order is None:
        return {"ok": False, "message": f"勘察单 {order_ref} 不存在"}
    return {"ok": True, "order": svc._order_detail(order)}


@router.post("/survey-orders/{order_ref}/arrive")
def confirm_arrival(order_ref: str, payload: PersonPayload) -> dict[str, Any]:
    ref = int(order_ref) if order_ref.isdigit() else order_ref
    return svc.confirm_arrival(ref, payload.person)


@router.post("/survey-orders/{order_ref}/authorize-supplement")
def authorize_supplement(order_ref: str, payload: SupplementPayload) -> dict[str, Any]:
    ref = int(order_ref) if order_ref.isdigit() else order_ref
    return svc.authorize_supplement(
        ref, approver=payload.approver, person=payload.person,
        location=payload.location, note=payload.note,
    )


@router.post("/survey-orders/{order_ref}/claim")
def claim_survey(order_ref: str, payload: ClaimSurveyPayload) -> dict[str, Any]:
    ref = int(order_ref) if order_ref.isdigit() else order_ref
    return svc.claim_order(ref, payload.person)


@router.post("/survey-orders/{order_ref}/submit")
def submit_survey(order_ref: str, payload: SubmitSurveyPayload) -> dict[str, Any]:
    ref = int(order_ref) if order_ref.isdigit() else order_ref
    return svc.submit_survey(
        ref, payload.person, content=payload.content,
        measured=payload.measured, corrected_location=payload.corrected_location,
    )


# ===== 勘察资格授予（主管） =====

@router.post("/survey-qualifications/grant")
def grant_qualification(payload: QualificationPayload) -> dict[str, Any]:
    return svc.grant_qualification(
        person=payload.person, location=payload.location, bridge=payload.bridge,
        support_no=payload.support_no, repair_plan_ref=payload.repair_plan_ref,
        defect_ref=payload.defect_ref, granted_by=payload.granted_by,
        scope_note=payload.scope_note,
    )


# ===== 从新方案请求开勘（乙的入口） =====

@router.post("/survey-requests")
def request_open_survey(payload: OpenSurveyPayload) -> dict[str, Any]:
    return svc.request_open_survey(
        person=payload.person,
        repair_plan_ref=payload.repair_plan_ref,
        location=payload.location,
        support_no=payload.support_no,
        qualification_ref=payload.qualification_ref,
        note=payload.note,
    )


# ===== 冲突与承接去向 =====

@router.get("/survey-conflicts")
def list_survey_conflicts(person: str | None = None, slot_key: str | None = None) -> dict[str, Any]:
    items = svc.list_conflicts(person=person, slot_key=slot_key)
    return {"items": items, "total": len(items)}


@router.post("/survey-conflicts/{conflict_ref}/adjudicate")
def adjudicate_conflict(conflict_ref: str, payload: AdjudicatePayload) -> dict[str, Any]:
    ref = int(conflict_ref) if conflict_ref.isdigit() else conflict_ref
    return svc.resolve_conflict(
        ref, winner_order_no=payload.winner_order_no,
        decided_by=payload.decided_by, note=payload.note,
    )


@router.get("/survey-slots")
def survey_slot_view(bridge: str, location: str, support_no: str | None = None,
                     defect_id: int | None = None) -> dict[str, Any]:
    return svc.slot_view(bridge=bridge, location=location,
                         support_no=support_no, defect_id=defect_id)


@router.get("/disposition-trace")
def disposition_trace(credential: str | None = None, person: str | None = None) -> dict[str, Any]:
    return svc.trace(credential=credential, person=person)
