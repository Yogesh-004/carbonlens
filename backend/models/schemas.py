from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel as PydanticBaseModel, ConfigDict, Field, model_validator


class BaseModel(PydanticBaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class BusinessCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sector: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=200)
    manufacturing_process: str | None = Field(default=None, max_length=120)
    production_unit: str | None = Field(default=None, max_length=30)
    msme_registration: str | None = Field(default=None, max_length=120)
    model_config = ConfigDict(str_strip_whitespace=True)


class BusinessRead(BusinessCreate):
    id: int
    created_at: Any | None = None
    model_config = ConfigDict(from_attributes=True)


class EquipmentCreate(BaseModel):
    equipment_type: str = Field(min_length=1, max_length=120)
    quantity: float | None = Field(default=None, ge=0)
    rated_power_kw: float | None = Field(default=None, ge=0)
    operating_hours_per_day: float | None = Field(default=None, ge=0, le=24)
    age_years: float | None = Field(default=None, ge=0)


class EquipmentRead(EquipmentCreate):
    id: int
    business_id: int
    model_config = ConfigDict(from_attributes=True)


class DocumentRead(BaseModel):
    id: int
    business_id: int
    filename: str
    status: str
    document_type: str | None = None
    document_number: str | None = None
    supplier_name: str | None = None
    invoice_date: str | None = None
    total_amount_inr: float | None = None
    extraction_source: str | None = None
    extraction_model: str | None = None
    extraction_warnings: list | None = None
    raw_extraction: dict | None = None
    confirmed_values: dict | None = None
    created_at: Any | None = None
    model_config = ConfigDict(from_attributes=True)


class LineItemIn(BaseModel):
    description: str | None = None
    activity_type: str | None = None
    quantity: float | None = None
    unit: str | None = None
    amount_inr: float | None = None
    fuel_type: str | None = None
    material_name: str | None = None


class ExtractRequest(BaseModel):
    document_id: int
    provider: Literal["local", "tinyllama", "ollama", "gemini", "manual"] = "tinyllama"
    language: str = "en"


class ExtractedDocument(BaseModel):
    """Shared provider contract. Unknown evidence fields are retained."""
    document_type: str = "unknown"
    document_number: str | None = None
    consumer_id: str | None = None
    supplier_name: str | None = None
    invoice_date: str | None = None
    billing_period_start: str | None = None
    billing_period_end: str | None = None
    total_amount_inr: float | None = Field(default=None, ge=0)
    energy_tariff: float | None = Field(default=None, ge=0)
    production_quantity: float | None = Field(default=None, ge=0)
    production_unit: str | None = None
    line_items: list[LineItemIn] = Field(default_factory=list)
    source_text: str | None = None
    source_page: int | None = None
    extraction_warnings: list[str] = Field(default_factory=list)
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)


class ConfirmRequest(BaseModel):
    document_id: int
    document_type: str | None = None
    document_number: str | None = None
    supplier_name: str | None = None
    invoice_date: str | None = None
    billing_period_start: str | None = None
    billing_period_end: str | None = None
    total_amount_inr: float | None = None
    energy_tariff: float | None = Field(
        default=None,
        ge=0,
        description="Tariff (INR/kWh) explicitly reviewed and confirmed by the user; "
        "stored in confirmed_values.energy_tariff. Omit to leave any extracted tariff unconfirmed.",
    )
    period: str | None = Field(default=None, description="Reporting period YYYY-MM")
    line_items: list[LineItemIn] = Field(default_factory=list)
    corrections: dict[str, Any] | None = None
    confirmed: bool = True
    production_quantity: float | None = Field(default=None, gt=0)
    production_unit: str | None = None


class ActivityCreate(BaseModel):
    business_id: int
    activity_type: str = Field(min_length=1, max_length=100)
    quantity: float
    unit: str = Field(min_length=1, max_length=30)
    period: str = Field(min_length=7, max_length=7)
    document_id: int | None = None
    amount_inr: float | None = None
    usage_purpose: str | None = None


