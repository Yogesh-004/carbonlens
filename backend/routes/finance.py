from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import finance_engine
from ..models.database_models import User
from ..models.schemas import FinanceCheckRequest
from ..security import assert_business_access, get_current_user

router = APIRouter(prefix="/api/finance", tags=["finance"])


@router.get("/schemes")
def schemes():
    return {
        "schemes": list(registry.load_finance_schemes()),
        "note": "Partial public references only. Current eligibility, rates and validity must be "
        "verified with the provider.",
    }


@router.post("/check")
def check(payload: FinanceCheckRequest, db: Session = Depends(get_db),
          user: User | None = Depends(get_current_user)):
    from ..models.database_models import FinanceAssessment
    if payload.business_id is not None:
        assert_business_access(db, user, payload.business_id)
    result=finance_engine.check(db,payload)
    if payload.business_id is not None:
        db.add(FinanceAssessment(business_id=payload.business_id,payload={'inputs':payload.model_dump(),'result':result}));db.commit()
    return result
