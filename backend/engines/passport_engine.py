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

    # Signed emissions change (positive = increase). The avoided-emissions
    # block above keeps its legacy shape for reductions; increases are
    # reported here honestly instead of being clamped to "no reduction".
    if factor_ref is None:
        factor_ref = _factor_reference(payload.current_period)
    signed_change_kg = None
    signed_blocked = None
    if absolute_change != 0:
        probe = carbon_engine.calculate(
            "grid_electricity", abs(absolute_change), "kWh", payload.current_period
        )
        if probe.status == "calculated" and probe.kg_co2e is not None:
            signed_change_kg = probe.kg_co2e if absolute_change > 0 else -probe.kg_co2e
        else:
            signed_blocked = probe.block_reason
    direction = (
        "reduction" if absolute_change < 0 else ("increase" if absolute_change > 0 else "no_change")
    )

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
            "signed_change_kg_co2": signed_change_kg,
            "signed_change_blocked": signed_blocked,
            "absolute_reduction_kg": (-signed_change_kg if signed_change_kg is not None else None),
            "direction": direction,
            "factor_reference": factor_ref,
            "methodology": "Electricity reduction x applicable CEA grid factor for the current "
            "reporting period. No attribution of non-intervention effects.",
        },
        "classification": {
            "avoided_classification": "calculated_estimate_from_supplied_quantities",
            "independently_verified": False,
            "measurement_basis": "User-supplied quantities, or linked confirmed records where implementation evidence is used.",
            "comparability": {
                "periods_ordered": payload.baseline_period < payload.current_period,
                "production_comparable": baseline_intensity is not None,
                "note": "Percentage change is null for a zero baseline; intensity change is separate from absolute energy change.",
            },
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
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("PassportTitle", parent=styles["Title"], fontSize=19, leading=23, spaceAfter=4)
    h1 = ParagraphStyle("Section", parent=styles["Heading2"], fontSize=13, leading=16, spaceBefore=10, spaceAfter=5, textColor=colors.HexColor("#14532d"))
    body = ParagraphStyle("CellBody", parent=styles["BodyText"], fontSize=9.5, leading=13)
    cell = ParagraphStyle("Cell", parent=body, fontSize=9, leading=12)
    small = ParagraphStyle("Small", parent=body, fontSize=8.5, leading=11, textColor=colors.HexColor("#44554c"))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#5a6b61"))
        canvas.drawString(18 * mm, 12 * mm, "CarbonLens MSME - Carbon & Sustainability Performance Passport")
        canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"Page {canvas.getPageNumber()}")
        canvas.setStrokeColor(colors.HexColor("#c9d8d0"))
        canvas.line(18 * mm, 15 * mm, A4[0] - 18 * mm, 15 * mm)
        canvas.restoreState()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"CarbonLens MSME Carbon Passport {passport['passport_id']}",
    )

    def num(value, digits=2):
        if value is None:
            return "Not available"
        try:
            return f"{float(value):,.{digits}f}"
        except (TypeError, ValueError):
            return escape(str(value))

    def text(value, fallback="Not recorded"):
        return escape(str(value)) if value not in (None, "") else fallback

    def table(rows, widths=(58 * mm, 116 * mm), header=False):
        data = []
        for index, (a, b) in enumerate(rows):
            first_style = cell if header and index == 0 else styles["BodyText"]
            data.append([Paragraph(escape(str(a)), first_style),
                         Paragraph(escape(str(b)), cell)])
        tbl = Table(data, colWidths=list(widths), repeatRows=1 if header else 0)
        commands = [
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d8d0")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        if header:
            commands.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dcebe2")))
        else:
            commands.append(("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef4f0")))
        tbl.setStyle(TableStyle(commands))
        return tbl

    business = passport.get("business") or {}
    profile = passport.get("business_profile") or {}
    energy = passport.get("energy") or {}
    production = passport.get("production") or {}
    emissions = passport.get("emissions") or {}
    avoided = emissions.get("avoided") or {}
    accounting = passport.get("carbon_accounting") or {}
    energy_production = passport.get("energy_production") or {}
    finance_summary = passport.get("finance_readiness_summary") or {}
    periods = passport.get("periods") or {}

    story = []
    story.append(Paragraph("CarbonLens MSME", ParagraphStyle("Kicker", parent=body, fontSize=10, textColor=colors.HexColor("#1c6b52"))))
    story.append(Paragraph("Carbon &amp; Sustainability Performance Passport", title_style))
    story.append(Paragraph(f"Passport ID: <b>{escape(str(passport.get('passport_id', '')))}</b>", body))
    story.append(Paragraph(f"Generated: {text(passport.get('created_at'))}", body))
    story.append(Paragraph(escape(str(passport.get("data_mode", "Business user-provided evidence"))), body))
    story.append(Paragraph("This document is an evidence-backed performance summary generated from recorded inputs. "
                           "It is not a certificate and is Not independently verified, certified, or legally compliant.", body))
    story.append(Spacer(1, 4))

    story.append(Paragraph("1. Business profile and reporting period", h1))
    story.append(table([
        ("Business", business.get("name") or profile.get("name") or "Not recorded"),
        ("Industry / sector", profile.get("sector") or "Not recorded"),
        ("Sub-industry / process", profile.get("manufacturing_process") or "Not recorded"),
        ("Location", profile.get("location") or "Not recorded"),
        ("Production unit", production.get("unit") or profile.get("production_unit") or "Not recorded"),
        ("Baseline period", periods.get("baseline") or "Not recorded"),
        ("Current period", periods.get("current") or "Not recorded"),
    ]))

    story.append(Paragraph("2. Reporting period and methodology", h1))
    story.append(Paragraph(escape(str(emissions.get("methodology", "Electricity change x applicable CEA grid factor."))), body))
    story.append(Paragraph("Comparison uses the baseline and current reporting periods stated above. "
                           "Absolute energy/emissions change and production-normalized intensity change are reported separately. "
                           "Unavailable values are shown as Not available and are never replaced with zero.", body))

    story.append(Paragraph("3. Executive summary", h1))
    story.append(table([
        ("Energy change (kWh)", num(energy.get("absolute_change_kwh"))),
        ("Energy change (%)", num(energy.get("percent_change"))),
        ("Emissions direction", text(emissions.get("direction"))),
        ("Signed emissions change (kg CO2)", num(emissions.get("signed_change_kg_co2"))),
        ("Avoided emissions (kg CO2)", num(avoided.get("kg_co2e")) if avoided.get("kg_co2e") is not None else (avoided.get("blocked") or "Not available")),
        ("Intensity change (%)", num(production.get("intensity_change_percent"))),
        ("Verification status", str(passport.get("verification_status", "")).replace("_", " ").title()),
    ]))

    story.append(Paragraph("4. Energy consumption", h1))
    story.append(table([
        ("Baseline electricity (kWh)", num(energy.get("baseline_kwh"))),
        ("Current electricity (kWh)", num(energy.get("current_kwh"))),
        ("Absolute change (kWh)", num(energy.get("absolute_change_kwh"))),
        ("Reduction (kWh, if any)", num(energy.get("reduction_kwh"))),
    ]))
    story.append(Spacer(1, 2))
    story.append(Paragraph("5. Scope-wise carbon emissions", h1))
    if accounting.get("by_scope_detail"):
        rows = [("Scope", "Emissions")]
        for entry in accounting["by_scope_detail"]:
            rows.append((f"{entry.get('scope_label')} ({entry.get('emissions_label')})",
                         f"{num(entry.get('kg'))} kg {entry.get('emissions_label')} ({num(entry.get('t'), 4)} t)"))
        rows.append(("Coverage", f"{accounting.get('coverage', {}).get('calculated', 'Not available')} of {accounting.get('coverage', {}).get('activities', 'Not available')} activities calculated; {accounting.get('coverage', {}).get('blocked', 'Not available')} blocked/excluded"))
        story.append(table(rows, header=True))
        story.append(Paragraph(escape(str(accounting.get("note", ""))), small))
    else:
        story.append(table([
            ("Scope of electricity factor", "Scope 2 (grid electricity)"),
            ("Avoided emissions (kg; electricity factor covers CO2 only)", f"{avoided['kg_co2e']:,.2f}" if avoided.get("kg_co2e") is not None else avoided.get("blocked") or "Not available"),
            ("Factor", (emissions.get("factor_reference") or {}).get("factor_id") or "Not available"),
            ("Factor source", (emissions.get("factor_reference") or {}).get("source_organization") or "Not available"),
        ]))
    story.append(Paragraph("Scope 3 is included only where a verified factor and calculated rows exist in the stored inventory above; "
                           "unavailable Scope 3 factors are listed under coverage and limitations, not estimated.", small))

    story.append(Paragraph("6. Energy intensity and production", h1))
    story.append(table([
        ("Baseline production", f"{num(production.get('baseline'))} {production.get('unit') or ''}".strip()),
        ("Current production", f"{num(production.get('current'))} {production.get('unit') or ''}".strip()),
        ("Baseline intensity (kWh/unit)", num(production.get("baseline_intensity_kwh_per_unit"), 4)),
        ("Current intensity (kWh/unit)", num(production.get("current_intensity_kwh_per_unit"), 4)),
        ("Intensity change (%)", num(production.get("intensity_change_percent"))),
        ("Production-normalized saving (kWh)", num(production.get("production_normalized_saving_kwh"))),
    ]))

    story.append(Paragraph("7. Baseline-versus-actual impact", h1))
    story.append(table([
        ("Absolute emissions reduction (kg CO2)", num(emissions.get("absolute_reduction_kg"))),
        ("Direction", text(emissions.get("direction"), "Not available")),
        ("Absolute energy change (kWh)", num(energy.get("absolute_change_kwh"))),
        ("Energy change (%)", num(energy.get("percent_change"))),
        ("Interpretation", passport.get("efficiency_interpretation") or "Production normalization unavailable."),
    ]))
    story.append(Paragraph("A positive absolute reduction means current emissions are lower than baseline. A negative value is an increase and is shown as signed change above.", small))

    story.append(Paragraph("8. Implemented investments", h1))
    intervention = passport.get("intervention") or {}
    story.append(table([
        ("Intervention", intervention.get("name") or "Not recorded"),
        ("Equipment", intervention.get("equipment") or "Not recorded"),
        ("Investment (INR)", num(intervention.get("investment_inr"), 0) if intervention.get("investment_inr") is not None else "Not recorded"),
        ("Expected savings (INR/yr, supplied)", num(intervention.get("expected_savings_inr"), 0) if intervention.get("expected_savings_inr") is not None else "Not recorded"),
        ("Implementation record", str(passport.get("implementation_id")) if passport.get("implementation_id") else "Not linked"),
        ("Classification", "User-reported / calculated comparison; not independently verified"),
    ]))

    story.append(Paragraph("9. Evidence and provenance", h1))
    provenance = passport.get("evidence_provenance") or []
    if provenance:
        for entry in provenance:
            story.append(Paragraph(f"{escape(str(entry.get('reference')))} - {escape(str(entry.get('status')))}", body))
    for reference in passport.get("document_references", []) or []:
        story.append(Paragraph(escape(str(reference)), body))
    story.append(table([
        ("Calculation version", passport.get("calculation_version") or "legacy"),
        ("Input SHA-256", passport.get("input_sha256") or "Not recorded"),
        ("Calculation timestamp", passport.get("created_at") or "Not recorded"),
        ("Factor", (emissions.get("factor_reference") or {}).get("factor_id") or "Not available"),
        ("Factor source", (emissions.get("factor_reference") or {}).get("source_organization") or "Not available"),
        ("Formula", avoided.get("formula") or emissions.get("methodology") or "Not available"),
    ]))
    source = (emissions.get("factor_reference") or {}).get("source_url")
    if source:
        story.append(Paragraph(escape(str(source)), small))

    story.append(Paragraph("10. Data coverage and limitations", h1))
    if accounting.get("coverage"):
        cov = accounting["coverage"]
        story.append(table([
            ("Calculated activities", str(cov.get("calculated", "Not available"))),
            ("Total activities", str(cov.get("activities", "Not available"))),
            ("Blocked activities", str(cov.get("blocked", "Not available"))),
            ("Calculated fraction", num(cov.get("calculated_fraction"), 4) if cov.get("calculated_fraction") is not None else "Not available"),
        ]))
    story.append(Paragraph(escape(str(passport.get("verification_status", "")).replace("_", " ").title()), body))
    for limitation in passport.get("limitations", []) or []:
        story.append(Paragraph(f"- {escape(str(limitation))}", body))
    story.append(Paragraph("Financial savings apply to the compared quantities and are not annualized unless stated.", small))

    if finance_summary:
        story.append(Paragraph("11. Green finance readiness summary", h1))
        story.append(table([
            ("Documentation completeness (%)", num(finance_summary.get("completeness_percent"), 0)),
            ("Available documents", "; ".join(str(x) for x in (finance_summary.get("available_documents") or [])) or "None recorded"),
            ("Missing documents", "; ".join(str(x) for x in (finance_summary.get("missing_documents") or [])) or "None"),
        ]))
        story.append(Paragraph(escape(str(finance_summary.get("note", "Documentation completeness only; not a loan approval probability."))), small))

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
