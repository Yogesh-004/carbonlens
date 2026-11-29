from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.database_models import Business, Equipment
from ..models.schemas import BusinessCreate, BusinessRead, EquipmentCreate, EquipmentRead

router = APIRouter(prefix="/api/businesses", tags=["businesses"])


@router.post("", response_model=BusinessRead, status_code=201)
def create_business(payload: BusinessCreate, db: Session = Depends(get_db)):
    business = Business(**payload.model_dump())
    db.add(business)
    db.commit()
    db.refresh(business)
    return business


@router.get("", response_model=list[BusinessRead])
def list_businesses(db: Session = Depends(get_db)):
    return db.scalars(select(Business).order_by(Business.id)).all()


@router.get("/{business_id}", response_model=BusinessRead)
def get_business(business_id: int, db: Session = Depends(get_db)):
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail=f"Business {business_id} not found.")
    return business


@router.get("/{business_id}/equipment", response_model=list[EquipmentRead])
def list_equipment(business_id: int, db: Session = Depends(get_db)):
    if db.get(Business, business_id) is None:
        raise HTTPException(status_code=404, detail=f"Business {business_id} not found.")
    return db.scalars(
        select(Equipment).where(Equipment.business_id == business_id).order_by(Equipment.id)
    ).all()


@router.post("/{business_id}/equipment", response_model=EquipmentRead, status_code=201)
def add_equipment(
    business_id: int, payload: EquipmentCreate, db: Session = Depends(get_db)
):
    if db.get(Business, business_id) is None:
        raise HTTPException(status_code=404, detail=f"Business {business_id} not found.")
    row = Equipment(business_id=business_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
