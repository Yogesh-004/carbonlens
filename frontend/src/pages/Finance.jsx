import React, { useEffect, useState } from 'react';
import { api } from '../api';
import {
  Badge,
  Empty,
  Field,
  InfoNote,
  NumberInput,
  Panel,
  Stat,
  fmt,
} from '../components/ui.jsx';

const CHECKLIST = [
  ['msme_registration_available', 'MSME / Udyam registration'],
  ['business_information_complete', 'Complete business profile'],
  ['historical_energy_records', 'Historical energy records'],
  ['proposed_project', 'Proposed improvement project'],
  ['equipment_quotation', 'Equipment quotation'],
  ['expected_savings_calculation', 'Expected savings calculation'],
];

export default function Finance({ business, workflow, onError }) {
  const [schemes, setSchemes] = useState([]);
  const [checks, setChecks] = useState(Object.fromEntries(CHECKLIST.map(([key]) => [key, false])));
  const [savingsPercent, setSavingsPercent] = useState('');
  const [amount, setAmount] = useState('');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.financeSchemes().then((data) => setSchemes(data.schemes || [])).catch((err) => onError(err.message));
  }, []);

  useEffect(()=>{if(business)api.financeContext(business.id).then(data=>{setResult(data.result);setChecks(Object.fromEntries(CHECKLIST.map(([key])=>[key,Boolean(data.inputs[key])])));setAmount(data.inputs.requested_amount_inr??'');setSavingsPercent(data.inputs.expected_energy_savings_percent??'');}).catch(e=>onError(e.message));},[business?.id]);
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const payload = {
        business_id: business?.id ?? null,
        ...checks,
        expected_energy_savings_percent:
          savingsPercent === '' ? null : Number(savingsPercent),
        requested_amount_inr: amount === '' ? null : Number(amount),
      };
      setResult(await api.financeCheck(payload));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Panel
        title="Documentation checklist"
        subtitle="A readiness checklist, not a credit score. Backend records can satisfy some items automatically."
      >
        {workflow?.mode==='example'&&<button className="secondary" onClick={()=>{setChecks(Object.fromEntries(CHECKLIST.map(([key])=>[key,true])));setSavingsPercent(20);setAmount(10000);}}>Fill Example document checklist</button>}
        <form className="form-grid" onSubmit={submit}>
          {CHECKLIST.map(([key, label]) => (
            <label className="check" key={key}>
              <input
                type="checkbox"
                checked={checks[key]}
                onChange={(e) => setChecks({ ...checks, [key]: e.target.checked })}
              />
              <span>{label}</span>
            </label>
          ))}
          <Field label="Expected energy savings (%)">
            <NumberInput min={0} max={100} step="any" value={savingsPercent} onChange={setSavingsPercent} />
          </Field>
          <Field label="Requested amount (INR)">
            <NumberInput min={0} step="any" value={amount} onChange={setAmount} />
          </Field>
          <div className="form-actions">
            <button type="submit" disabled={busy}>
              {busy ? 'Checking…' : 'Assess readiness'}
            </button>
          </div>
        </form>
      </Panel>

      {result && (
        <Panel title="Preliminary readiness" subtitle={result.completeness_explanation}>
          <div className="finance-progress" role="progressbar" aria-valuenow={Math.round(result.completeness_percent)} aria-valuemin={0} aria-valuemax={100} aria-label="Documentation completeness">
            <span style={{ '--scale': (result.completeness_percent / 100) || 0 }} />
          </div>
          <div className="stat-grid">
            <Stat label="Documentation completeness" value={`${fmt(result.completeness_percent, 0)}%`} tone="accent" />
            <Stat label="Available items" value={result.available_documents.length} tone="good" />
            <Stat label="Missing items" value={result.missing_documents.length} tone="warn" />
          </div>
          <div className="grid-2">
            <div>
              <h3>Available</h3>
              {result.available_documents.length === 0 ? (
                <p className="muted">None yet.</p>
              ) : (
                <ul className="checklist">{result.available_documents.map((item) => <li key={item}>{item}</li>)}</ul>
              )}
            </div>
            <div>
              <h3>Missing</h3>
              {result.missing_documents.length === 0 ? (
                <p className="muted">None.</p>
              ) : (
                <ul className="checklist missing">{result.missing_documents.map((item) => <li key={item}>{item}</li>)}</ul>
              )}
            </div>
          </div>

          {result.evidence_categories && (
            <div>
              <h3>Evidence by category</h3>
              <p className="muted small">{result.rules_basis} Completeness is documentation only — not a loan approval probability and no eligibility is guaranteed.</p>
              {result.evidence_categories.map((group) => (
                <div key={group.category}>
                  <h4>{group.category}</h4>
                  <ul className="checklist">
                    {group.items.map((item) => (
                      <li key={item.key}>
                        <Badge tone={item.status === 'available' ? 'good' : item.status === 'requiring_review' ? 'warn' : 'neutral'}>{item.status.replaceAll('_', ' ')}</Badge>{' '}
                        <strong>{item.label}</strong> <span className="muted small">({item.source})</span>
                        {item.status !== 'available' && <span className="muted small"> — {item.next_step}</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
              {result.review_required_documents?.length > 0 && <p className="muted small">Review required: {result.review_required_documents.join('; ')}.</p>}
              {result.next_steps?.length > 0 && (
                <InfoNote tone="warn"><strong>Next steps</strong><ul>{result.next_steps.map((step) => <li key={step}>{step}</li>)}</ul></InfoNote>
              )}
            </div>
          )}

          <h3>Potentially relevant schemes</h3>
          <div className="card-grid">
            {result.schemes.map((scheme) => (
              <article className="action-card" key={scheme.scheme_id}>
                <div className="action-head">
                  <strong>{scheme.scheme_id}</strong>
                  <Badge tone="warn">{scheme.readiness_status.replaceAll('_', ' ')}</Badge>
                </div>
                <p className="muted small">{scheme.organization}</p>
                {scheme.verified_conditions.length > 0 && (
                  <>
                    <h4>Published conditions</h4>
                    <ul className="checklist">{scheme.verified_conditions.map((item) => <li key={item}>{item}</li>)}</ul>
                  </>
                )}
                <h4>Unverified requirements</h4>
                <ul className="checklist missing">{scheme.unverified_requirements.map((item) => <li key={item}>{item}</li>)}</ul>
                <a href={scheme.source_url} target="_blank" rel="noreferrer" className="link">Official source</a>
              </article>
            ))}
          </div>
          <button type="button" className="secondary" onClick={() => {
            const content = JSON.stringify({business: business?.name, exported_at: new Date().toISOString(), ...result}, null, 2);
            const url = URL.createObjectURL(new Blob([content], {type:'application/json'}));
            const link = document.createElement('a'); link.href = url; link.download = 'carbonlens-finance-checklist.json'; link.click(); URL.revokeObjectURL(url);
          }}>Export financing checklist</button>
          <InfoNote tone="warn">{result.disclaimer}</InfoNote>
        </Panel>
      )}

      <Panel title="Scheme reference file" subtitle="Partial public references; verify current terms with the provider.">
        {schemes.length === 0 ? (
          <Empty title="No schemes loaded" />
        ) : (
          <div className="card-grid">
            {schemes.map((scheme) => (
              <article className="action-card" key={scheme.scheme_id}>
                <div className="action-head">
                  <strong>{scheme.scheme_id}</strong>
                  <Badge tone="neutral">{scheme.verification_status}</Badge>
                </div>
                <p className="small">{scheme.eligible_enterprise}</p>
                <p className="muted small">{scheme.notes}</p>
                <a href={scheme.source_url} target="_blank" rel="noreferrer" className="link">Source</a>
              </article>
            ))}
          </div>
        )}
      </Panel>
    </>
  );
}
