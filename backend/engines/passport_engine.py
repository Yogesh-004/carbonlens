"""Carbon Reduction Proof Passport.

Produces an evidence record from a before/after comparison. The result is
explicitly labelled as an unadjusted or production-normalized comparison; it is
never presented as independently verified, certified, or credit-eligible.
"""
from __future__ import annotations

import io
import hashlib
import json
import uuid
from xml.sax.saxutils import escape
from datetime import datetime, timezone

from . import carbon_engine, data_registry as registry


def _factor_reference(period: str) -> dict | None:
    factors, error = carbon_engine.select_factors("grid_electricity", period)
    if error or not factors:
        return None
    factor = factors[0]
    return {
        "factor_id": factor.factor_id,
        "value": factor.factor_value,
        "input_unit": factor.input_unit,
        "output_unit": factor.output_unit,
        "reporting_year": factor.reporting_year,
        "version": factor.version,
        "source_organization": factor.source_organization,
        "source_url": factor.source_url,
        "verification_status": factor.verification_status,
        "gas": factor.gas,
    }


def generate(payload, business_name: str | None = None) -> dict:
    baseline = float(payload.baseline_energy_kwh)
    current = float(payload.current_energy_kwh)
    absolute_change = current - baseline
    percent_change = (absolute_change / baseline * 100) if baseline else None

    baseline_intensity = None
    current_intensity = None
    intensity_change = None
    if payload.baseline_production and payload.current_production:
        baseline_intensity = baseline / payload.baseline_production
        current_intensity = current / payload.current_production
        if baseline_intensity:
            intensity_change = (current_intensity - baseline_intensity) / baseline_intensity * 100

    normalized_saving = (baseline_intensity * payload.current_production - current
                         if baseline_intensity is not None else None)
    reduction_kwh = max(baseline - current, 0.0)
    avoided = None
    factor_ref = None
    if reduction_kwh > 0:
        calculation = carbon_engine.calculate(
            "grid_electricity", reduction_kwh, "kWh", payload.current_period
        )
        if calculation.status == "calculated":
            avoided = {
                "reduction_kwh": reduction_kwh,
                "kg_co2e": calculation.kg_co2e,
                "t_co2e": calculation.t_co2e,
                "formula": calculation.formula,
                "factor_id": calculation.factors[0].factor_id if calculation.factors else None,
            }
            factor_ref = _factor_reference(payload.current_period)
        else:
            avoided = {"reduction_kwh": reduction_kwh, "kg_co2e": None, "blocked": calculation.block_reason}

    financial_savings = None
    if reduction_kwh > 0 and payload.electricity_tariff_inr_per_kwh:
        financial_savings = reduction_kwh * payload.electricity_tariff_inr_per_kwh

    passport_id = f"CLP-{uuid.uuid4().hex[:10].upper()}"
    verification_status = (
        "production_normalized_unadjusted_for_other_factors"
        if baseline_intensity is not None
        else "unadjusted_comparison"
    )

    evidence_sources = [
        {
            "type": "published_case",
            "case_id": payload.source_case_id,
            "url": "https://sidhiee.beeindia.gov.in/documents/Case_Study/"
            + str(payload.source_case_id)
            + ".pdf"
            if payload.source_case_id
            else None,
            "status": "reported_public_case_not_independently_verified"
            if payload.source_case_id
            else None,
        }
    ] if payload.source_case_id else []

    return {
        "passport_id": passport_id,
        "calculation_version": "passport-v2",
        "input_sha256": hashlib.sha256(json.dumps(payload.model_dump(), sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "efficiency_interpretation": (
            "Energy intensity improved; other operating conditions remain unadjusted."
            if intensity_change is not None and intensity_change < 0 else
            "No demonstrated improvement in energy per unit of production. Absolute reductions may reflect lower production."
            if intensity_change is not None else
            "Production data is missing; efficiency improvement cannot be established."),
        "independently_verified_reduction_kg": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "business": {
            "business_id": payload.business_id,
            "name": business_name or payload.business_name,
        },
        "intervention": {
            "name": payload.intervention_name,
            "details": payload.intervention_details,
            "equipment": payload.equipment,
            "investment_inr": payload.investment_inr,
            "expected_savings_inr": payload.expected_savings_inr,
        },
        "periods": {
            "baseline": payload.baseline_period,
            "current": payload.current_period,
        },
        "energy": {
            "baseline_kwh": baseline,
            "current_kwh": current,
            "absolute_change_kwh": absolute_change,
            "percent_change": percent_change,
            "reduction_kwh": reduction_kwh,
        },
        "production": {
            "baseline": payload.baseline_production,
            "current": payload.current_production,
            "unit": payload.production_unit,
            "baseline_intensity_kwh_per_unit": baseline_intensity,
            "current_intensity_kwh_per_unit": current_intensity,
            "intensity_change_percent": intensity_change,
            "production_normalized_saving_kwh": normalized_saving,
            "normalization_method": "Baseline kWh per production unit multiplied by current production, minus current kWh. No adjustment for product mix or operating conditions.",
        },
        "emissions": {
            "emissions_label": "CO2",
            "avoided": avoided,
            "factor_reference": factor_ref,
            "methodology": "Electricity reduction x applicable CEA grid factor for the current "
            "reporting period. No attribution of non-intervention effects.",
        },
        "financial": {
            "tariff_inr_per_kwh": payload.electricity_tariff_inr_per_kwh,
            "period_savings_inr": financial_savings,
            "annual_savings_inr": None,
            "basis": "Savings for the compared energy quantities; not annualized.",
        },
        "document_references": payload.document_references,
        "evidence_sources": evidence_sources,
        "verification_status": verification_status,
        "limitations": [
            "This is a before/after comparison, not a controlled measurement.",
            "Absolute avoided emissions are an unadjusted comparison, not proof of efficiency improvement.",
            "Operating conditions, production mix and weather are not normalized unless "
            "production-normalized intensity is shown.",
            "Not independently verified, certified, or eligible for carbon credits.",
            "Emission reduction is only reported where an applicable published factor exists.",
        ],
    }


def build_pdf(passport: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Carbon Reduction Proof Passport {passport['passport_id']}",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("CarbonLens MSME", styles["Title"]),
        Paragraph("Carbon Reduction Proof Passport", styles["Heading2"]),
        Paragraph(f"Passport ID: <b>{passport['passport_id']}</b>", styles["Normal"]),
        Paragraph(f"Created: {passport['created_at']}", styles["Normal"]),
        Spacer(1, 8),
    ]

    def table(rows):
        data = [[Paragraph(escape(str(a)), styles["BodyText"]), Paragraph(escape(str(b)), styles["BodyText"])] for a, b in rows]
        tbl = Table(data, colWidths=[62 * mm, 100 * mm])
        tbl.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d8d0")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef4f0")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        return tbl

    business = passport["business"]
    energy = passport["energy"]
    production = passport["production"]
    emissions = passport["emissions"]
    avoided = emissions.get("avoided") or {}

    story.append(Paragraph(escape(passport.get('data_mode','Business user-provided evidence')), styles['Heading3']))
    story.append(Paragraph("Business and intervention", styles["Heading3"]))
    story.append(
        table(
            [
                ("Business", business.get("name") or "Not recorded"),
                ("Intervention", passport["intervention"]["name"]),
                ("Equipment", passport["intervention"].get("equipment") or "Not recorded"),
                ("Investment (INR)", passport["intervention"].get("investment_inr") or "Not recorded"),
                ("Baseline period", passport["periods"]["baseline"]),
                ("Current period", passport["periods"]["current"]),
            ]
        )
    )
    story.append(Spacer(1, 8))
    story.append(Paragraph("Energy comparison", styles["Heading3"]))
    story.append(
        table(
            [
                ("Baseline electricity (kWh)", f"{energy['baseline_kwh']:,.2f}"),
                ("Current electricity (kWh)", f"{energy['current_kwh']:,.2f}"),
                ("Absolute change (kWh)", f"{energy['absolute_change_kwh']:,.2f}"),
                ("Change (%)", f"{energy['percent_change']:.2f}" if energy["percent_change"] is not None else "n/a"),
                ("Energy intensity change (%)", f"{production['intensity_change_percent']:.2f}" if production["intensity_change_percent"] is not None else "n/a"),
            ]
        )
    )
    story.append(Spacer(1, 8))
    story.append(Paragraph("Avoided emissions", styles["Heading3"]))
    story.append(
        table(
            [
                ("Reduction (kWh)", f"{avoided.get('reduction_kwh', 0):,.2f}"),
                ("Avoided CO2 (kg; electricity factor covers CO2 only)", f"{avoided['kg_co2e']:,.2f}" if avoided.get("kg_co2e") is not None else avoided.get("blocked") or "Not available"),
                ("Factor", (emissions.get("factor_reference") or {}).get("factor_id") or "Not available"),
                ("Factor source", (emissions.get("factor_reference") or {}).get("source_organization") or "Not available"),
                ("Methodology", emissions["methodology"]),
            ]
        )
    )
    story.append(Spacer(1, 8))
    story.append(Paragraph("Verification status and limitations", styles["Heading3"]))
    story.append(Paragraph(passport["verification_status"].replace("_", " ").title(), styles["Normal"]))
    for limitation in passport["limitations"]:
        story.append(Paragraph(f"• {limitation}", styles["Normal"]))

    story.append(Paragraph(escape(passport.get("efficiency_interpretation", "Production normalization unavailable.")), styles["BodyText"]))
    story.append(Paragraph("Evidence and calculation source", styles["Heading3"]))
    story.append(Paragraph("Calculation version: " + escape(passport.get("calculation_version", "legacy")), styles["BodyText"]))
    story.append(Paragraph("Input SHA-256: " + escape(passport.get("input_sha256", "Not recorded")), styles["BodyText"]))
    for reference in passport.get("document_references", []):
        story.append(Paragraph(escape(str(reference)), styles["BodyText"]))
    source = (emissions.get("factor_reference") or {}).get("source_url")
    if source:
        story.append(Paragraph(escape(source), styles["BodyText"]))
    story.append(Paragraph("Financial savings apply to the compared quantities and are not annualized.", styles["BodyText"]))
    document.build(story)
    return buffer.getvalue()
