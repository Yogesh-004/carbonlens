import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import { AnimatedNumber, Badge, Button3D, DataTable, Empty, Loading, Panel, Stat, fmt } from '../components/ui.jsx';

export default function Overview({ business, health, workflow, onNavigate }) {
  const [overview, setOverview] = useState(null);
  const [summary, setSummary] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [models, setModels] = useState(null);
  const [plans, setPlans] = useState([]);
  const [energyData, setEnergyData] = useState(null);
  const [financeStatus, setFinanceStatus] = useState(null);
  const [tracking, setTracking] = useState(null);
  const [passportCount, setPassportCount] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      try {
        const [ov, modelStatus] = await Promise.all([api.overview(), api.modelStatus()]);
        if (cancelled) return;
        setOverview(ov);
        setModels(modelStatus);
        if (business) {
          const [sum, docs, planRows] = await Promise.all([
            api.summary(business.id),
            api.documents(business.id),
            api.investmentPlans(business.id),
          ]);
          if (cancelled) return;
          setSummary(sum);
          setDocuments(docs);
          setPlans(planRows);
          // Supplementary sections fail soft to explicit "Unavailable" states.
          api.energy(business.id).then((d) => { if (!cancelled) setEnergyData(d); }).catch(() => { if (!cancelled) setEnergyData(null); });
          api.financeContext(business.id).then((d) => { if (!cancelled) setFinanceStatus(d.result || null); }).catch(() => { if (!cancelled) setFinanceStatus(null); });
          api.investmentTracking(business.id).then((d) => { if (!cancelled) setTracking(d); }).catch(() => { if (!cancelled) setTracking(null); });
          api.evidence(business.id).then((d) => { if (!cancelled) setPassportCount((d.passports || []).length); }).catch(() => { if (!cancelled) setPassportCount(null); });
        } else {
          setSummary(null);
          setDocuments([]);
          setPlans([]);
          setEnergyData(null); setFinanceStatus(null); setTracking(null); setPassportCount(null);
        }
        setError('');
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [business?.id]);

  const electricity = (summary?.rows || [])
    .filter((row) => row.activity_type === 'grid_electricity')
    .reduce((total, row) => total + (row.unit === 'kWh' ? row.quantity : row.unit === 'MWh' ? row.quantity * 1000 : 0), 0);

  const monthData = (summary?.by_month || []).map((row) => ({
    period: row.period,
    tonnes: Number(row.t_co2e.toFixed(3)),
  }));

  const coverage = summary?.coverage;
  const latestPlan = plans[0];

  if (loading) return <Loading label="Loading workspace…" />;

  return (
    <>
      {error && <div className="note note-error">{error}</div>}
      {business && (
        <section className="hero-panel" aria-label="Business overview">
          <span className="orb orb-a" aria-hidden="true" />
          <span className="orb orb-b" aria-hidden="true" />
          <span className="orb orb-c" aria-hidden="true" />
          <span className="eyebrow">Measure · Analyze · Improve · Prove · Finance</span>
          <h2 className="hero-title">{business.name}</h2>
          <p className="hero-sub">
            {business.sector}{business.manufacturing_process ? ` · ${business.manufacturing_process}` : ''}
            {business.location ? ` · ${business.location}` : ''} — your measured energy and carbon story, from your own records.
          </p>
          <div className="hero-chips">
            <span className="hero-chip">Latest period: {summary?.by_month?.at(-1)?.period || 'not calculated yet'}</span>
            <span className="hero-chip">{energyData ? `${energyData.data_coverage?.paired_periods ?? 0} matched periods` : 'Coverage loading…'}</span>
            <span className="hero-chip">{models?.available ? 'Steel demonstration models loaded (separate domain)' : 'No industrial model loaded'}</span>
          </div>
          <div className="hero-stats">
            <div className="hero-stat">
              <span className="stat-label">Recorded footprint</span>
              <strong className="stat-value">{summary ? <><AnimatedNumber value={summary.total_t_co2e} digits={3} /> t{(summary.emissions_label || 'CO2e').replace('2', '₂')}</> : '—'}</strong>
              <span className="stat-hint">{summary ? `${summary.coverage.calculated}/${summary.coverage.activities} activities calculated` : 'No inventory yet'}</span>
            </div>
            <div className="hero-stat">
              <span className="stat-label">Electricity recorded</span>
              <strong className="stat-value">{summary ? <><AnimatedNumber value={electricity} digits={0} suffix=" kWh" /></> : '—'}</strong>
              <span className="stat-hint">Confirmed records only</span>
            </div>
            <div className="hero-stat">
              <span className="stat-label">Finance documentation</span>
              <strong className="stat-value">{financeStatus ? <><AnimatedNumber value={financeStatus.completeness_percent} digits={0} suffix="%" /></> : '—'}</strong>
              <span className="stat-hint">Completeness only — not a credit assessment</span>
            </div>
          </div>
          <div style={{ marginTop: 18 }}>
            <Button3D variant="secondary" onClick={() => onNavigate?.(workflow?.next_stage || 'documents')}>
              {workflow?.next_stage ? `Next step: ${workflow.next_stage.replaceAll('_', ' ')}` : 'Start measuring'}
            </Button3D>
          </div>
        </section>
      )}
      {!business && (
        <Panel title="No business selected">
          <Empty title="Register an MSME to begin">
            Use the Business profile page to create a business. All dashboards are driven by
            persisted records.
          </Empty>
        </Panel>
      )}

      <div className="stat-grid">
        <Stat
          label="Electricity recorded"
          value={summary?.rows.length ? `${fmt(electricity, 0)} kWh` : '—'}
          hint={summary ? `${summary.rows.length} calculated activity rows` : 'No activity data'}
        />
        <Stat
          label="Calculated emissions"
          value={summary?.rows.length ? `${fmt(summary.total_t_co2e, 3)} t${(summary?.emissions_label || "CO2e").replace("2", "\u2082")}` : '—'}
          hint={summary?.coverage?.calculated_fraction != null
            ? `${Math.round(summary.coverage.calculated_fraction * 100)}% of activities calculated`
            : 'Not calculated yet'}
          tone="accent"
        />
        <Stat
          label="Documents"
          value={business ? fmt(documents.length, 0) : 'Select a business'}
          hint={`${documents.filter((d) => d.status === 'confirmed').length} confirmed`}
        />
        <Stat
          label="Emission factors"
          value={overview ? fmt(overview.factor_count, 0) : '—'}
          hint="Published CEA / IPCC rows"
        />
        <Stat
          label="Industrial models"
          value={models?.available ? 'Loaded' : 'Not trained'}
          hint={models?.metadata?.validated_domain ? `Domain: ${models.metadata.validated_domain}` : 'Run train_models.py'}
          tone={models?.available ? 'good' : 'warn'}
        />
        <Stat
          label="Latest investment plan"
          value={latestPlan?.result?.totals ? `₹${fmt(latestPlan.result.totals.investment_inr, 0)}` : '—'}
          hint={latestPlan?.result?.totals
            ? `${latestPlan.result.evidence_mode === 'published_case_demonstration' ? 'Published case scenario: ' : 'User scenario: '}${fmt(latestPlan.result.totals.annual_carbon_reduction_t, 2)} tCO₂e/yr · ${latestPlan.objective}`
            : 'No optimization run'}
        />
      </div>

      <Panel title="Business overview & data coverage" subtitle="Profile and matched-record coverage for the selected business. Unavailable is shown explicitly, never as zero.">
        {!business ? <Empty title="No business selected" /> : (
          <ul className="kv">
            <li><span>Industry / sub-industry</span><strong>{business.sector}{business.manufacturing_process ? ` · ${business.manufacturing_process}` : ''}</strong></li>
            <li><span>Location</span><strong>{business.location || 'Not recorded'}</strong></li>
            <li><span>Reporting period (latest calculated)</span><strong>{summary?.by_month?.at(-1)?.period || 'No calculated period yet'}</strong></li>
            <li><span>Matched energy+production periods</span><strong>{energyData ? `${energyData.data_coverage?.paired_periods ?? '—'} paired` : 'Unavailable'}</strong></li>
            <li><span>Unmatched periods</span><strong>{energyData ? `${(energyData.data_coverage?.energy_only_periods?.length || 0) + (energyData.data_coverage?.production_only_periods?.length || 0)}` : 'Unavailable'}</strong></li>
          </ul>
        )}
      </Panel>

      <Panel title="Carbon footprint by scope" subtitle="Stored calculation rows only. Scope 2 grid electricity is CO2; multi-gas Scope 1 fuels are CO2e.">
        {(summary?.by_scope_detail?.length > 0) ? (
          <>
            <ul className="kv">
              {summary.by_scope_detail.map((entry) => (
                <li key={entry.scope_label}><span>{entry.scope_label} ({entry.emissions_label})</span><strong>{fmt(entry.t, 4)} t{entry.emissions_label.replace('2', '₂')}</strong></li>
              ))}
            </ul>
            <p className="muted small">Data completeness: {summary.coverage?.calculated} of {summary.coverage?.activities} activities calculated; {summary.coverage?.blocked} blocked for unavailable factors (excluded, not zero).</p>
          </>
        ) : <Empty title="No calculated emissions yet">Confirm an activity with a published factor to populate scopes.</Empty>}
      </Panel>

      <Panel title="Energy, production & intensity" subtitle="Latest matched period and the business's own derived baseline (not an external benchmark).">
        {energyData?.latest ? (
          <ul className="kv">
            <li><span>Latest electricity ({energyData.latest.period})</span><strong>{fmt(energyData.latest.electricity_kwh, 0)} kWh</strong></li>
            <li><span>Latest production</span><strong>{energyData.latest.production_quantity != null ? `${fmt(energyData.latest.production_quantity)} ${energyData.latest.production_unit || ''}` : 'Unavailable'}</strong></li>
            <li><span>Latest energy intensity</span><strong>{energyData.latest.intensity != null ? `${fmt(energyData.latest.intensity, 3)} kWh/${energyData.latest.production_unit || 'unit'}` : 'Unavailable — no matched production'}</strong></li>
            <li><span>Own baseline intensity</span><strong>{energyData.own_baseline?.available ? `${fmt(energyData.own_baseline.median_intensity, 3)} ${energyData.own_baseline.intensity_unit}` : 'Insufficient paired periods'}</strong></li>
          </ul>
        ) : <Empty title="No matched energy records yet">Confirm an electricity bill and save matched production.</Empty>}
      </Panel>

      <Panel title="Investment, impact & finance status" subtitle="Estimates are labelled; measured impact appears only with linked passport evidence.">
        <ul className="kv">
          <li><span>Current recommendations</span><strong>{workflow?.counts?.current_recommendations ?? 'Unavailable'}</strong></li>
          <li><span>Latest plan investment</span><strong>{latestPlan?.result?.totals ? `₹${fmt(latestPlan.result.totals.investment_inr, 0)}` : 'No plan yet'}</strong></li>
          <li><span>Impact-measured investments</span><strong>{tracking ? tracking.items.filter((i) => i.lifecycle_status === 'impact_measured').length : 'Unavailable'}</strong></li>
          <li><span>Carbon Passports saved</span><strong>{passportCount ?? workflow?.counts?.passports ?? 'Unavailable'}</strong></li>
          <li><span>Finance documentation completeness</span><strong>{financeStatus ? `${fmt(financeStatus.completeness_percent, 0)}% (not a credit assessment)` : 'Unavailable'}</strong></li>
        </ul>
      </Panel>

      {workflow && <div className="stat-grid"><Stat label="Current reporting period" value={summary?.by_month?.at(-1)?.period || 'No calculated period'}/><Stat label="Current recommendations" value={workflow.counts?.current_recommendations ?? 'Not available'}/><Stat label="Saved proof passports" value={workflow.counts?.passports ?? 'Not available'}/><Stat label="Finance assessments saved" value={workflow.counts?.finance_assessments ?? 'Not available'}/></div>}
      <div className="grid-2">
        <Panel
          title="Monthly emission trend"
          subtitle="Aggregated from persisted calculation rows only."
        >
          {monthData.length === 0 ? (
            <Empty title="No calculated emissions yet">
              Add an electricity activity and calculate it to populate this chart.
            </Empty>
          ) : (
            <div className="chart">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={monthData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#cfcfc6" vertical={false} />
                  <XAxis dataKey="period" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} unit=" t" />
                  <Tooltip formatter={(value) => [`${value} t${(summary?.emissions_label || "CO2e").replace("2", "\u2082")}`, 'Emissions']} />
                  <Bar isAnimationActive={false} dataKey="tonnes" fill="#177a5b" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>

        <Panel title="Inventory coverage" subtitle="Incomplete coverage is shown, never hidden.">
          {!summary ? (
            <Empty title="No inventory for this business" />
          ) : (
            <>
              <div className="coverage">
                <div className="coverage-bar">
                  <span
                    style={{
                      width: `${Math.round((coverage.calculated_fraction ?? 0) * 100)}%`,
                    }}
                  />
                </div>
                <p>
                  <strong>{coverage.calculated}</strong> of <strong>{coverage.activities}</strong>{' '}
                  activity records produced a calculation. <strong>{coverage.blocked}</strong>{' '}
                  blocked for missing or unavailable factors.
                </p>
              </div>
              {((summary.by_scope_detail?.length) || Object.keys(summary.by_scope || {}).length > 0) && (
                <ul className="kv">
                  {(summary.by_scope_detail?.length
                    ? summary.by_scope_detail.map((entry) => ({ label: entry.scope_label, kg: entry.kg, emissions_label: entry.emissions_label }))
                    : Object.entries(summary.by_scope || {}).map(([label, kg]) => ({ label, kg, emissions_label: summary.emissions_label }))
                  ).map((row) => (
                    <li key={row.label}>
                      <span>{row.label}</span>
                      <strong>{fmt(row.kg / 1000, 3)} t{(row.emissions_label || 'CO2e').replace("2", "\u2082")}</strong>
                    </li>
                  ))}
                </ul>
              )}
              {summary.blocked.length > 0 && (
                <div className="note note-warn">
                  {summary.blocked.length} activity record(s) are excluded from totals because a
                  verified factor is unavailable.
                </div>
              )}
            </>
          )}
        </Panel>
      </div>

      <Panel
        title="Recent documents"
        subtitle="Uploaded files stay local. Extraction is optional; manual entry is always available."
      >
        <DataTable
          empty="No documents uploaded."
          rowKey={(row) => row.id}
          rows={documents.slice(0, 6)}
          columns={[
            { key: 'id', label: '#', render: (row) => `#${row.id}` },
            { key: 'filename', label: 'File' },
            { key: 'document_type', label: 'Type', render: (row) => row.document_type || '—' },
            {
              key: 'status',
              label: 'Status',
              render: (row) => (
                <Badge tone={row.status === 'confirmed' ? 'good' : row.status === 'extracted' ? 'info' : 'neutral'}>
                  {row.status}
                </Badge>
              ),
            },
            {
              key: 'source',
              label: 'Source',
              render: (row) => row.extraction_source || '—',
            },
          ]}
        />
      </Panel>

      <Panel title="System status" subtitle="Live service and data availability.">
        <ul className="kv">
          <li>
            <span>Backend</span>
            <strong>{health ? health.status : 'offline'}</strong>
          </li>
          <li>
            <span>Optional Gemini extraction</span>
            <strong>{health?.gemini_configured ? 'configured' : 'not configured'}</strong>
          </li>
          <li>
            <span>Steel ML artifacts</span>
            <strong>{models?.available ? 'available' : 'missing'}</strong>
          </li>
          <li>
            <span>Reference factors</span>
            <strong>{overview?.factor_count ?? '—'} rows</strong>
          </li>
        </ul>
      </Panel>
    </>
  );
}
