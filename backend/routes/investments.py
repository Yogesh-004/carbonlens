from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import optimizer_engine, recommendation_engine
from ..models.database_models import Business, InvestmentPlan, User
from ..models.schemas import OptimizerRequest, RecommendationRequest
from ..security import assert_business_access, get_current_user, visible_business_ids

router = APIRouter(prefix="/api", tags=["investments"])


@router.get("/actions")
def list_actions():
    return {
        "actions": list(registry.load_actions()),
        "published_interventions": list(registry.load_interventions()),
        "reference_projects": optimizer_engine.reference_projects(),
        "source_note": "Action formulas are engineering templates. Published intervention "
        "records are reported case studies, not independently verified savings.",
    }


@router.post("/recommendations")
def recommendations(payload: RecommendationRequest, db: Session = Depends(get_db),
                    user: User | None = Depends(get_current_user)):
    if payload.business_id is not None:
        assert_business_access(db, user, payload.business_id)
    from ..engines.business_context import resolve_recommendation_inputs
    resolved = resolve_recommendation_inputs(db, payload.business_id, payload)
    effective = payload.model_copy(update={
        'existing_specs': resolved['specs'],
        'electricity_tariff_inr_per_kwh': resolved['tariff'],
        'annual_operating_hours': resolved['annual_operating_hours'],
        'operating_hours_per_day': resolved['operating_hours_per_day'],
        'operating_days_per_year': resolved['operating_days_per_year'],
    })
    result=recommendation_engine.recommend(effective, input_provenance=resolved['provenance'])
    result['inputs']=payload.model_dump()
    result['effective_inputs']={
        'existing_specs': resolved['specs'],
        'electricity_tariff_inr_per_kwh': resolved['tariff'],
        'annual_operating_hours': resolved['annual_operating_hours'],
        'operating_hours_per_day': resolved['operating_hours_per_day'],
        'operating_days_per_year': resolved['operating_days_per_year'],
        'equipment_id': resolved['equipment_id'],
        'prefilled_fields': resolved['prefilled_fields'],
    }
    result['input_provenance']=resolved['provenance']
    result['prefilled_fields']=resolved['prefilled_fields']
    for row in result['results']: row['equipment_type']=payload.equipment_type
    if payload.business_id is not None:
        from ..engines.business_context import persist_estimates
        result=persist_estimates(db,payload.business_id,result)
    return result


@router.post("/optimizer")
def optimizer(payload: OptimizerRequest, db: Session = Depends(get_db),
              user: User | None = Depends(get_current_user)):
    if payload.business_id is not None:
        assert_business_access(db, user, payload.business_id)
    from ..models.database_models import Recommendation
    from ..engines.business_context import context_hash
    for project in payload.projects:
        if project.project_id.startswith('recommendation-'):
            try: linked=db.get(Recommendation,int(project.project_id.split('-')[-1]))
            except ValueError: raise HTTPException(422,'Invalid recommendation identifier.')
            if linked is None or linked.business_id != payload.business_id: raise HTTPException(404,'Recommendation does not belong to this business.')
            if linked.input_hash != context_hash(db,payload.business_id): raise HTTPException(409,'Recommendation inputs are stale; recalculate before optimization.')
    try:
        result = optimizer_engine.optimize(payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if payload.save_plan and result.get("status") in {"optimal", "infeasible"}:
        plan = InvestmentPlan(
            business_id=payload.business_id,
            objective=payload.objective,
            budget_inr=payload.budget_inr,
            request_payload=payload.model_dump(),
            result_payload=result,
        )
        db.add(plan)
        db.commit()
        result["plan_id"] = plan.id
    return result


@router.get("/investment-plans")
def list_plans(business_id: int | None = None, db: Session = Depends(get_db),
               user: User | None = Depends(get_current_user)):
    from sqlalchemy import select

    if business_id is not None:
        assert_business_access(db, user, business_id)
    query = select(InvestmentPlan).order_by(InvestmentPlan.id.desc())
    if business_id is not None:
        query = query.where(InvestmentPlan.business_id == business_id)
    elif user is not None:
        query = query.where(InvestmentPlan.business_id.in_(visible_business_ids(db, user) or set()))
    plans = db.scalars(query).all()
    return [
        {
            "id": plan.id,
            "business_id": plan.business_id,
            "objective": plan.objective,
            "budget_inr": plan.budget_inr,
            "result": plan.result_payload,
            "created_at": plan.created_at,
        }
        for plan in plans
    ]
