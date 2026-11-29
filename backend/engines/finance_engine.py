"""Preliminary, rules-based green finance readiness.

This is a documentation checklist, not a credit score and not an approval
prediction. Scheme criteria are used only where the supplied reference file
contains a published condition; everything else is marked unknown.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.database_models import Activity, Business, Passport, Production, InvestmentPlan
from . import data_registry as registry

CHECKLIST = [
    ("msme_registration_available", "MSME / Udyam registration"),
    ("business_information_complete", "Complete business profile"),
    ("historical_energy_records", "Historical energy records"),
    ("proposed_project", "Proposed improvement project"),
    ("equipment_quotation", "Equipment quotation"),
    ("expected_savings_calculation", "Expected savings calculation"),
]


def check(db: Session, payload) -> dict:
    business = db.get(Business, payload.business_id) if payload.business_id else None

    has_activities = bool(
        db.scalar(select(Activity.id).where(Activity.business_id == payload.business_id).limit(1))
    ) if business else False
    has_production = bool(
        db.scalar(select(Production.id).where(Production.business_id == payload.business_id).limit(1))
    ) if business else False
    has_passport = bool(
        db.scalar(select(Passport.id).where(Passport.business_id == payload.business_id).limit(1))
    ) if business else False

    plans = db.scalars(select(InvestmentPlan).where(InvestmentPlan.business_id == payload.business_id).order_by(InvestmentPlan.id.desc())).all() if business else []
    has_plan = any((p.result_payload or {}).get('selected') for p in plans)
    flags = {
        "msme_registration_available": payload.msme_registration_available
        or bool(business and business.msme_registration),
        "business_information_complete": payload.business_information_complete
        or bool(business and business.manufacturing_process and business.production_unit),
        "historical_energy_records": payload.historical_energy_records
        or has_activities
        or has_production,
        "proposed_project": payload.proposed_project or has_passport or has_plan,
        "equipment_quotation": payload.equipment_quotation,
        "expected_savings_calculation": payload.expected_savings_calculation or has_passport or has_plan,
    }

    available = [label for key, label in CHECKLIST if flags[key]]
    missing = [label for key, label in CHECKLIST if not flags[key]]
    completeness = len(available) / len(CHECKLIST) * 100

    schemes = []
    for scheme in registry.load_finance_schemes():
        scheme_id = scheme.get("scheme_id")
        verified_conditions = []
        unverified = [
            "Current interest rate, tenure, cap and application window",
            "Lender-specific collateral and credit requirements",
        ]
        status = "criteria_partially_verified"
        if scheme_id == "ADEETIE":
            minimum = scheme.get("minimum_sustained_energy_savings_percent")
            if minimum is not None:
                verified_conditions.append(
                    f"Published minimum sustained energy savings: {minimum}%"
                )
                if payload.expected_energy_savings_percent is not None:
                    met = payload.expected_energy_savings_percent >= float(minimum)
                    verified_conditions.append(
                        f"User-provided expected savings {payload.expected_energy_savings_percent}% "
                        f"{'meets' if met else 'does not meet'} the published threshold"
                    )
                else:
                    unverified.append("Expected energy savings percentage not provided")
        if scheme_id == "MSE-GIFT":
            subvention = scheme.get("published_interest_subvention_percent")
            if subvention is not None:
                verified_conditions.append(
                    f"Published interest subvention reference: {subvention}%"
                )
            unverified.append("Enterprise size eligibility must be confirmed by the lender")

        schemes.append(
            {
                **scheme,
                "verified_conditions": verified_conditions,
                "unverified_requirements": unverified,
                "readiness_status": status,
                "source_url": scheme.get("source_url"),
            }
        )

    return {
        "project_financial_information": [{'plan_id':p.id,'totals':(p.result_payload or {}).get('totals')} for p in plans],
        "business_id": payload.business_id,
        "business_name": business.name if business else None,
        "checklist": [
            {"key": key, "label": label, "available": flags[key], "source": "CarbonLens preparation checklist; not a verified lender requirement", "verification_status": "self_reported_or_record_present"} for key, label in CHECKLIST
        ],
        "available_documents": available,
        "missing_documents": missing,
        "completeness_percent": completeness,
        "completeness_explanation": f"{len(available)} of {len(CHECKLIST)} equally weighted "
        "documentation items are available. This is a document completeness indicator, not an "
        "approval probability.",
        "schemes": schemes,
        "requested_amount_inr": payload.requested_amount_inr,
        "disclaimer": "Preliminary readiness only. No credit scoring model is used and no "
        "financing outcome is guaranteed. Verify all criteria with the scheme provider.",
    }
