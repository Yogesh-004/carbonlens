import React, { useEffect, useState } from 'react';
import { api } from '../api';
import {
  Badge,
  DataTable,
  Empty,
  Field,
  InfoNote,
  Loading,
  NumberInput,
  Panel,
  Select,
  Stat,
  TextInput,
  fmt,
  money,
} from '../components/ui.jsx';

const OBJECTIVES = [
  { value: 'max_savings', label: 'Maximise annual financial savings' },
  { value: 'max_carbon', label: 'Maximise annual carbon reduction' },
  { value: 'min_cost_target', label: 'Minimise cost to reach a carbon target' },
];

let counter = 0;
function newProject() {
  counter += 1;
  return {
    project_id: `p-${Date.now()}-${counter}`,
    name: '',
    cost_inr: '',
    annual_savings_inr: '',
    annual_energy_savings_kwh: '',
    annual_carbon_reduction_kg: '',
    annual_maintenance_inr: 0, lifetime_years: '', discount_rate: 0, overlap_group: '',
    eligible: true,
    depends_on: '',
    mutually_exclusive_with: '',
  };
}

export default function Optimizer({ business, workflow, onError, onNavigate }) {
  const [budget, setBudget] = useState(500000);
  const [objective, setObjective] = useState('max_savings');
  const [target, setTarget] = useState('');
  const [projects, setProjects] = useState([newProject()]);
  const [result, setResult] = useState(null);
  const [factor, setFactor] = useState(null);
  const [reference, setReference] = useState([]);
  const [busy, setBusy] = useState(false);
  const [optionsLoaded, setOptionsLoaded] = useState(!business);

  useEffect(() => {
    api
      .factorsByActivity('grid_electricity', '2025-06')
      .then((data) => setFactor(data.factors?.[0] || null))
      .catch(() => setFactor(null));
    api
      .actions()
      .then((data) => setReference(data.reference_projects || []))
      .catch((err) => onError(err.message));
  }, []);

  useEffect(()=>{if(business){setOptionsLoaded(false);api.investmentOptions(business.id).then(rows=>{if(rows.length)setProjects(rows.map(row=>({...row,depends_on:row.depends_on.join(','),mutually_exclusive_with:row.mutually_exclusive_with.join(',')})));}).catch(e=>onError(e.message)).finally(()=>setOptionsLoaded(true));}else setOptionsLoaded(true);},[business?.id]);
  function update(index, patch) {
    setProjects((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }

  function loadReference() {
    const rows = reference.map((row, index) => ({
      project_id: `ref-${index}-${row.project_id}`,
      name: row.name,
      cost_inr: row.cost_inr ?? '',
      annual_savings_inr: row.annual_savings_inr ?? '',
      annual_energy_savings_kwh:
        row.energy_unit === 'electricity_kWh' ? row.annual_energy_savings ?? '' : '',
      annual_carbon_reduction_kg: row.annual_carbon_reduction_kg ?? '',
      eligible: Boolean(row.eligible),
      depends_on: '',
      mutually_exclusive_with: '',
      evidence_status: row.evidence_status,
      carbon_note: row.carbon_note,
    }));
    setProjects(rows);
  }

  function applyFactor(index) {
    const row = projects[index];
    if (!factor || !row.annual_energy_savings_kwh) return;
    update(index, {
      annual_carbon_reduction_kg: Number(row.annual_energy_savings_kwh) * Number(factor.factor_value),
    });
  }

  async function run(event) {
    event?.preventDefault();
    setBusy(true);
    try {
      if (projects.some(row => row.name && row.eligible && row.cost_inr === '')) {
        onError('Every named project needs an explicit investment cost.');
        return;
      }
      const payload = {
        business_id: business?.id ?? null,
        budget_inr: Number(budget),
        objective,
        target_carbon_reduction_kg:
          objective === 'min_cost_target' && target !== '' ? Number(target) : null,
        projects: projects
          .filter((row) => row.name)
          .map((row) => ({
            project_id: row.project_id,
            equipment_type: row.equipment_type || null,
            name: row.name,
            cost_inr: row.cost_inr === '' ? null : Number(row.cost_inr),
            annual_energy_savings_kwh:
              row.annual_energy_savings_kwh === '' ? null : Number(row.annual_energy_savings_kwh),
            annual_savings_inr:
              row.annual_savings_inr === '' ? null : Number(row.annual_savings_inr),
            annual_carbon_reduction_kg:
              row.annual_carbon_reduction_kg === '' ? null : Number(row.annual_carbon_reduction_kg),
            annual_maintenance_inr: Number(row.annual_maintenance_inr || 0),
            lifetime_years: row.lifetime_years ? Number(row.lifetime_years) : null,
            discount_rate: Number(row.discount_rate || 0),
            overlap_group: row.overlap_group || null,
            eligible: Boolean(row.eligible),
            depends_on: row.depends_on
              ? row.depends_on.split(',').map((item) => item.trim()).filter(Boolean)
              : [],
            mutually_exclusive_with: row.mutually_exclusive_with
              ? row.mutually_exclusive_with.split(',').map((item) => item.trim()).filter(Boolean)
              : [],
            evidence_status: row.evidence_status || null,
          })),
      };
      if (payload.projects.length === 0) {
        onError('Add at least one named project.');
        return;
      }
      setResult(await api.optimize(payload));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (!optionsLoaded) return <Loading label="Loading investment options…" />;

  return (
    <>
      <Panel
        title="Investment scenario"
        subtitle="Binary optimization with budget, eligibility, dependency and mutual-exclusion constraints."
      >
        {workflow?.mode==='example'&&<button className="secondary" onClick={()=>setBudget(50000)}>Fill Example budget</button>}
        <p>Selected recommendations are loaded automatically. Review assumptions, choose a budget and run the optimizer. Published reference projects are a separate demonstration.</p>
        <form className="form-grid" onSubmit={run}>
          <Field label="Budget (INR)">
            <NumberInput min={0} step="any" value={budget} onChange={setBudget} />
          </Field>
          <Field label="Budget slider" hint="Drag to preview budgets; the numeric field stays authoritative.">
            <input type="range" min={0} max={1000000} step={1000} aria-label="Budget slider" value={Math.min(Number(budget) || 0, 1000000)} onChange={(e) => setBudget(Number(e.target.value))} />
          </Field>
          <Field label="Objective">
            <Select value={objective} onChange={setObjective} options={OBJECTIVES} />
          </Field>
          {objective === 'min_cost_target' && (
            <Field label="Carbon target (kg CO₂e/yr)">
              <NumberInput min={0} step="any" value={target} onChange={setTarget} />
            </Field>
          )}
          <div className="form-actions">
            <button type="submit" disabled={busy}>
              {busy ? 'Optimizing…' : 'Run optimizer'}
            </button>
            <button type="button" className="secondary" onClick={loadReference}>
              Load published reference projects
            </button>
            <button type="button" className="secondary" onClick={() => setProjects((p) => [...p, newProject()])}>
              Add project
            </button>
          </div>
        </form>
        {factor && (
          <InfoNote tone="info">
            Carbon conversion available: {factor.factor_id} = {factor.factor_value} kg CO₂/kWh
            ({factor.reporting_year}). Use it to derive carbon from electricity savings.
          </InfoNote>
        )}
      </Panel>

      <Panel title="Eligible investment options" subtitle="Edit any value. Empty fields are treated as unavailable, not zero.">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Project</th>
                <th>Cost ₹</th>
                <th>Savings ₹/yr</th>
                <th>Energy kWh/yr</th>
                <th>Carbon kg/yr</th>
                <th>Eligible</th>
                <th>Depends on</th>
                <th>Excludes</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {projects.map((row, index) => (
                <tr key={index} data-testid={`project-row-${index}`}>
                  <td><TextInput aria-label="Project name" value={row.name} onChange={(value) => update(index, { name: value })} placeholder="Project name" /><TextInput aria-label="Project ID" value={row.project_id} onChange={(value) => update(index, {project_id:value})} /></td>
                  <td><NumberInput aria-label="Project cost" value={row.cost_inr} onChange={(value) => update(index, { cost_inr: value })} min={0} /></td>
                  <td><NumberInput aria-label="Project savings" value={row.annual_savings_inr} onChange={(value) => update(index, { annual_savings_inr: value })} min={0} /></td>
                  <td><NumberInput aria-label="Project energy" value={row.annual_energy_savings_kwh} onChange={(value) => update(index, { annual_energy_savings_kwh: value })} min={0} /></td>
                  <td>
                    <div className="inline-mini">
                      <NumberInput aria-label="Project carbon" value={row.annual_carbon_reduction_kg} onChange={(value) => update(index, { annual_carbon_reduction_kg: value })} min={0} />
                      <button type="button" className="link" onClick={() => applyFactor(index)} title="Derive from grid factor">
                        derive
                      </button>
                    </div>
                  </td>
                  <td><details><summary>Financial assumptions</summary>
                    <Field label="Annual maintenance (INR)"><NumberInput min={0} value={row.annual_maintenance_inr ?? 0} onChange={value => update(index, {annual_maintenance_inr:value})} /></Field>
                    <Field label="Investment lifetime (years)"><NumberInput min={1} max={100} value={row.lifetime_years ?? ''} onChange={value => update(index, {lifetime_years:value})} /></Field>
                    <Field label="Discount rate (fraction)"><NumberInput min={0} max={1} step="0.01" value={row.discount_rate ?? 0} onChange={value => update(index, {discount_rate:value})} /></Field>
                    <Field label="Shared savings group"><TextInput value={row.overlap_group ?? ''} onChange={value => update(index, {overlap_group:value})} /></Field>
                    <small>Projects in the same group cannot be selected together. Use this for overlapping energy savings.</small>
                  </details><input aria-label="Project eligible" type="checkbox" checked={row.eligible} onChange={(e) => update(index, { eligible: e.target.checked })} /></td>
                  <td><TextInput aria-label="Project dependencies" value={row.depends_on} onChange={(value) => update(index, { depends_on: value })} placeholder="id,id" /></td>
                  <td><TextInput aria-label="Project exclusions" value={row.mutually_exclusive_with} onChange={(value) => update(index, { mutually_exclusive_with: value })} placeholder="id" /></td>
                  <td>
                    <button type="button" className="link danger" onClick={() => setProjects((p) => p.filter((_, i) => i !== index))}>
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {projects.some((row) => row.carbon_note) && (
          <InfoNote tone="warn">
            Some reference projects have no carbon estimate: {projects.filter((r) => r.carbon_note).map((r) => r.carbon_note).join(' · ')}
          </InfoNote>
        )}
      </Panel>

      {result && (
        <Panel
          title="Optimization result"
          subtitle={result.message}
          actions={<Badge tone={result.status === 'optimal' ? 'good' : 'warn'}>{result.status}</Badge>}
        >
          {result.status !== 'optimal' ? (
            <Empty title="No feasible combination">
              Adjust the budget or project constraints and run again.
            </Empty>
          ) : (
            <>
              <div className="stat-grid">
                <Stat label="Investment" value={money(result.totals.investment_inr)} hint={`Budget ${money(result.constraints.budget_inr)}`} />
                <Stat label="Unused budget" value={money(result.totals.unused_budget_inr)} />
                <Stat label="Annual net savings" value={money(result.totals.annual_net_savings_inr)} tone="good" />
                <Stat label="Carbon reduction" value={`${fmt(result.totals.annual_carbon_reduction_t, 3)} tCO₂e/yr`} tone="accent" />
                <Stat label="Simple payback" value={result.totals.simple_payback_years ? `${fmt(result.totals.simple_payback_years, 2)} yr` : '—'} />
                <Stat label="Budget used" value={result.totals.budget_used_percent ? `${fmt(result.totals.budget_used_percent, 1)}%` : '—'} />
              </div>
              <DataTable
                empty="No projects selected."
                rowKey={(row) => row.project_id}
                rows={result.selected}
                columns={[
                  { key: 'name', label: 'Selected project' },
                  { key: 'cost_inr', label: 'Cost', render: (row) => money(row.cost_inr) },
                  { key: 'annual_savings_inr', label: 'Net savings/yr', render: (row) => money(row.financial_metrics?.annual_net_savings_inr) },
                  { key: 'npv', label: 'Lifetime NPV', render: row => row.financial_metrics?.npv_inr == null ? 'Lifetime required' : money(row.financial_metrics.npv_inr) },
                  { key: 'annual_energy_savings_kwh', label: 'Energy kWh/yr', render: (row) => fmt(row.annual_energy_savings_kwh, 0) },
                  { key: 'annual_carbon_reduction_kg', label: 'Carbon kg/yr', render: (row) => fmt(row.annual_carbon_reduction_kg, 0) },
                ]}
              />
              {result.excluded.length > 0 && (
                <div className="excluded">
                  <h3>Excluded</h3>
                  <ul>
                    {result.excluded.map((row) => (
                      <li key={row.project_id}><code>{row.project_id}</code> — {row.reason}</li>
                    ))}
                  </ul>
                </div>
              )}
              <InfoNote tone="warn">{result.disclaimer}</InfoNote>
              {result.plan_id && <><p>Improvement plan #{result.plan_id} saved in the database.</p><button onClick={()=>onNavigate('implementation')}>Save My Improvement Plan &amp; Continue</button><button className="secondary" onClick={()=>onNavigate('finance')}>Prepare financing for this plan</button></>}
            </>
          )}
        </Panel>
      )}
    </>
  );
}
