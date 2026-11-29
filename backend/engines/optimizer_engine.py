"""Binary investment optimizer using scipy.optimize.milp.

The model is a small 0/1 knapsack with side constraints (budget, eligibility,
dependencies, mutual exclusion). It is a deterministic mathematical
optimization, not an ML prediction.
"""
from __future__ import annotations

from typing import Any

try:  # scipy is a required backend dependency, but keep a clear error if absent
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
except Exception:  # pragma: no cover
    np = None
    milp = None


def _value(project, key: str) -> float:
    value = getattr(project, key, None)
    return float(value) if value is not None else 0.0


def financial_metrics(project):
    gross = project.annual_savings_inr
    net = None if gross is None else gross * project.savings_multiplier - project.annual_maintenance_inr
    cost, life, rate = project.cost_inr, project.lifetime_years, project.discount_rate
    npv = discounted_payback = None
    if net is not None and cost is not None and life:
        cumulative = -cost
        if cost == 0: discounted_payback = 0
        for year in range(1, life + 1):
            flow = net / (1 + rate) ** year
            previous = cumulative
            cumulative += flow
            if discounted_payback is None and cumulative >= 0 and flow > 0:
                discounted_payback = year - 1 + (-previous / flow)
        npv = cumulative
    return {"annual_net_savings_inr": net, "npv_inr": npv,
        "discounted_payback_years": discounted_payback,
        "simple_payback_years": cost / net if cost is not None and net is not None and net > 0 else None,
        "annual_roi_percent": net / cost * 100 if cost and net is not None else None,
        "lifetime_years": life, "discount_rate": rate,
        "assumptions": "Constant annual savings and maintenance; no salvage value, tax or escalation."}


