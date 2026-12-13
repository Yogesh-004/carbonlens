import React, { useEffect, useState } from 'react';
import { api, downloadUrl } from '../api';
import {
  Badge,
  DataTable,
  Empty,
  Field,
  InfoNote,
  NumberInput,
  Panel,
  Select,
  Stat,
  TextInput,
  fmt,
  money,
  loadDraft,
  saveDraft,
  clearDraft,
} from '../components/ui.jsx';

const CURRENT_PERIOD = new Date().toISOString().slice(0, 7);

const EMPTY = {
  business_name: '',
  intervention_name: '',
  intervention_details: '',
  equipment: '',
  baseline_period: '2024-04',
  current_period: CURRENT_PERIOD,
  baseline_energy_kwh: '',
  current_energy_kwh: '',
  baseline_production: '',
  current_production: '',
  production_unit: 'kg',
  investment_inr: '',
  expected_savings_inr: '',
  electricity_tariff_inr_per_kwh: '',
  document_references: '',
  source_case_id: '',
};

export default function PassportPage({ business, onError, onNavigate }) {
  const draftKey = `cl-draft-passport-${business?.id || 'none'}`;
  const [form, setForm] = useState(() => loadDraft(draftKey, EMPTY));
  const [formErrors, setFormErrors] = useState({});
  // Restore this business's draft on switch; persist edits for the session.
  useEffect(() => { setForm(loadDraft(`cl-draft-passport-${business?.id || 'none'}`, EMPTY)); }, [business?.id]);
  useEffect(() => { saveDraft(draftKey, form); }, [form, business?.id]);
  const [cases, setCases] = useState([]);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [implementations,setImplementations]=useState([]);
  const [implementationId,setImplementationId]=useState('');
  const [baselineChoice,setBaselineChoice]=useState('');
  const [currentChoice,setCurrentChoice]=useState('');
  useEffect(()=>{if(business)api.implementations(business.id).then(setImplementations).catch(e=>onError(e.message));},[business?.id]);
  async function loadImplementedEvidence(){try {const values=await api.passportPrefill(business.id,{implementation_id:implementationId,baseline_period:baselineChoice,current_period:currentChoice});setForm({...EMPTY,...values,document_references:values.document_references.join(', ')});}catch(e){onError(e.message);}}

  const [evidence, setEvidence] = useState({ periods: [], passports: [] });

  useEffect(() => {
    setResult(null);
    setEvidence({ periods: [], passports: [] });
    if (business?.id) api.evidence(business.id).then(setEvidence).catch((err) => onError(err.message));
  }, [business?.id]);

  function loadRecordedPeriods() {
    const rows = evidence.periods;
    if (rows.length < 2) return;
    const before = rows.find(r=>r.period===baselineChoice), after = rows.find(r=>r.period===currentChoice);
    if(!before || !after) {onError('Select baseline and current reporting periods in the evidence section first.');return;}
    const sameUnit = before.production_unit === after.production_unit;
    setForm((current) => ({ ...current,
      baseline_period: before.period, current_period: after.period,
      baseline_energy_kwh: before.electricity_kwh, current_energy_kwh: after.electricity_kwh,
      baseline_production: sameUnit ? before.production_quantity ?? '' : '',
      current_production: sameUnit ? after.production_quantity ?? '' : '',
      production_unit: sameUnit ? before.production_unit || 'kg' : 'kg',
      source_case_id: '',
      document_references: [...before.activity_ids, ...after.activity_ids].map(id => `activity:${id}`).join(', '),
    }));
  }

  useEffect(() => {
    api.referenceCases().then((data) => setCases(data.cases || [])).catch((err) => onError(err.message));
  }, []);

  useEffect(() => {
    setForm((current) => ({
      ...current,
      business_name: business?.name || '',
      production_unit: business?.production_unit || 'kg',
    }));
  }, [business?.id]);

  function loadCase() {
    const row = cases[0];
    if (!row) return;
    setForm((current) => ({
      ...current,
      intervention_name: `Compressor overhaul (published case ${row.case_id})`,
      intervention_details: row.limitation,
      equipment: row.equipment,
      baseline_energy_kwh: Number(row.before_kwh_per_year),
      current_energy_kwh: Number(row.after_kwh_per_year),
      source_case_id: row.case_id,
      document_references: row.source_url,
    }));
  }

  async function submit(event) {
    event.preventDefault();
    const errs = {};
    const periodRe = /^\d{4}-(0[1-9]|1[0-2])$/;
    if (!form.intervention_name.trim()) errs.intervention_name = 'Intervention name is required.';
    if (!periodRe.test(form.baseline_period || '')) errs.baseline_period = 'Use YYYY-MM (e.g. 2025-04).';
    if (!periodRe.test(form.current_period || '')) errs.current_period = 'Use YYYY-MM (e.g. 2025-04).';
    if (form.baseline_energy_kwh === '' || Number.isNaN(Number(form.baseline_energy_kwh)) || Number(form.baseline_energy_kwh) < 0) errs.baseline_energy_kwh = 'Enter baseline electricity (kWh, 0 or more).';
    if (form.current_energy_kwh === '' || Number.isNaN(Number(form.current_energy_kwh)) || Number(form.current_energy_kwh) < 0) errs.current_energy_kwh = 'Enter current electricity (kWh, 0 or more).';
    setFormErrors(errs);
    if (Object.keys(errs).length) {
      requestAnimationFrame(() => document.querySelector('[aria-invalid="true"]')?.focus());
      return;
    }
    setBusy(true);
    try {
      const payload = {
        business_id: business?.id ?? null,
        implementation_id: form.implementation_id || null,
        business_name: form.business_name || business?.name || null,
        intervention_name: form.intervention_name,
        intervention_details: form.intervention_details || null,
        equipment: form.equipment || null,
        baseline_period: form.baseline_period,
        current_period: form.current_period,
        baseline_energy_kwh: Number(form.baseline_energy_kwh),
        current_energy_kwh: Number(form.current_energy_kwh),
        baseline_production:
          form.baseline_production === '' ? null : Number(form.baseline_production),
        current_production:
          form.current_production === '' ? null : Number(form.current_production),
        production_unit: form.production_unit || null,
        investment_inr: form.investment_inr === '' ? null : Number(form.investment_inr),
        expected_savings_inr:
          form.expected_savings_inr === '' ? null : Number(form.expected_savings_inr),
        electricity_tariff_inr_per_kwh:
          form.electricity_tariff_inr_per_kwh === ''
            ? null
            : Number(form.electricity_tariff_inr_per_kwh),
        document_references: form.document_references
          ? form.document_references.split(',').map((item) => item.trim()).filter(Boolean)
          : [],
        source_case_id: form.source_case_id || null,
      };
      setResult(await api.generatePassport(payload));
      clearDraft(draftKey);
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const avoided = result?.emissions?.avoided;

  return (
    <>
      <Panel title="Use implementation evidence" subtitle="Choose periods around the intervention timeline. A proposal alone does not establish realized savings.">
      <div className="form-grid"><Field label="Implemented intervention"><Select value={implementationId} onChange={setImplementationId} options={[{value:'',label:'Select implementation'},...implementations.map(r=>({value:String(r.id),label:`Plan ${r.plan_id}: ${r.status.replaceAll('_',' ')} (${r.implementation_date||'pending'})`}))]}/></Field>
      <Field label="Evidence baseline period"><Select value={baselineChoice} onChange={setBaselineChoice} options={[{value:'',label:'Choose baseline'},...evidence.periods.map(r=>({value:r.period,label:r.period}))]}/></Field>
      <Field label="Evidence current period"><Select value={currentChoice} onChange={setCurrentChoice} options={[{value:'',label:'Choose current'},...evidence.periods.map(r=>({value:r.period,label:r.period}))]}/></Field>
      <button disabled={!implementationId||!baselineChoice||!currentChoice} onClick={loadImplementedEvidence}>Retrieve linked evidence</button></div>
      <p>If post-investment records are missing, return after uploading and confirming them. Financing preparation remains available now.</p>
      </Panel>

      <Panel title="Saved business evidence" subtitle="Use the latest two recorded electricity periods, or reopen a saved passport.">
        <button type="button" disabled={evidence.periods.length < 2} onClick={loadRecordedPeriods}>Use recorded periods</button>
        {evidence.periods.length < 2 && <p>Record electricity for at least two months in Documents to compare actual business activity.</p>}
        {evidence.passports.map(record => <button type="button" className="secondary" key={record.passport_id} onClick={() => setResult(record)}>{record.passport_id}</button>)}
      </Panel>
      <Panel
        title="Before / after evidence"
        subtitle="Produces an evidence record with explicit limitations. It is not a certified carbon credit."
        actions={
          cases.length > 0 && (
            <button type="button" className="secondary" onClick={loadCase}>
              Load published case
            </button>
          )
        }
      >
        <form className="form-grid" onSubmit={submit}>
          <Field label="Business name">
            <TextInput value={form.business_name} onChange={(value) => setForm({ ...form, business_name: value })} />
          </Field>
          <Field label="Intervention" error={formErrors.intervention_name}>
            <TextInput required value={form.intervention_name} onChange={(value) => setForm({ ...form, intervention_name: value })} />
          </Field>
          <Field label="Equipment">
            <TextInput value={form.equipment} onChange={(value) => setForm({ ...form, equipment: value })} />
          </Field>
          <Field label="Details">
            <TextInput value={form.intervention_details} onChange={(value) => setForm({ ...form, intervention_details: value })} />
          </Field>
          <Field label="Baseline period" hint="YYYY-MM" error={formErrors.baseline_period}>
            <TextInput required value={form.baseline_period} onChange={(value) => setForm({ ...form, baseline_period: value })} />
          </Field>
          <Field label="Current period" hint="YYYY-MM" error={formErrors.current_period}>
            <TextInput required value={form.current_period} onChange={(value) => setForm({ ...form, current_period: value })} />
          </Field>
          <Field label="Baseline electricity (kWh)" error={formErrors.baseline_energy_kwh}>
            <NumberInput required min={0} step="any" value={form.baseline_energy_kwh} onChange={(value) => setForm({ ...form, baseline_energy_kwh: value })} />
          </Field>
          <Field label="Current electricity (kWh)" error={formErrors.current_energy_kwh}>
            <NumberInput required min={0} step="any" value={form.current_energy_kwh} onChange={(value) => setForm({ ...form, current_energy_kwh: value })} />
          </Field>
          <Field label="Baseline production">
            <NumberInput min={0} step="any" value={form.baseline_production} onChange={(value) => setForm({ ...form, baseline_production: value })} />
          </Field>
          <Field label="Current production">
            <NumberInput min={0} step="any" value={form.current_production} onChange={(value) => setForm({ ...form, current_production: value })} />
          </Field>
          <Field label="Production unit">
            <TextInput value={form.production_unit} onChange={(value) => setForm({ ...form, production_unit: value })} />
          </Field>
          <Field label="Investment (INR)">
            <NumberInput min={0} step="any" value={form.investment_inr} onChange={(value) => setForm({ ...form, investment_inr: value })} />
          </Field>
          <Field label="Expected savings (INR/yr)">
            <NumberInput min={0} step="any" value={form.expected_savings_inr} onChange={(value) => setForm({ ...form, expected_savings_inr: value })} />
          </Field>
          <Field label="Tariff (INR/kWh)">
            <NumberInput min={0} step="any" value={form.electricity_tariff_inr_per_kwh} onChange={(value) => setForm({ ...form, electricity_tariff_inr_per_kwh: value })} />
          </Field>
          <Field label="Source case ID">
            <Select
              value={form.source_case_id}
              onChange={(value) => setForm({ ...form, source_case_id: value })}
              options={[{ value: '', label: 'None' }, ...cases.map((row) => ({ value: row.case_id, label: `Case ${row.case_id}` }))]}
            />
          </Field>
          <Field label="Document references" hint="Comma separated">
            <TextInput value={form.document_references} onChange={(value) => setForm({ ...form, document_references: value })} />
          </Field>
          <div className="form-actions">
            <button type="submit" disabled={busy}>
              {busy ? 'Generating…' : 'Generate passport'}
            </button>
          </div>
        </form>
        <InfoNote tone="warn">
          The published case has no paired production history. Loading it fills energy values only;
          you must choose reporting periods and confirm that the comparison is meaningful.
        </InfoNote>
      </Panel>

      {cases.length > 0 && (
        <Panel title="Published reference case" subtitle="Reported, not independently verified.">
          <DataTable
            rowKey={(row) => `${row.case_id}-${row.equipment}`}
            rows={cases}
            columns={[
              { key: 'case_id', label: 'Case' },
              { key: 'equipment', label: 'Equipment' },
              { key: 'before_kwh_per_year', label: 'Before kWh/yr', render: (row) => fmt(row.before_kwh_per_year, 0) },
              { key: 'after_kwh_per_year', label: 'After kWh/yr', render: (row) => fmt(row.after_kwh_per_year, 0) },
              { key: 'limitation', label: 'Limitation' },
            ]}
          />
        </Panel>
      )}

      {result && (
        <Panel
          title={`Passport ${result.passport_id}`}
          subtitle={`Created ${result.created_at}`}
          actions={
            <a className="button-link" href={downloadUrl(`/api/reports/${result.passport_id}`)}>
              Download PDF
            </a>
          }
        >
          <div className="stat-grid">
            <Stat label="Energy change" value={`${fmt(result.energy.absolute_change_kwh, 0)} kWh`} hint={`${fmt(result.energy.percent_change, 2)}%`} tone={result.energy.absolute_change_kwh < 0 ? 'good' : 'warn'} />
            <Stat label="Estimated avoided CO2" value={avoided?.kg_co2e != null ? `${fmt(avoided.kg_co2e / 1000, 3)} tCO₂` : 'Unavailable'} hint={avoided?.blocked || ''} />
            <Stat label="Savings for compared period" value={result.financial.period_savings_inr != null ? money(result.financial.period_savings_inr) : '—'} hint={result.financial.tariff_inr_per_kwh ? `@ ₹${result.financial.tariff_inr_per_kwh}/kWh; not annualized` : 'No tariff'} />
            <Stat label="Verification" value={result.verification_status.replaceAll('_', ' ')} tone="warn" />
            <Stat label="Absolute emissions change" value={result.emissions?.signed_change_kg_co2 != null ? `${fmt(result.emissions.signed_change_kg_co2, 1)} kg CO2` : 'Unavailable'} hint={result.emissions?.direction ? `Direction: ${result.emissions.direction}` : ''} tone={result.emissions?.direction === 'reduction' ? 'good' : 'warn'} />
          </div>
          {result.carbon_accounting && (
            <div>
              <h3>Emissions by scope (stored inventory)</h3>
              <ul className="kv">
                {(result.carbon_accounting.by_scope_detail || []).map((entry) => (
                  <li key={entry.scope_label}><span>{entry.scope_label} ({entry.emissions_label})</span><strong>{fmt(entry.kg, 2)} kg {entry.emissions_label.replace('2', '₂')}</strong></li>
                ))}
              </ul>
              <p className="muted small">Coverage: {result.carbon_accounting.coverage?.calculated} of {result.carbon_accounting.coverage?.activities} activities calculated; {result.carbon_accounting.coverage?.blocked} blocked/excluded (never counted as zero).</p>
            </div>
          )}
          {result.energy_production && (
            <p className="muted small">
              Baseline record: {result.energy_production.baseline?.available ? `${fmt(result.energy_production.baseline.electricity_kwh, 0)} kWh confirmed` : 'unavailable in stored records'} · Current record: {result.energy_production.current?.available ? `${fmt(result.energy_production.current.electricity_kwh, 0)} kWh confirmed` : 'unavailable in stored records'}.
            </p>
          )}
          <ul className="kv">
            <li><span>Interpretation</span><strong>{result.efficiency_interpretation}</strong></li>
              <li><span>Baseline intensity</span><strong>{result.production.baseline_intensity_kwh_per_unit != null ? `${fmt(result.production.baseline_intensity_kwh_per_unit, 4)} kWh/${result.production.unit || 'unit'}` : '—'}</strong></li>
            <li><span>Current intensity</span><strong>{result.production.current_intensity_kwh_per_unit != null ? `${fmt(result.production.current_intensity_kwh_per_unit, 4)} kWh/${result.production.unit || 'unit'}` : '—'}</strong></li>
            <li><span>Factor used</span><strong>{result.emissions.factor_reference?.factor_id || 'None'}</strong></li>
            <li><span>Factor source</span><strong>{result.emissions.factor_reference?.source_organization || '—'}</strong></li>
          </ul>
          <p className="formula">{result.emissions.methodology}</p>
          <div data-testid="passport-evidence"><h3>Evidence sources</h3><ul>{result.document_references.map((reference,index) => <li key={index}>{reference}</li>)}</ul>{result.emissions.factor_reference?.source_url && <a href={result.emissions.factor_reference.source_url} target="_blank" rel="noreferrer">Published emission factor source</a>}</div>
          <div className="limitations">
            <h3>Limitations</h3>
            <ul>{result.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        </Panel>
      )}

      {!result && <Panel title="Generated record"><Empty title="No passport generated yet" /></Panel>}
      <button onClick={()=>onNavigate("finance")}>Prepare My Green Finance Documents</button>
    </>
  );
}
