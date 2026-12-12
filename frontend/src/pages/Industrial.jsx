import React, { useEffect, useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import BusinessEnergy from '../components/BusinessEnergy.jsx';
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
  fmt,
} from '../components/ui.jsx';

const PROCESSES = ['knitting', 'dyeing', 'weaving', 'spinning', 'compacting', 'embroidery', 'other'];

function shortTime(value) {
  if (!value) return '';
  return value.slice(5, 16).replace('T', ' ');
}

export default function Industrial({ business, onError, workflow, onNavigate }) {
  const [status, setStatus] = useState(null);
  const [forecast, setForecast] = useState(null);
  const [anomalies, setAnomalies] = useState(null);
  const [loading, setLoading] = useState(true);
  const [benchForm, setBenchForm] = useState({ process: 'knitting', electricity_kwh: '', production_kg: '' });
  const [benchmark, setBenchmark] = useState(null);
  const [baseline, setBaseline] = useState(null);
  const [readiness, setReadiness] = useState(null);
  const [intensity, setIntensity] = useState(null);
  const [busy, setBusy] = useState('');

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      try {
        const statusRow = await api.modelStatus();
        if (cancelled) return;
        setStatus(statusRow);
        if (statusRow.available) {
          const [f, a] = await Promise.all([api.forecast(192), api.anomalies(192)]);
          if (cancelled) return;
          setForecast(f);
          setAnomalies(a);
        }
      } catch (err) {
        if (!cancelled) onError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setReadiness(null); setIntensity(null);
    if (!business) return;
    Promise.all([api.dataReadiness(business.id), api.energyIntensity(business.id, 'monthly')])
      .then(([r, i]) => { if (!cancelled) { setReadiness(r); setIntensity(i); } })
      .catch((err) => { if (!cancelled) onError(err.message); });
    return () => { cancelled = true; };
  }, [business?.id]);

  async function runBenchmark(event) {
    event.preventDefault();
    setBusy('benchmark');
    try {
      const params = { process: benchForm.process };
      if (benchForm.electricity_kwh !== '') params.electricity_kwh = benchForm.electricity_kwh;
      if (benchForm.production_kg !== '') params.production_kg = benchForm.production_kg;
      setBenchmark(await api.benchmark(params));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy('');
    }
  }

  async function trainBaseline() {
    if (!business) return;
    setBusy('baseline');
    try {
      setBaseline(await api.trainBaseline(business.id));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy('');
    }
  }

  if (loading) return <Loading label="Checking model artifacts…" />;

  const metrics = status?.metrics;
  const metadata = status?.metadata;

  return (
    <>
      <BusinessEnergy business={business} workflow={workflow} onError={onError} onNavigate={onNavigate}/>
      <details><summary>Advanced Analytics - charts, metrics and reference benchmarking</summary>
      <InfoNote tone="warn">
        <strong>Steel-industry demonstration.</strong> The forecasting and anomaly models are
        trained on the UCI Steel Industry Energy Consumption dataset. They are not validated for
        Indian textile MSMEs and must not be presented as textile models.
      </InfoNote>

      <div className="stat-grid">
        <Stat
          label="Forecast model"
          value={status?.available ? 'Loaded' : 'Not trained'}
          hint={metadata?.forecast?.algorithm || 'Run python train_models.py'}
          tone={status?.available ? 'good' : 'warn'}
        />
        <Stat
          label="Test MAE"
          value={metrics ? fmt(metrics.test?.selected_refit?.mae, 3) : '—'}
          hint="kWh, one 15-minute interval ahead"
        />
        <Stat
          label="Test RMSE"
          value={metrics ? fmt(metrics.test?.selected_refit?.rmse, 3) : '—'}
          hint={metrics ? `R² ${fmt(metrics.test.selected_refit.r2, 3)}` : 'No artifact'}
        />
        <Stat
          label="Anomalies flagged"
          value={anomalies ? fmt(anomalies.flagged_total, 0) : '—'}
          hint={anomalies ? `${fmt(anomalies.flagged_fraction * 100, 2)}% of records` : 'No artifact'}
          tone="warn"
        />
      </div>

      {!status?.available ? (
        <Panel title="Model artifacts unavailable">
          <Empty title="Run the training pipeline">
            <code>python train_models.py</code> reads the real UCI CSV and writes artifacts to
            <code> models/</code>. No synthetic fallback is used.
          </Empty>
        </Panel>
      ) : (
        <>
          <Panel
            title="Held-out forecast"
            subtitle={`${forecast?.split} · ${forecast?.test_start?.slice(0, 16)} → ${forecast?.test_end?.slice(0, 16)} · horizon: ${forecast?.horizon}`}
            actions={<Badge tone="info">steel domain</Badge>}
          >
            <div className="chart">
              <ResponsiveContainer width="100%" height={300}>
                <LineChart
                  data={(forecast?.points || []).map((point) => ({
                    time: shortTime(point.timestamp),
                    actual: Number(point.actual.toFixed(3)),
                    predicted: Number(point.predicted.toFixed(3)),
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#cfcfc6" />
                  <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={40} />
                  <YAxis tick={{ fontSize: 11 }} unit=" kWh" />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="actual" stroke="#177a5b" dot={false} strokeWidth={1.6} />
                  <Line type="monotone" dataKey="predicted" stroke="#b97a1e" dot={false} strokeWidth={1.4} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="muted small">{forecast?.forecast_type_explanation}</p>
            <p className="muted small">Training industry: steel · Prediction horizon: {forecast?.prediction_horizon || forecast?.horizon} · Feature consistency: {forecast?.feature_consistency?.status || 'unknown'} ({forecast?.feature_consistency?.feature_count || '—'} features, saved order).</p>
          </Panel>

          <div className="grid-2">
            <Panel title="Actual evaluation metrics" subtitle="Computed on the chronological test split.">
              <DataTable
                rowKey={(row) => row.model}
                rows={Object.entries(metrics?.test || {}).map(([model, values]) => ({ model, ...values }))}
                columns={[
                  { key: 'model', label: 'Model' },
                  { key: 'mae', label: 'MAE', render: (row) => fmt(row.mae, 3) },
                  { key: 'rmse', label: 'RMSE', render: (row) => fmt(row.rmse, 3) },
                  { key: 'r2', label: 'R²', render: (row) => fmt(row.r2, 3) },
                ]}
              />
              <p className="muted small">
                Selection rule: {metrics?.selection_rule}. Naive persistence is the baseline.
              </p>
              <p className="muted small">{forecast?.metrics_interpretation?.mae} {forecast?.metrics_interpretation?.rmse}</p>
            </Panel>

            <Panel title="Model card">
              <ul className="kv">
                <li><span>Dataset</span><strong>{metadata?.source_dataset?.provider}</strong></li>
                <li><span>Training records</span><strong>{fmt(metadata?.forecast?.training_records, 0)}</strong></li>
                <li><span>Test records</span><strong>{fmt(metadata?.forecast?.test_records, 0)}</strong></li>
                <li><span>Validated domain</span><strong>{metadata?.validated_domain}</strong></li>
                <li><span>Anomaly method</span><strong>{metadata?.anomaly?.algorithm}</strong></li>
              </ul>
              <ul className="limitations">
                {(metadata?.known_limitations || []).map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </Panel>
          </div>

          <Panel title="Anomaly scores" subtitle="Statistical deviation, not a confirmed fault.">
            <div className="chart">
              <ResponsiveContainer width="100%" height={280}>
                <LineChart
                  data={(anomalies?.points || []).map((point) => ({
                    time: shortTime(point.timestamp),
                    actual: Number(point.actual.toFixed(3)),
                    expected: Number(point.expected.toFixed(3)),
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#cfcfc6" />
                  <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={40} />
                  <YAxis tick={{ fontSize: 11 }} unit=" kWh" />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="actual" stroke="#177a5b" dot={false} />
                  <Line type="monotone" dataKey="expected" stroke="#b97a1e" dot={false} strokeDasharray="4 3" />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="muted small">{anomalies?.score_interpretation} {anomalies?.accuracy_note}</p>
            <DataTable
              empty="No flagged anomalies."
              rowKey={(row) => row.timestamp}
              rows={(anomalies?.top_anomalies || []).slice(0, 10)}
              columns={[
                { key: 'timestamp', label: 'Timestamp', render: (row) => row.timestamp.replace('T', ' ') },
                { key: 'actual', label: 'Actual kWh', render: (row) => fmt(row.actual, 3) },
                { key: 'expected', label: 'Expected kWh', render: (row) => fmt(row.expected, 3) },
                { key: 'deviation', label: 'Deviation', render: (row) => fmt(row.deviation, 3) },
                { key: 'deviation_percent_vs_expected', label: 'Deviation %', render: (row) => row.deviation_percent_vs_expected != null ? `${fmt(row.deviation_percent_vs_expected, 1)}%` : '—' },
                { key: 'score', label: 'Score', render: (row) => fmt(row.score, 4) },
                { key: 'severity_band', label: 'Severity band', render: (row) => <Badge tone={row.severity_band?.startsWith('high') ? 'warn' : 'info'}>{(row.severity_band || '—').replaceAll('_', ' ')}</Badge> },
                  { key: 'reason', label: 'Investigation', render: row => <details><summary>Why flagged?</summary><p><strong>What happened?</strong> {row.what_happened}</p><p><strong>How unusual was it?</strong> {row.how_unusual}</p><p><strong>Evidence:</strong> {row.evidence_summary ? `${row.evidence_summary.flagged_total} of ${row.evidence_summary.artifact_records} steel intervals flagged` : row.reason}</p>{row.hypotheses?.length>0&&<><p><strong>Hypotheses (unverified):</strong></p><ul>{row.hypotheses.map((h)=><li key={h}>{h}</li>)}</ul></>}{row.investigation_steps?.length>0&&<><p><strong>What to investigate:</strong></p><ol>{row.investigation_steps.map((s)=><li key={s}>{s}</li>)}</ol></>}<p>{row.suggested_investigation}</p><small>{row.expected_basis}</small></details> },
              ]}
            />
          </Panel>
        </>
      )}

      <Panel
        title="Business energy intensity & data readiness"
        subtitle="Period-matched confirmed electricity and production for the selected business. Derived values are labelled; unavailable is never shown as zero."
      >
        {!business ? (
          <Empty title="Select a business first" />
        ) : !readiness ? (
          <p className="muted">Loading data readiness…</p>
        ) : (
          <>
            <div className="stat-grid">
              <Stat label="Paired periods" value={`${readiness.coverage.paired_periods} / ${readiness.baseline_readiness.required_paired_periods}`} hint="Baseline gate (paired months)" />
              <Stat label="Data coverage" value={readiness.coverage.paired_fraction_of_union != null ? `${fmt(readiness.coverage.paired_fraction_of_union * 100, 0)}% paired` : '—'} hint={`${readiness.coverage.energy_only_periods.length} energy-only · ${readiness.coverage.production_only_periods.length} production-only`} tone={readiness.coverage.paired_fraction_of_union ? undefined : 'warn'} />
              <Stat label="Own baseline intensity" value={readiness.own_historical_baseline.available ? `${fmt(readiness.own_historical_baseline.median_intensity, 3)} ${readiness.own_historical_baseline.intensity_unit}` : 'Insufficient data'} hint={readiness.own_historical_baseline.available ? 'Median of own matched months' : 'Needs 3+ paired periods'} tone={readiness.own_historical_baseline.available ? undefined : 'warn'} />
              <Stat label="Latest intensity" value={(() => { const latest = [...(intensity?.periods || [])].reverse().find((row) => row.intensity_value != null); return latest ? `${fmt(latest.intensity_value, 3)} ${latest.intensity_unit}` : 'Unavailable'; })()} hint={(() => { const latest = [...(intensity?.periods || [])].reverse().find((row) => row.intensity_value != null); return latest ? `${latest.period} · derived` : 'No paired period yet'; })()} />
            </div>
            <p className="muted small">Period covered: {readiness.coverage.span_first_period || '—'} → {readiness.coverage.span_last_period || '—'}. Missing months in span: {readiness.coverage.missing_months_in_span.length ? readiness.coverage.missing_months_in_span.join(', ') : 'none'}.</p>
            {readiness.coverage.energy_only_periods.length > 0 && <p className="muted small">Energy without production: {readiness.coverage.energy_only_periods.join(', ')}.</p>}
            {readiness.coverage.production_only_periods.length > 0 && <p className="muted small">Production without confirmed energy: {readiness.coverage.production_only_periods.join(', ')}.</p>}
            <p className="muted small">Baseline readiness: <strong>{readiness.baseline_readiness.status.replaceAll('_', ' ')}</strong>. {readiness.business_forecast.reason}</p>
            {readiness.next_required_data.length > 0 ? (
              <InfoNote tone="warn"><strong>Next required data:</strong><ul>{readiness.next_required_data.map((item) => <li key={item}>{item}</li>)}</ul></InfoNote>
            ) : (
              <InfoNote tone="good">No gaps detected in the observed coverage. A training/validation plan must still be approved before any model is trained.</InfoNote>
            )}
          </>
        )}
      </Panel>

      <Panel
        title="Textile energy benchmarking"
        subtitle="Separate from the steel model. Compares like-for-like process records only."
      >
        <form className="form-grid" onSubmit={runBenchmark}>
          <Field label="Manufacturing process">
            <Select
              value={benchForm.process}
              onChange={(value) => setBenchForm({ ...benchForm, process: value })}
              options={PROCESSES}
            />
          </Field>
          <Field label="Electricity (kWh)">
            <NumberInput
              min={0}
              value={benchForm.electricity_kwh}
              onChange={(value) => setBenchForm({ ...benchForm, electricity_kwh: value })}
            />
          </Field>
          <Field label="Production (kg)">
            <NumberInput
              min={0}
              value={benchForm.production_kg}
              onChange={(value) => setBenchForm({ ...benchForm, production_kg: value })}
            />
          </Field>
          <div className="form-actions">
            <button type="submit" disabled={busy === 'benchmark'}>
              {busy === 'benchmark' ? 'Calculating…' : 'Compare'}
            </button>
          </div>
        </form>

        {benchmark && (
          <div className="benchmark-result">
            <div className="stat-grid">
              <Stat
                label="Your SEC"
                value={
                  benchmark.factory.specific_energy_consumption_kwh_per_kg != null
                    ? `${fmt(benchmark.factory.specific_energy_consumption_kwh_per_kg, 3)} kWh/kg`
                    : '—'
                }
              />
              {benchmark.comparison && (
                <Stat
                  label="Reference"
                  value={`${fmt(benchmark.comparison.reference_value, 3)} kWh/kg`}
                  hint={benchmark.comparison.reference_period}
                />
              )}
              {benchmark.comparison && (
                <Stat
                  label="Difference"
                  value={`${fmt(benchmark.comparison.difference_percent, 1)}%`}
                  hint={benchmark.comparison.geography}
                  tone={benchmark.comparison.difference > 0 ? 'warn' : 'good'}
                />
              )}
            </div>
            {benchmark.distribution && (
              <p className="muted">
                Published dyeing distribution: median {fmt(benchmark.distribution.median, 3)} kWh/kg
                across {benchmark.distribution.count} factories ({benchmark.distribution.source}).
              </p>
            )}
            {benchmark.comparison?.notes && <InfoNote tone="warn">{benchmark.comparison.notes}</InfoNote>}
            {benchmark.comparison && (
              <InfoNote tone="info">
                External published reference — not a regulatory limit and not your own historical baseline. Basis: {benchmark.comparison.comparison_basis || 'same-process reference'} Reference source:{' '}
                {benchmark.comparison.source_url ? <a href={benchmark.comparison.source_url} target="_blank" rel="noreferrer">{benchmark.comparison.source_url}</a> : 'see reference table'} ({benchmark.comparison.reference_period || 'period not recorded'}; {benchmark.comparison.geography || 'geography not recorded'}).
              </InfoNote>
            )}
            {!benchmark.available && <InfoNote tone="warn">{benchmark.message}</InfoNote>}
          </div>
        )}
      </Panel>

      <Panel
        title="Production-adjusted baseline"
        subtitle="Trains only on matched real production and electricity records for this business."
      >
        <div className="button-row">
          <button type="button" onClick={trainBaseline} disabled={!business || busy === 'baseline'}>
            {busy === 'baseline' ? 'Training…' : 'Train baseline model'}
          </button>
          {!business && <span className="muted small">Select a business first.</span>}
        </div>
        {readiness && <p className="muted small">Data readiness for the baseline gate: {readiness.baseline_readiness.paired_periods_available} of {readiness.baseline_readiness.required_paired_periods} paired periods ({readiness.baseline_readiness.status.replaceAll('_', ' ')}). Training uses real matched records only.</p>}
        {baseline && (
          <InfoNote tone={baseline.status === 'trained' ? 'good' : 'warn'}>
            {baseline.status === 'trained' ? (
              <>
                Trained on {baseline.records} records · MAE {fmt(baseline.metrics.mae, 3)} kWh · R²{' '}
                {fmt(baseline.metrics.r2, 3)}. Artifact: {baseline.artifact}
              </>
            ) : (
              `${baseline.message} (${baseline.records_available ?? 0} usable records, ${baseline.records_required ?? 12} required).`
            )}
          </InfoNote>
        )}
      </Panel>
      </details>
    </>
  );
}