def optimize(payload) -> dict:
    projects = payload.projects
    if milp is None or np is None:
        raise RuntimeError("scipy is not installed; the optimizer is unavailable.")

    metrics = {p.project_id: financial_metrics(p) for p in projects}
    objective = payload.objective
    index = {p.project_id: i for i, p in enumerate(projects)}
    n = len(projects)

    eligible = []
    excluded_reasons: dict[str, str] = {}
    for project in projects:
        reason = None
        if not project.eligible:
            reason = "Marked ineligible."
        elif project.cost_inr is None:
            reason = "Investment cost is unavailable."
        elif objective == "max_carbon" and project.annual_carbon_reduction_kg is None:
            reason = "No applicable carbon estimate; excluded from a carbon objective."
        elif objective == "min_cost_target" and project.annual_carbon_reduction_kg is None:
            reason = "No applicable carbon estimate; cannot contribute to a carbon target."
        elif objective == "max_savings" and project.annual_savings_inr is None:
            reason = "No financial savings estimate; excluded from a financial objective."
        eligible.append(reason is None)
        if reason:
            excluded_reasons[project.project_id] = reason

    if not any(eligible):
        return {
            "status": "infeasible",
            "objective": objective,
            "message": "No eligible projects with the data required by this objective.",
            "selected": [],
            "excluded": [
                {"project_id": pid, "reason": reason}
                for pid, reason in excluded_reasons.items()
            ],
            "totals": None,
        }

    if objective == "max_savings":
        c = np.array(
            [-metrics[p.project_id]["annual_net_savings_inr"] if eligible[i] else 0.0 for i, p in enumerate(projects)],
            dtype=float,
        )
    elif objective == "max_carbon":
        c = np.array(
            [-_value(p, "annual_carbon_reduction_kg") if eligible[i] else 0.0 for i, p in enumerate(projects)],
            dtype=float,
        )
    else:
        c = np.array([_value(p, "cost_inr") if eligible[i] else 0.0 for i, p in enumerate(projects)], dtype=float)

    A_rows: list[list[float]] = []
    lb: list[float] = []
    ub: list[float] = []

    # budget
    A_rows.append([_value(p, "cost_inr") for p in projects])
    lb.append(-np.inf)
    ub.append(float(payload.budget_inr))

    # eligibility
    for i, allowed in enumerate(eligible):
        if not allowed:
            row = [0.0] * n
            row[i] = 1.0
            A_rows.append(row)
            lb.append(0.0)
            ub.append(0.0)

    # dependencies: x_i - x_j <= 0
    for i, project in enumerate(projects):
        for dependency in project.depends_on:
            j = index.get(dependency)
            if j is None:
                excluded_reasons[project.project_id] = f"Missing dependency '{dependency}'."
                row = [0.0] * n
                row[i] = 1.0
                A_rows.append(row)
                lb.append(0.0)
                ub.append(0.0)
                continue
            row = [0.0] * n
            row[i] = 1.0
            row[j] = -1.0
            A_rows.append(row)
            lb.append(-np.inf)
            ub.append(0.0)

    # mutual exclusion
    seen_pairs = set()
    for i, project in enumerate(projects):
        for other in project.mutually_exclusive_with:
            j = index.get(other)
            if j is None or i == j:
                continue
            pair = tuple(sorted((i, j)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            row = [0.0] * n
            row[i] = 1.0
            row[j] = 1.0
            A_rows.append(row)
            lb.append(-np.inf)
            ub.append(1.0)

    # Conservative treatment: projects sharing affected energy use cannot be added.
    groups = {}
    for i, project in enumerate(projects):
        if project.overlap_group:
            groups.setdefault(project.overlap_group, []).append(i)
    for members in groups.values():
        A_rows.append([1.0 if i in members else 0.0 for i in range(n)])
        lb.append(-np.inf)
        ub.append(1.0)

    # carbon target
    if objective == "min_cost_target":
        if not payload.target_carbon_reduction_kg:
            return {
                "status": "invalid_request",
                "objective": objective,
                "message": "target_carbon_reduction_kg is required for the minimum-cost objective.",
            }
        A_rows.append([_value(p, "annual_carbon_reduction_kg") for p in projects])
        lb.append(float(payload.target_carbon_reduction_kg))
        ub.append(np.inf)

    constraints = [LinearConstraint(np.array(A_rows), np.array(lb), np.array(ub))]
    result = milp(
        c=c,
        integrality=np.ones(n),
        bounds=Bounds(np.zeros(n), np.ones(n)),
        constraints=constraints,
    )

    if not result.success:
        return {
            "status": "infeasible",
            "objective": objective,
            "message": result.message,
            "selected": [],
            "excluded": [
                {"project_id": pid, "reason": reason}
                for pid, reason in excluded_reasons.items()
            ],
            "totals": None,
        }

    selected = []
    for i, project in enumerate(projects):
        if result.x[i] > 0.5:
            selected.append(
                {
                    "project_id": project.project_id,
                    "name": project.name,
                    "equipment_type": project.equipment_type,
                    "cost_inr": project.cost_inr,
                    "annual_energy_savings_kwh": project.annual_energy_savings_kwh,
                    "annual_savings_inr": project.annual_savings_inr,
                    "annual_carbon_reduction_kg": project.annual_carbon_reduction_kg,
                    "evidence_status": project.evidence_status,
                    "financial_metrics": metrics[project.project_id],
                    "selection_reason": "Selected by exact optimization under the stated budget and project constraints.",
                }
            )
        elif project.project_id not in excluded_reasons:
            excluded_reasons[project.project_id] = (
                "Not selected: budget or objective constraints."
            )

    total_cost = sum(item["cost_inr"] for item in selected)
    total_savings = None if any(item["annual_savings_inr"] is None for item in selected) else sum(item["annual_savings_inr"] for item in selected)
    total_net = None if any(item["financial_metrics"]["annual_net_savings_inr"] is None for item in selected) else sum(item["financial_metrics"]["annual_net_savings_inr"] for item in selected)
    total_energy = None if any(item["annual_energy_savings_kwh"] is None for item in selected) else sum(item["annual_energy_savings_kwh"] for item in selected)
    total_carbon = None if any(item["annual_carbon_reduction_kg"] is None for item in selected) else sum(item["annual_carbon_reduction_kg"] for item in selected)
    unused = payload.budget_inr - total_cost

    return {
        "status": "optimal",
        "evidence_mode": "published_case_demonstration" if any(p.project_id.startswith(('ref-', 'case-')) for p in projects) else "user_provided_scenario",
        "objective": objective,
        "message": "Optimal combination found for the stated budget and constraints.",
        "selected": selected,
        "excluded": [
            {"project_id": pid, "reason": reason} for pid, reason in excluded_reasons.items()
        ],
        "totals": {
            "investment_inr": total_cost,
            "unused_budget_inr": unused,
            "annual_savings_inr": total_savings,
            "annual_net_savings_inr": total_net,
            "annual_energy_savings_kwh": total_energy,
            "annual_carbon_reduction_kg": total_carbon,
            "annual_carbon_reduction_t": total_carbon / 1000.0 if total_carbon is not None else None,
            "simple_payback_years": (total_cost / total_net) if total_net is not None and total_net > 0 else None,
            "budget_used_percent": (total_cost / payload.budget_inr * 100) if payload.budget_inr else None,
        },
        "constraints": {
            "budget_inr": payload.budget_inr,
            "target_carbon_reduction_kg": payload.target_carbon_reduction_kg,
            "solver_status": int(result.status),
        },
        "disclaimer": "Reference scenario results based on the supplied project inputs. "
        "Not a guarantee of factory performance or financing approval.",
    }


def reference_projects() -> list[dict[str, Any]]:
    """Published intervention records, with carbon only where an electricity
    saving and a compatible grid factor exist."""
    from . import carbon_engine, data_registry as registry

    projects = []
    for row in registry.load_interventions():
        cost = row.get("capital_cost_inr")
        savings = row.get("annual_reported_savings_inr")
        energy = row.get("annual_energy_savings")
        unit = (row.get("energy_unit") or "").strip()
        try:
            cost = float(cost) if cost is not None else None
            savings = float(savings) if savings is not None else None
            energy = float(energy) if energy is not None else None
        except (TypeError, ValueError):
            cost = savings = energy = None

        carbon = None
        carbon_note = None
        if unit == "electricity_kWh" and energy is not None:
            factor = next(
                (
                    f
                    for f in registry.factors_by_activity().get("grid_electricity", [])
                    if f.is_available and f.reporting_year == "2025-26"
                ),
                None,
            )
            if factor:
                carbon = energy * float(factor.factor_value)
                carbon_note = f"{factor.factor_id} ({factor.reporting_year})"
            else:
                carbon_note = "No applicable grid factor."
        elif unit == "diesel_L":
            carbon_note = "Litre-based diesel is blocked: no verified density in the reference pack."
        elif unit == "fuel_tonne":
            carbon_note = "Fuel type is not recorded, so no fuel factor can be applied."

        projects.append(
            {
                "project_id": f"case-{row.get('case_id')}-{row.get('action', '').replace(' ', '-')}",
                "name": f"{row.get('action')} (case {row.get('case_id')})",
                "process": row.get("process"),
                "cost_inr": cost,
                "annual_savings_inr": savings,
                "annual_energy_savings": energy,
                "energy_unit": unit,
                "annual_carbon_reduction_kg": carbon,
                "carbon_note": carbon_note,
                "reported_payback_months": row.get("reported_payback_months"),
                "source_url": row.get("source_url"),
                "evidence_status": row.get("evidence_status"),
                "eligible": cost is not None and savings is not None,
            }
        )
    return projects
