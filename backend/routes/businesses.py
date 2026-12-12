from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.database_models import Business, Equipment, User
from ..models.schemas import BusinessCreate, BusinessRead, EquipmentCreate, EquipmentRead
from ..security import assert_business_access, get_current_user

router = APIRouter(prefix="/api/businesses", tags=["businesses"])


@router.post("", response_model=BusinessRead, status_code=201)
def create_business(payload: BusinessCreate, db: Session = Depends(get_db),
                    user: User | None = Depends(get_current_user)):
    business = Business(**payload.model_dump(), owner_user_id=user.id if user else None)
    db.add(business)
    db.commit()
    db.refresh(business)
    return business


@router.get("", response_model=list[BusinessRead])
def list_businesses(db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    query = select(Business).order_by(Business.id)
    if user is not None:
        query = query.where(Business.owner_user_id == user.id)
    return db.scalars(query).all()


@router.get("/{business_id}", response_model=BusinessRead)
def get_business(business_id: int, db: Session = Depends(get_db),
                 user: User | None = Depends(get_current_user)):
    return assert_business_access(db, user, business_id)


@router.get("/{business_id}/equipment", response_model=list[EquipmentRead])
def list_equipment(business_id: int, db: Session = Depends(get_db),
                   user: User | None = Depends(get_current_user)):
    assert_business_access(db, user, business_id)
    return db.scalars(
        select(Equipment).where(Equipment.business_id == business_id).order_by(Equipment.id)
    ).all()


@router.post("/{business_id}/equipment", response_model=EquipmentRead, status_code=201)
def add_equipment(
    business_id: int, payload: EquipmentCreate, db: Session = Depends(get_db),
    user: User | None = Depends(get_current_user),
):
    assert_business_access(db, user, business_id)
    row = Equipment(business_id=business_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
