"""Preliminary, rules-based green finance readiness.

This is a documentation checklist, not a credit score and not an approval
prediction. Scheme criteria are used only where the supplied reference file
contains a published condition; everything else is marked unknown.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.database_models import (
    Activity, Business, Emission, Equipment, Implementation, Passport, Production, InvestmentPlan,
)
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

    # --- Phase 3 evidence categories (additive; core completeness above is
    # preserved exactly). Statuses: available | missing | incomplete |
    # requiring_review. Self-reported checkboxes are never upgraded to
    # verified records.
    def _count(model, *filters):
        if not business:
            return 0
        query = select(model.id).where(model.business_id == payload.business_id, *filters)
        return len(db.scalars(query).all())

    confirmed_electricity = _count(Activity, Activity.activity_type == 'grid_electricity', Activity.confirmed == True)  # noqa: E712
    confirmed_fuel = _count(Activity, Activity.activity_type.in_(['diesel', 'lpg', 'petrol', 'natural_gas']), Activity.confirmed == True)  # noqa: E712
    any_activities = _count(Activity)
    production_count = _count(Production)
    equipment_count = _count(Equipment)
    passport_count = _count(Passport)
    emissions_count = 0
    implementations = []
    if business:
        emissions_count = len(db.scalars(
            select(Emission).join(Activity, Emission.activity_id == Activity.id)
            .where(Activity.business_id == payload.business_id)).all())
        implementations = db.scalars(
            select(Implementation).where(Implementation.business_id == payload.business_id)).all()
    paired_periods = 0
    if business:
        from . import industrial_engine
        paired_periods = industrial_engine.energy_intensity(db, payload.business_id)['summary']['paired_periods']
    normalized_passports = 0
    if business:
        for row in db.scalars(select(Passport).where(Passport.business_id == payload.business_id)).all():
            if ((row.payload or {}).get('production') or {}).get('baseline_intensity_kwh_per_unit') is not None:
                normalized_passports += 1
    with_budget = [p for p in plans if ((p.result_payload or {}).get('totals') or {}).get('investment_inr') is not None]
    with_actual_cost = [i for i in implementations if (i.payload or {}).get('actual_cost_inr') is not None]
    with_evidence = [i for i in implementations
                     if i.status == 'evidence_available' or (i.payload or {}).get('evidence_references')]

    def item(key, label, status, source, next_step):
        return {'key': key, 'label': label, 'status': status, 'available': status == 'available',
                'source': source, 'next_step': next_step}

    profile_fields = bool(business and business.manufacturing_process and business.production_unit and business.location)
    profile_partial = bool(business and (business.manufacturing_process or business.production_unit or business.location))
    categories = [
        {'category': 'Business documentation', 'items': [
            item('msme_registration', 'MSME / Udyam registration (recorded on profile)',
                 'available' if business and business.msme_registration else ('requiring_review' if payload.msme_registration_available else 'missing'),
                 'business_profile.msme_registration' if business and business.msme_registration else 'none',
                 'Record the Udyam/MSME registration on the business profile.'),
            item('business_profile', 'Complete business profile (process, unit, location)',
                 'available' if profile_fields else ('incomplete' if profile_partial else ('requiring_review' if payload.business_information_complete else 'missing')),
                 'business_profile' if business else 'none',
                 'Complete manufacturing process, production unit and location on the business profile.'),
        ]},
        {'category': 'Financial documentation', 'items': [
            item('financial_statements', 'Financial statements', 'missing', 'not_stored_in_carbonlens',
                 'Provide financial statements directly to the lender; CarbonLens does not store or verify them.'),
            item('investment_budget', 'Investment budget',
                 'available' if with_budget else ('requiring_review' if payload.requested_amount_inr else 'missing'),
                 f"investment_plan:{with_budget[0].id}" if with_budget else 'none',
                 'Save an investment plan with quoted costs, then attach the lender-ready budget.'),
            item('actual_expenditure', 'Actual expenditure',
                 'available' if with_actual_cost else ('incomplete' if implementations else 'missing'),
                 f"implementation:{with_actual_cost[0].id}" if with_actual_cost else 'none',
                 'Record actual implementation expenditure against the implementation after spending.'),
        ]},
        {'category': 'Energy documentation', 'items': [
            item('electricity_bills', 'Electricity bills / confirmed electricity records',
                 'available' if confirmed_electricity else ('incomplete' if any_activities else 'missing'),
                 f'confirmed_activity_records:{confirmed_electricity}' if confirmed_electricity else 'none',
                 'Upload and confirm electricity bills so consumption history is evidence-backed.'),
            item('fuel_records', 'Fuel purchase records',
                 'available' if confirmed_fuel else 'missing',
                 f'confirmed_fuel_records:{confirmed_fuel}' if confirmed_fuel else 'none',
                 'Add fuel records where fuel is used; skip where the process is electricity-only.'),
            item('energy_history', 'Period-matched energy history',
                 'available' if paired_periods else ('incomplete' if (any_activities or production_count) else 'missing'),
                 f'paired_periods:{paired_periods}' if paired_periods else 'none',
                 'Match production to the same periods as confirmed electricity records (see data readiness).'),
        ]},
        {'category': 'Environmental documentation', 'items': [
            item('carbon_passport', 'Carbon Passport', 'available' if passport_count else 'missing',
                 f'passports:{passport_count}' if passport_count else 'none',
                 'Generate a Carbon Passport from recorded periods or implementation evidence.'),
            item('emissions_evidence', 'Emissions calculation evidence',
                 'available' if emissions_count else ('incomplete' if any_activities else 'missing'),
                 f'emission_rows:{emissions_count}' if emissions_count else 'none',
                 'Confirm activities with published factors so emissions rows exist for audit.'),
            item('baseline_impact_comparison', 'Baseline vs actual impact comparison',
                 'available' if normalized_passports else ('incomplete' if passport_count else 'missing'),
                 f'production_normalized_passports:{normalized_passports}' if normalized_passports else 'none',
                 'Create a passport/impact comparison with production in both periods.'),
            item('implementation_evidence', 'Reduction implementation evidence',
                 'available' if with_evidence else ('incomplete' if implementations else 'missing'),
                 f'implementation:{with_evidence[0].id}' if with_evidence else 'none',
                 'Record implementation date, confirmation and evidence references.'),
        ]},
        {'category': 'Operational documentation', 'items': [
            item('production_records', 'Production records', 'available' if production_count else 'missing',
                 f'production_records:{production_count}' if production_count else 'none',
                 'Save matched production quantity and unit for energy periods.'),
            item('equipment_information', 'Equipment information', 'available' if equipment_count else 'missing',
                 f'equipment_records:{equipment_count}' if equipment_count else 'none',
                 'Record equipment type, quantity and rated power for the proposed project.'),
            item('energy_intensity', 'Energy intensity (own matched periods)',
                 'available' if paired_periods else ('incomplete' if (production_count and any_activities) else 'missing'),
                 f'paired_periods:{paired_periods}' if paired_periods else 'none',
                 'Pair production with confirmed electricity in the same months to derive intensity.'),
            item('project_details', 'Project details',
                 'available' if (with_budget or passport_count) else ('requiring_review' if payload.proposed_project else 'missing'),
                 'investment_plan/passport' if (with_budget or passport_count) else 'none',
                 'Save a proposed project (plan or passport) describing the improvement.'),
        ]},
    ]
    flat_items = [entry for group in categories for entry in group['items']]
    review_required = [entry['label'] for entry in flat_items if entry['status'] == 'requiring_review']
    next_steps = [f"{entry['label']}: {entry['next_step']}" for entry in flat_items if entry['status'] != 'available']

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
        "evidence_categories": categories,
        "review_required_documents": review_required,
        "next_steps": next_steps,
        "rules_basis": "Internal CarbonLens readiness guidance. No bank-specific rules are asserted; verify current requirements with the lender or scheme provider.",
        "not_loan_probability": True,
        "requested_amount_inr": payload.requested_amount_inr,
        "disclaimer": "Preliminary readiness only. No credit scoring model is used and no "
        "financing outcome is guaranteed. Verify all criteria with the scheme provider.",
    }