class ActivityCorrection(BaseModel):
    quantity: float = Field(gt=0)


class ActivityRead(BaseModel):
    id: int
    business_id: int | None = None
    document_id: int | None = None
    activity_type: str
    period: str
    quantity: float
    unit: str
    amount_inr: float | None = None
    usage_purpose: str | None = None
    source_type: str | None = None
    validation_status: str | None = None
    validation_notes: list | None = None
    confirmed: bool | None = None
    model_config = ConfigDict(from_attributes=True)


class FactorRead(BaseModel):
    factor_id: str
    activity_type: str
    scope: int | None = None
    factor_value: float | None = None
    input_unit: str | None = None
    output_unit: str | None = None
    gas: str | None = None
    geography: str | None = None
    reporting_year: str | None = None
    source_organization: str | None = None
    source_document: str | None = None
    source_url: str | None = None
    source_reference: str | None = None
    version: str | None = None
    boundary: str | None = None
    verification_status: str | None = None
    available: bool
    notes: str | None = None


class CalculateRequest(BaseModel):
    business_id: int | None = None
    activity_id: int | None = None
    activity_type: str | None = None
    quantity: float | None = None
    unit: str | None = None
    period: str | None = None
    persist: bool = True


class ProductionCreate(BaseModel):
    business_id: int
    period: str = Field(min_length=7, max_length=7)
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=30)
    operating_hours: float | None = Field(default=None, ge=0)
    electricity_kwh: float | None = Field(default=None, ge=0)


class ProductionRead(BaseModel):
    id: int
    business_id: int
    period: str
    quantity: float
    unit: str
    operating_hours: float | None = None
    electricity_kwh: float | None = None
    model_config = ConfigDict(from_attributes=True)


class UnitConvertRequest(BaseModel):
    value: float
    from_unit: str
    to_unit: str


class ValidationRequest(BaseModel):
    business_id: int | None = None
    activity_type: str
    quantity: float | None = None
    unit: str | None = None
    period: str | None = None
    document_id: int | None = None


class RecommendationRequest(BaseModel):
    business_id: int | None = None
    industry: str = "textile"
    process: str | None = None
    equipment_type: str | None = None
    # Deprecated ambiguous field. Kept in the schema only so that legacy
    # callers receive a clear rejection instead of a silent misinterpretation
    # (e.g. 8 hours/day being read as 8 hours/year). Use the explicit fields.
    operating_hours: float | None = Field(default=None, ge=0, le=8760)
    annual_operating_hours: float | None = Field(
        default=None, ge=0, le=8760, description="Total operating hours per year (h/year)."
    )
    operating_hours_per_day: float | None = Field(
        default=None, ge=0, le=24, description="Operating hours per operating day (h/day)."
    )
    operating_days_per_year: float | None = Field(
        default=None, ge=0, le=365, description="Operating days per year (days/year)."
    )
    electricity_tariff_inr_per_kwh: float | None = Field(default=None, ge=0)
    budget_inr: float | None = Field(default=None, ge=0)
    existing_specs: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _operating_hours_must_be_explicit(self):
        if self.operating_hours is not None:
            raise ValueError(
                "operating_hours is ambiguous (per day or per year?) and is no longer accepted. "
                "Use annual_operating_hours for hours/year, or operating_hours_per_day together "
                "with operating_days_per_year."
            )
        if (
            self.annual_operating_hours is not None
            and self.operating_hours_per_day is not None
            and self.operating_days_per_year is not None
        ):
            derived = self.operating_hours_per_day * self.operating_days_per_year
            if abs(derived - self.annual_operating_hours) > 1e-6:
                raise ValueError(
                    "Conflicting operating-hours inputs: annual_operating_hours does not equal "
                    "operating_hours_per_day x operating_days_per_year. Provide one consistent "
                    "set of inputs rather than ambiguous combinations."
                )
        return self


