import React, { useState, useEffect } from 'react';
import { api } from '../api';
import {
  Badge,
  Empty,
  Field,
  InfoNote,
  NumberInput,
  Panel,
  Select,
  TextInput,
  fmt,
  money,
} from '../components/ui.jsx';

const EQUIPMENT = ['lighting', 'motor', 'compressor', 'pump', 'fan', 'boiler', 'stenter', 'distribution', 'solar', 'general'];
const SPEC_FIELDS = [
  ['quantity', 'Light quantity'],
  ['old_w', 'Existing lamp watts'],
  ['new_w', 'Proposed lamp watts'],
  ['before_kw', 'Measured before kW'],
  ['after_kw', 'Measured after kW'],
  ['shaft_kw', 'Motor shaft load kW'],
  ['old_efficiency', 'Existing efficiency (0-1)'],
  ['new_efficiency', 'Proposed efficiency (0-1)'],
  ['self_consumed_kwh', 'Self-consumed solar kWh/yr'],
  ['power_factor_penalty_inr_per_year', 'PF penalty INR/yr'],
  ['investment_cost_inr', 'Quoted investment INR'],
  ['annual_hours', 'Annual operating hours'],
];

const EMPTY = {
  industry: 'textile',
  process: 'knitting',
  equipment_type: 'lighting',
  annual_operating_hours: '',
  operating_hours_per_day: '',
  operating_days_per_year: '',
  electricity_tariff_inr_per_kwh: '',
  budget_inr: '',
};

