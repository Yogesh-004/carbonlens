from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import optimizer_engine, recommendation_engine
from ..models.database_models import Business, InvestmentPlan
from ..models.schemas import OptimizerRequest, RecommendationRequest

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
def recommendations(payload: RecommendationRequest, db: Session = Depends(get_db)):
    if payload.business_id is not None and db.get(Business,payload.business_id) is None:
        raise HTTPException(404,'Business not found.')
    result=recommendation_engine.recommend(payload)
    result['inputs']=payload.model_dump()
    for row in result['results']: row['equipment_type']=payload.equipment_type
    if payload.business_id is not None:
        from ..engines.business_context import persist_estimates
        result=persist_estimates(db,payload.business_id,result)
    return result


@router.post("/optimizer")
def optimizer(payload: OptimizerRequest, db: Session = Depends(get_db)):
    if payload.business_id is not None and db.get(Business, payload.business_id) is None:
        raise HTTPException(status_code=404, detail="Business not found.")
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
def list_plans(business_id: int | None = None, db: Session = Depends(get_db)):
    from sqlalchemy import select

    query = select(InvestmentPlan).order_by(InvestmentPlan.id.desc())
    if business_id is not None:
        query = query.where(InvestmentPlan.business_id == business_id)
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
