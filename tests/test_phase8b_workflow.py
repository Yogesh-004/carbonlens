"""Phase 8B: workflow() must explain missing inputs (additive fields)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.engines import business_context
from backend.models.database_models import Business


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_workflow_explains_missing_inputs_for_new_business():
    db = _session()
    business = Business(name="Audit Mill", sector="Textile", location="Indore")
    db.add(business)
    db.commit()

    result = business_context.workflow(db, business.id)

    stages = {s["id"]: s for s in result["stages"]}
    # Fresh business: process + unit missing (form defaults are not persisted).
    assert stages["business"]["complete"] is False
    assert "manufacturing process" in stages["business"]["missing"]
    assert "production unit" in stages["business"]["missing"]
    # Every incomplete stage names at least one missing input (no bare pending).
    for stage in result["stages"]:
        if not stage["complete"]:
            assert stage["missing"], stage["id"]
    # Next action targets the first incomplete stage with a reason.
    assert result["next_stage"] == "business"
    assert result["next_action"]["stage"] == "business"
    assert result["next_action"]["reason"]
    # Passport mode counts exist for draft-vs-evidence distinction.
    assert result["counts"]["passport_evidence_linked"] == 0
    # Backward-compatible fields preserved.
    assert result["next_stage"] in stages
    assert result["mode"] == "business"


def test_workflow_business_complete_needs_process_and_unit_only():
    db = _session()
    business = Business(
        name="Complete Mill", sector="Textile", location="Indore",
        manufacturing_process="knitting", production_unit="kg",
    )
    db.add(business)
    db.commit()

    result = business_context.workflow(db, business.id)

    stages = {s["id"]: s for s in result["stages"]}
    assert stages["business"]["complete"] is True
    assert stages["business"]["missing"] == []
    # Next incomplete stage advances past business.
    assert result["next_stage"] != "business"
