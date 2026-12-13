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
import { Badge, Empty, Field, Loading, Panel, Select, Stat, fmt } from '../components/ui.jsx';

export default function Carbon({ business, onError, onNavigate }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(null);
  const [corrections, setCorrections] = useState({});
  const [periodFilter, setPeriodFilter] = useState('');
  const [scopeFilter, setScopeFilter] = useState('');

  async function correct(row) {
    try { await api.correctActivity(row.activity_id, Number(corrections[row.activity_id] ?? row.quantity)); await load(); }
    catch (err) { onError(err.message); }
  }

  async function load() {
    if (!business) return;
    setLoading(true);
    try {
      setSummary(await api.summary(business.id));
    } catch (err) {
      onError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setSummary(null);
    load();
  }, [business?.id]);

  async function recalculate(activityId) {
    setBusy(activityId);
    try {
      await api.calculate({ activity_id: activityId });
      await load();
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(null);
    }
  }

  if (!business) return <Panel title="Carbon accounting"><Empty title="Select a business first" /></Panel>;
  if (loading) return <Loading label="Loading calculated inventory…" />;
  if (!summary) return <Empty title="No inventory available" />;

  const scopeEntries = Object.entries(summary.by_scope || {});
  const filteredRows = (summary.rows || []).filter((row) =>
    (!periodFilter || row.period === periodFilter) && (!scopeFilter || String(row.scope) === scopeFilter));
  const monthData = (summary.by_month || []).map((row) => ({
    period: row.period,
    tonnes: Number(row.t_co2e.toFixed(4)),
  }));

  return (
    <>
      <p className="note note-info">Your recorded activities generated an estimated <strong>{fmt(summary.total_kg_co2e,2)} kg {summary.emissions_label}</strong> across {summary.by_month.map(row=>row.period).join(', ') || 'no calculated periods'}. This is a partial inventory covering supported, confirmed activities.</p>
      <button onClick={()=>onNavigate?.("industrial")}>Analyze My Energy Usage</button>
      <div className="stat-grid">
        <Stat label="Total calculated" value={`${fmt(summary.total_t_co2e, 4)} t${(summary?.emissions_label || "CO2e").replace("2", "\u2082")}`} hint="Sum of persisted calculation rows" tone="accent" />
        {(summary.by_scope_detail?.length ? summary.by_scope_detail : []).map((entry) => (
          <Stat key={entry.scope_label} label={entry.scope_label} value={`${fmt(entry.t, 4)} t${entry.emissions_label.replace("2", "\u2082")}`} hint={`${fmt(entry.kg, 2)} kg ${entry.emissions_label.replace("2", "\u2082")}`} />
        ))}
        {!summary.by_scope_detail?.length && scopeEntries.map(([scope, kg]) => (
          <Stat key={scope} label={scope} value={`${fmt(kg / 1000, 4)} t${(summary?.emissions_label || "CO2e").replace("2", "\u2082")}`} hint={`${fmt(kg, 2)} kg`} />
        ))}
        <Stat
          label="Coverage"
          value={`${summary.coverage.calculated}/${summary.coverage.activities}`}
          hint={`${summary.coverage.blocked} blocked`}
          tone={summary.coverage.blocked ? 'warn' : 'good'}
        />
      </div>

      <div className="grid-2">
        <Panel title="Monthly aggregation" subtitle="Only calculated rows are included.">
          {monthData.length === 0 ? (
            <Empty title="Nothing calculated yet" />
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

        <Panel title="Activity type breakdown">
          {summary.by_activity_type.length === 0 ? (
            <Empty title="No calculated activity types" />
          ) : (
            <ul className="kv">
              {summary.by_activity_type.map((row) => (
                <li key={row.activity_type}>
                  <span>{row.activity_type.replaceAll('_', ' ')}</span>
                  <strong>{fmt(row.t_co2e, 4)} t{(row.emissions_label || summary.emissions_label).replace("2", "\u2082")}</strong>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel
        title="Calculated activity records"
        subtitle="Every row keeps its activity, factor, source and formula."
      >
        {summary.rows.length === 0 ? (
          <><Empty title="No calculated rows">
            Confirm a document or add a manual activity, then calculate.
          </Empty>
          <div className="journey-actions"><button type="button" onClick={() => onNavigate?.('documents')}>Add a bill or manual activity</button></div></>
        ) : (
          <>
          <div className="form-grid">
            <Field label="Filter period">
              <Select value={periodFilter} onChange={setPeriodFilter} options={[{ value: '', label: 'All periods' }, ...[...new Set(summary.rows.map((row) => row.period))].map((period) => ({ value: period, label: period }))]} />
            </Field>
            <Field label="Filter scope">
              <Select value={scopeFilter} onChange={setScopeFilter} options={[{ value: '', label: 'All scopes' }, { value: '1', label: 'Scope 1' }, { value: '2', label: 'Scope 2' }, { value: '3', label: 'Scope 3' }]} />
            </Field>
          </div>
          <p className="muted small">Filters affect this list only; totals above remain unfiltered. Showing {filteredRows.length} of {summary.rows.length} rows.</p>
          {filteredRows.length === 0 ? <Empty title="No rows match these filters" /> : (
          <div className="record-list">
            {filteredRows.map((row) => (
              <details className="record" key={row.activity_id}>
                <summary>
                  <span>
                    <strong>{row.period}</strong> · {row.activity_type.replaceAll('_', ' ')} ·{' '}
                    {fmt(row.quantity)} {row.unit}
                  </span>
                  <span className="record-right">
                    <Badge tone="info">Scope {row.scope}</Badge>
                    <strong>{fmt(row.kg_co2e, 3)} kg {(row.emissions_label || summary.emissions_label).replace("2", "\u2082")}</strong>
                  </span>
                </summary>
                <div className="record-body">
                  <p className="formula">{row.formula}</p>
                  <table className="mini">
                    <thead>
                      <tr>
                        <th>Factor</th>
                        <th>Gas</th>
                        <th>Value</th>
                        <th>kg gas</th>
                        <th>{row.emissions_label === 'CO2' ? 'kg CO₂' : 'kg CO₂e'}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {row.factors.map((factor, index) => (
                        <tr key={`${factor.factor_id}-${index}`}>
                          <td>{factor.factor_id} {factor.source_url && <a href={factor.source_url} target="_blank" rel="noreferrer">{factor.source_organization} source</a>}</td>
                          <td>{factor.gas}</td>
                          <td>{fmt(factor.factor_value, 6)} {factor.factor_unit}</td>
                          <td>{fmt(factor.kg_gas, 6)}</td>
                          <td>{fmt(factor.kg_co2e, 6)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="button-row">
                    <label>Corrected quantity <input type="number" min="0" step="any" value={corrections[row.activity_id] ?? row.quantity} onChange={e => setCorrections({...corrections,[row.activity_id]:e.target.value})} /></label>
                    <button type="button" onClick={() => correct(row)}>Save correction and recalculate</button>
                    <button type="button" className="secondary" onClick={() => recalculate(row.activity_id)} disabled={busy === row.activity_id}>
                      {busy === row.activity_id ? 'Recalculating…' : 'Recalculate'}
                    </button>
                    <span className="muted small">Activity #{row.activity_id} · Document {row.document_id ?? 'manual'}</span>
                  </div>
                </div>
              </details>
            ))}
          </div>
          )}
          </>
        )}
      </Panel>

      <Panel
        title="Blocked or unavailable calculations"
        subtitle="Activities are retained but excluded from totals."
      >
        {summary.blocked.length === 0 ? (
          <p className="muted">No blocked activities.</p>
        ) : (
          <ul className="blocked-list">
            {summary.blocked.map((row) => (
              <li key={row.activity_id}>
                <div>
                  <strong>{row.period} · {row.activity_type.replaceAll('_', ' ')}</strong>
                  <span>{fmt(row.quantity)} {row.unit}</span>
                </div>
                <div>
                  <Badge tone="warn">{row.code}</Badge>
                  <p>{row.reason}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel title="Scope 3 coverage" subtitle="No full Scope 3 claim is made.">
        <p className="muted">
          Material and freight factors are marked unavailable in the supplied reference pack.
          Those activities are stored, shown above, and excluded from totals. Scope 1 fuel
          calculations are limited to stationary combustion with verified net calorific values.
        </p>
      </Panel>
    </>
  );
}
