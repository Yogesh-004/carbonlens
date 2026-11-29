"""Render-only QA fixture, not application data or training input."""
from pathlib import Path
from backend.engines.passport_engine import generate, build_pdf
from backend.models.schemas import PassportRequest

output = Path('tmp/pdfs')
output.mkdir(parents=True, exist_ok=True)
record = generate(PassportRequest(
    business_name='Report layout test', intervention_name='Motor <replacement> & controls',
    baseline_period='2025-04', current_period='2025-05',
    baseline_energy_kwh=1000, current_energy_kwh=800,
    baseline_production=200, current_production=200, production_unit='kg',
    electricity_tariff_inr_per_kwh=8, document_references=['activity:1', 'activity:2']))
(output / 'layout-test.pdf').write_bytes(build_pdf(record))
print('PDF QA fixture saved to tmp/pdfs/layout-test.pdf')
