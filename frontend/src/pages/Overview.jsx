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
import { Badge, DataTable, Empty, Loading, Panel, Stat, fmt } from '../components/ui.jsx';

export default function Overview({ business, health, workflow }) {
  const [overview, setOverview] = useState(null);
  const [summary, setSummary] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [models, setModels] = useState(null);
  const [plans, setPlans] = useState([]);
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
        } else {
          setSummary(null);
          setDocuments([]);
          setPlans([]);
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
                  <CartesianGrid strokeDasharray="3 3" stroke="#e3ece7" vertical={false} />
                  <XAxis dataKey="period" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} unit=" t" />
                  <Tooltip formatter={(value) => [`${value} t${(summary?.emissions_label || "CO2e").replace("2", "\u2082")}`, 'Emissions']} />
                  <Bar isAnimationActive={false} dataKey="tonnes" fill="#1c6b52" radius={[5, 5, 0, 0]} />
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
              {summary.by_scope && Object.keys(summary.by_scope).length > 0 && (
                <ul className="kv">
                  {Object.entries(summary.by_scope).map(([scope, kg]) => (
                    <li key={scope}>
                      <span>{scope}</span>
                      <strong>{fmt(kg / 1000, 3)} t{summary.emissions_label.replace("2", "\u2082")}</strong>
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