class OptimizerProject(BaseModel):
    equipment_type: str | None = None
    project_id: str
    name: str
    cost_inr: float | None = Field(default=None, ge=0)
    annual_energy_savings_kwh: float | None = Field(default=None, ge=0)
    annual_savings_inr: float | None = Field(default=None, ge=0)
    annual_carbon_reduction_kg: float | None = Field(default=None, ge=0)
    annual_maintenance_inr: float = Field(default=0, ge=0)
    lifetime_years: int | None = Field(default=None, ge=1, le=100)
    discount_rate: float = Field(default=0, ge=0, le=1)
    savings_multiplier: float = Field(default=1, ge=0, le=3)
    scenario_basis: str | None = None
    overlap_group: str | None = None
    eligible: bool = True
    depends_on: list[str] = Field(default_factory=list)
    mutually_exclusive_with: list[str] = Field(default_factory=list)
    evidence_status: str | None = None


class OptimizerRequest(BaseModel):
    business_id: int | None = None
    budget_inr: float = Field(ge=0)
    objective: Literal["max_savings", "max_carbon", "min_cost_target"] = "max_savings"
    target_carbon_reduction_kg: float | None = Field(default=None, ge=0)
    projects: list[OptimizerProject] = Field(min_length=1)
    save_plan: bool = True

    @model_validator(mode="after")
    def unique_projects(self):
        for project in self.projects:
            if project.savings_multiplier != 1 and not project.scenario_basis:
                raise ValueError("A documented scenario basis is required for adjusted savings.")
        ids = [p.project_id for p in self.projects]
        if len(set(ids)) != len(ids):
            raise ValueError("Project IDs must be unique.")
        return self


class PassportRequest(BaseModel):
    implementation_id: int | None = None
    business_id: int | None = None
    business_name: str | None = None
    intervention_name: str
    intervention_details: str | None = None
    equipment: str | None = None
    baseline_period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    current_period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    baseline_energy_kwh: float = Field(ge=0)
    current_energy_kwh: float = Field(ge=0)
    baseline_production: float | None = Field(default=None, ge=0)
    current_production: float | None = Field(default=None, ge=0)
    production_unit: str | None = None
    investment_inr: float | None = Field(default=None, ge=0)
    expected_savings_inr: float | None = Field(default=None, ge=0)
    electricity_tariff_inr_per_kwh: float | None = Field(default=None, ge=0)
    document_references: list[str] = Field(default_factory=list)
    source_case_id: str | None = None


class FinanceCheckRequest(BaseModel):
    business_id: int | None = None
    msme_registration_available: bool = False
    business_information_complete: bool = False
    historical_energy_records: bool = False
    proposed_project: bool = False
    equipment_quotation: bool = False
    expected_savings_calculation: bool = False
    expected_energy_savings_percent: float | None = Field(default=None, ge=0, le=100)
    requested_amount_inr: float | None = Field(default=None, ge=0)

class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class ClaimBusinessRequest(BaseModel):
    business_id: int
    claim_code: str = Field(min_length=1, max_length=200)


class ImplementationRequest(BaseModel):
    plan_id: int
    status: Literal['planned','financing_preparation','approved_by_business','implementation_in_progress','implemented','awaiting_performance_evidence','evidence_available'] = 'planned'
    implementation_date: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    actual_cost_inr: float | None = Field(default=None, ge=0)
    intervention_confirmed: bool = False
    evidence_references: list[str] = Field(default_factory=list)
    operating_changes: str | None = None
    simulated: bool = False

    @model_validator(mode='after')
    def evidence_required(self):
        if self.implementation_date:
            from datetime import date
            date.fromisoformat(self.implementation_date)
        if self.status in ('implemented','awaiting_performance_evidence','evidence_available') and (not self.implementation_date or not self.intervention_confirmed):
            raise ValueError('Implementation date and intervention confirmation are required.')
        if self.status == 'evidence_available' and not self.evidence_references:
            raise ValueError('Evidence references are required.')
        return self