export default function Recommendations({ business, workflow, onError, onNavigate }) {
  const [form, setForm] = useState(EMPTY);
  const [specs, setSpecs] = useState({});
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [observations,setObservations]=useState([]);
  const [savedMessage,setSavedMessage]=useState('');
  const [prefillNote,setPrefillNote]=useState('');
  useEffect(()=>{if(business) api.analyze(business.id).then(setObservations).catch(e=>onError(e.message));},[business?.id]);
  async function selectOpportunity(row) {try {await api.selectRecommendation(business.id,row.recommendation_id||row.id);setSavedMessage('Opportunity added to your investment plan.');}catch(e){onError(e.message);}}
  function fillExample(){setForm({...form,equipment_type:'lighting',annual_operating_hours:2000,electricity_tariff_inr_per_kwh:8});setSpecs({quantity:10,old_w:60,new_w:9,investment_cost_inr:10000});}


  useEffect(() => {
    setForm({...EMPTY, industry: business?.sector || '', process: business?.manufacturing_process || ''});
    setSpecs({}); setResult(null); setPrefillNote('');
    if(business) Promise.all([api.evidence(business.id),api.equipment(business.id)]).then(([context,equipment])=>{
      const tariff=context.tariff_candidates?.at(-1);
      if(tariff) {
        // Pre-fill only an empty field; never overwrite a user-entered value.
        setForm(current=>current.electricity_tariff_inr_per_kwh===''?{...current,electricity_tariff_inr_per_kwh:tariff.value}:current);
        setPrefillNote(tariff.category==='user_provided'
          ? `Tariff pre-filled from confirmed document #${tariff.document_id} (${tariff.verification_status}). Review before submitting.`
          : `Tariff candidate from extracted document #${tariff.document_id} — extracted, unconfirmed. Review it; it is not treated as verified until you submit it.`);
      }
      const lighting=equipment.find(e=>e.equipment_type.toLowerCase()==='lighting');
      if(lighting) {
        setSpecs(current=>({
          ...current,
          ...(current.quantity==null||current.quantity==='' ? {quantity:lighting.quantity ?? ''} : {}),
          ...(current.old_w==null||current.old_w==='' ? {old_w:lighting.rated_power_kw!=null?lighting.rated_power_kw*1000:''} : {}),
        }));
        if(lighting.operating_hours_per_day!=null) setForm(current=>current.operating_hours_per_day===''?{...current,operating_hours_per_day:lighting.operating_hours_per_day}:current);
      }
    }).catch(e=>onError(e.message));
  }, [business?.id]);

  async function loadContext() {
    try {
      const context = await api.evidence(business.id);
      const tariff = context.tariff_candidates?.at(-1);
      if (!tariff) { setPrefillNote('No tariff candidate found in confirmed documents.'); return; }
      setForm(current => {
        if (current.electricity_tariff_inr_per_kwh !== '' && Number(current.electricity_tariff_inr_per_kwh) !== Number(tariff.value)) {
          setPrefillNote(`Kept your entered tariff; document candidate (${tariff.value} INR/kWh, ${tariff.verification_status}) was not applied over it.`);
          return current;
        }
        return {...current, electricity_tariff_inr_per_kwh: tariff.value};
      });
      setPrefillNote(tariff.category==='user_provided'
        ? `Tariff from confirmed document #${tariff.document_id} (${tariff.verification_status}). Review before submitting.`
        : `Extracted tariff candidate from document #${tariff.document_id} — unconfirmed, review before relying on it.`);
    } catch (err) { onError(err.message); }
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const payload = {
        business_id: business?.id ?? null,
        industry: form.industry,
        process: form.process,
        equipment_type: form.equipment_type,
        annual_operating_hours: form.annual_operating_hours === '' ? null : Number(form.annual_operating_hours),
        operating_hours_per_day: form.operating_hours_per_day === '' ? null : Number(form.operating_hours_per_day),
        operating_days_per_year: form.operating_days_per_year === '' ? null : Number(form.operating_days_per_year),
        electricity_tariff_inr_per_kwh:
          form.electricity_tariff_inr_per_kwh === '' ? null : Number(form.electricity_tariff_inr_per_kwh),
        budget_inr: form.budget_inr === '' ? null : Number(form.budget_inr),
        existing_specs: Object.fromEntries(
          Object.entries(specs).filter(([, value]) => value !== '' && value !== undefined),
        ),
      };
      setResult(await api.recommendations(payload));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Panel title="Recommended next actions" subtitle="Automatically derived from this business's confirmed records. Observations are not equipment diagnoses." actions={<button type="button" className="secondary" onClick={()=>business&&api.analyze(business.id).then(setObservations).catch(e=>onError(e.message))}>Refresh observations</button>}>
      {observations.filter(r=>!r.stale).length===0?<p>Confirm a bill to receive evidence-based investigations.</p>:observations.filter(r=>!r.stale).map(row=><article className="action-card" key={row.id}><strong>{row.name}</strong><p>{row.reason||row.estimate?.calculation_basis}</p><Badge>{row.estimate?'Engineering estimate':'Investigation recommended'}</Badge>{row.estimate?.capex_inr!=null&&<button onClick={()=>selectOpportunity(row)}>Add to Investment Plan</button>}</article>)}
      {savedMessage&&<InfoNote>{savedMessage}</InfoNote>}
      <button onClick={()=>onNavigate('optimizer')}>Create My Investment Plan</button>
      </Panel>

      <Panel
        title="Applicability inputs"
        subtitle="Savings are only computed when the engineering inputs required by the published template are present."
      >
        {business && <><button type="button" className="secondary" onClick={loadContext}>Review tariff from business documents</button><p className="muted">Extracted tariffs require review. Monthly consumption alone cannot diagnose equipment performance.</p>{prefillNote&&<p className="muted small">{prefillNote}</p>}</>}
        <form className="form-grid" onSubmit={submit}>
          <Field label="Industry">
            <TextInput value={form.industry} onChange={(value) => setForm({ ...form, industry: value })} />
          </Field>
          <Field label="Manufacturing process">
            <TextInput value={form.process} onChange={(value) => setForm({ ...form, process: value })} />
          </Field>
          <Field label="Equipment type">
            <Select
              value={form.equipment_type}
              onChange={(value) => setForm({ ...form, equipment_type: value })}
              options={EQUIPMENT}
            />
          </Field>
          <Field label="Operating hours / year" hint="Total hours per year. Leave blank to derive from hours/day x days/year.">
            <NumberInput
              min={0}
              max={8760}
              value={form.annual_operating_hours}
              onChange={(value) => setForm({ ...form, annual_operating_hours: value })}
            />
          </Field>
          <Field label="Operating hours / day">
            <NumberInput
              min={0}
              max={24}
              value={form.operating_hours_per_day}
              onChange={(value) => setForm({ ...form, operating_hours_per_day: value })}
            />
          </Field>
          <Field label="Operating days / year">
            <NumberInput
              min={0}
              max={365}
              value={form.operating_days_per_year}
              onChange={(value) => setForm({ ...form, operating_days_per_year: value })}
            />
          </Field>
          <Field label="Marginal tariff (INR/kWh)">
            <NumberInput
              min={0}
              step="any"
              value={form.electricity_tariff_inr_per_kwh}
              onChange={(value) => setForm({ ...form, electricity_tariff_inr_per_kwh: value })}
            />
          </Field>
          <Field label="Available budget (INR)">
            <NumberInput
              min={0}
              step="any"
              value={form.budget_inr}
              onChange={(value) => setForm({ ...form, budget_inr: value })}
            />
          </Field>

          {SPEC_FIELDS.filter(([key]) => ['investment_cost_inr','annual_hours'].includes(key) || ({lighting:['quantity','old_w','new_w'],motor:['shaft_kw','old_efficiency','new_efficiency','before_kw','after_kw'],compressor:['before_kw','after_kw'],pump:['before_kw','after_kw','shaft_kw','old_efficiency','new_efficiency'],fan:['before_kw','after_kw','shaft_kw','old_efficiency','new_efficiency'],boiler:['before_kw','after_kw'],general:['before_kw','after_kw'],solar:['self_consumed_kwh'],distribution:['power_factor_penalty_inr_per_year']}[form.equipment_type]||[]).includes(key)).map(([key, label]) => (
            <Field key={key} label={label}>
              <NumberInput
                min={0}
                step="any"
                value={specs[key] ?? ''}
                onChange={(value) => setSpecs({ ...specs, [key]: value })}
              />
            </Field>
          ))}

          {workflow?.mode==='example'&&<button type="button" className="secondary" onClick={fillExample}>Fill Example lighting assumptions</button>}
          <div className="form-actions">
            <button type="submit" disabled={busy}>
              {busy ? 'Evaluating…' : 'Get recommendations'}
            </button>
          </div>
        </form>
        <InfoNote tone="warn">
          Tariffs and equipment quotations are user assumptions. The platform does not use
          synthetic tariff data and does not treat demand-charge or power-factor penalties as
          equivalent to reduced kWh.
        </InfoNote>
      </Panel>

      {!result ? (
        <Panel title="Recommendations"><Empty title="No assessment run yet" /></Panel>
      ) : (
        <Panel
          title="Evidence-based recommendations"
          subtitle={`${result.summary.applicable} applicable · ${result.summary.insufficient_information} need more information · ${result.summary.not_applicable} not applicable`}
        >
          <div className="card-grid">
            {result.results.map((row) => (
              <article className="action-card" key={row.action_id}>
                <div className="action-head">
                  <strong>{row.name}</strong>
                  <Badge
                    tone={
                      row.applicability === 'applicable'
                        ? 'good'
                        : row.applicability === 'not_applicable'
                          ? 'neutral'
                          : 'warn'
                    }
                  >
                    {row.applicability.replaceAll('_', ' ')}
                  </Badge>
                </div>
                {row.recommendation_id && row.estimate?.capex_inr!=null && <button onClick={()=>selectOpportunity(row)}>Add to Investment Plan</button>}
                {row.reason && <p className="muted small">{row.reason}</p>}
                {row.missing_inputs?.length > 0 && (
                  <p className="small">
                    Missing: <code>{row.missing_inputs.join(', ')}</code>
                  </p>
                )}
                {row.estimate?.annual_carbon_reduction_kg != null && <p>Estimated annual carbon reduction: {fmt(row.estimate.annual_carbon_reduction_kg,2)} kg using the recorded-period grid factor.</p>}
                {row.estimate ? (
                  <ul className="kv tight">
                    <li><span>Annual energy</span><strong>{fmt(row.estimate.annual_energy_savings_kwh, 0)} kWh</strong></li>
                    <li><span>Annual savings</span><strong>{money(row.estimate.annual_savings_inr)}</strong></li>
                    <li><span>Simple payback</span><strong>{row.estimate.simple_payback_years ? `${fmt(row.estimate.simple_payback_years, 2)} yr` : '—'}</strong></li>
                  </ul>
                ) : (
                  <p className="muted small">No estimate produced.</p>
                )}
                <p className="small muted">{row.estimate?.calculation_basis || row.notes}</p>
                <a href={row.source_url} target="_blank" rel="noreferrer" className="link">
                  Source
                </a>
              </article>
            ))}
          </div>
          <InfoNote tone="warn">{result.disclaimer}</InfoNote>
          {result.input_provenance && (
            <div>
              <h3>Input provenance</h3>
              <p className="muted small">Where each pre-filled or supplied value came from. Estimates are never labelled measured, and extracted values are never shown as verified.</p>
              <ul className="kv tight">
                {Object.entries(result.input_provenance).map(([key, entry]) => (
                  <li key={key}>
                    <span>{key.replaceAll('_', ' ')}</span>
                    <strong>{entry.value == null ? (entry.candidate_value != null ? `${fmt(entry.candidate_value)} ${entry.unit} (candidate — review required, not applied)` : 'Unavailable') : `${fmt(entry.value)} ${entry.unit}`}</strong>
                    <span className="muted small">{entry.category} · {entry.verification_status}{entry.formula ? ` · ${entry.formula}` : ''} · {entry.source}</span>
                  </li>
                ))}
              </ul>
              {result.prefilled_fields?.length > 0 && <p className="muted small">Server pre-filled (you left these blank): {result.prefilled_fields.join(', ')}. Your entered values were kept.</p>}
            </div>
          )}
        </Panel>
      )}
    </>
  );
}
