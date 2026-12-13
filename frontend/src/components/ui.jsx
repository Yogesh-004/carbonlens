import React from 'react';

export function Panel({ title, subtitle, actions, children, className = '' }) {
  return (
    <section aria-label={title} className={`panel ${className}`}>
      {(title || actions) && (
        <div className="panel-head">
          <div>
            {title && <h2>{title}</h2>}
            {subtitle && <p className="panel-sub">{subtitle}</p>}
          </div>
          {actions && <div className="panel-actions">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint, tone = '' }) {
  return (
    <article className={`stat ${tone}`}>
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {hint && <span className="stat-hint">{hint}</span>}
    </article>
  );
}

export function Badge({ tone = 'neutral', children }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function Field({ label, hint, error, children, className = '' }) {
  const hintId = error ? `err-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}` : undefined;
  return (
    <label className={`field ${className}`}>
      <span>{label}</span>
      {React.isValidElement(children)
        ? React.cloneElement(children, {
            'aria-label': children.props['aria-label'] || label,
            ...(error ? { 'aria-invalid': true, 'aria-describedby': hintId } : {}),
          })
        : children}
      {hint && <small>{hint}</small>}
      {error && <small className="field-error" id={hintId} role="alert">{error}</small>}
    </label>
  );
}

/* Session-scoped form drafts: survive module navigation, scoped per business.
   Stored in sessionStorage (cleared when the tab closes); never sent to the API. */
export function loadDraft(key, fallback) {
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback;
  } catch { return fallback; }
}
export function saveDraft(key, value) {
  try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full/blocked: draft is best-effort */ }
}
export function clearDraft(key) {
  try { sessionStorage.removeItem(key); } catch { /* ignore */ }
}

export function TextInput({ value, onChange, ...props }) {
  return <input value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...props} />;
}

export function NumberInput({ value, onChange, ...props }) {
  return (
    <input
      type="number"
      value={value ?? ''}
      onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))}
      {...props}
    />
  );
}

export function Select({ value, onChange, options, ...props }) {
  return (
    <select value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...props}>
      {options.map((option) => (
        <option key={option.value ?? option} value={option.value ?? option}>
          {option.label ?? option}
        </option>
      ))}
    </select>
  );
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function ErrorNote({ children, onDismiss }) {
  if (!children) return null;
  return (
    <div className="note note-error" role="alert">
      <span>{children}</span>
      {onDismiss && (
        <button type="button" className="link" onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}

export function InfoNote({ children, tone = 'info' }) {
  return <div className={`note note-${tone}`}>{children}</div>;
}

export function Loading({ label = 'Loading…' }) {
  return <div className="loading">{label}</div>;
}

/* Phase 4B reusable interaction components (visual layer only; existing
   Stat/Badge/Panel remain the contract used by older pages). */
export function Button3D({ variant = 'primary', className = '', children, ...props }) {
  return (
    <button type={props.type || 'button'} {...props} className={`btn3d btn3d-${variant} ${className}`}>
      {children}
    </button>
  );
}

export function AnimatedNumber({ value, digits = 2, suffix = '', prefix = '', duration = 400 }) {
  const [display, setDisplay] = React.useState(0);
  React.useEffect(() => {
    const target = Number(value) || 0;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setDisplay(target); return; }
    let frame;
    const start = performance.now();
    const tick = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = target * eased;
      setDisplay(target >= 0 ? Math.max(0, next) : next);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);
  return <span>{prefix}{fmt(display, digits)}{suffix}</span>;
}

export function StatusPill({ tone = 'neutral', children }) {
  return <Badge tone={tone}>{children}</Badge>;
}

export function MetricCard(props) {
  return <Stat {...props} />;
}

export function SectionHeader({ eyebrow, title, subtitle, actions }) {
  return (
    <div className="section-header">
      {eyebrow && <span className="eyebrow">{eyebrow}</span>}
      <div className="panel-actions" style={{ justifyContent: 'space-between' }}>
        <div>
          <h2 style={{ margin: 0 }}>{title}</h2>
          {subtitle && <p className="panel-sub">{subtitle}</p>}
        </div>
        {actions}
      </div>
    </div>
  );
}

export function ChartPanel({ title, subtitle, actions, children, className = '' }) {
  return (
    <Panel title={title} subtitle={subtitle} actions={actions} className={`chart-panel ${className}`}>
      {children}
    </Panel>
  );
}

export function PageTransition({ children }) {
  return <div className="page-enter">{children}</div>;
}

export function DataTable({ columns, rows, rowKey, empty = 'No records.' }) {
  if (!rows?.length) return <Empty title={empty} />;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key}>{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={rowKey ? rowKey(row, index) : index}>
              {columns.map((column) => (
                <td key={column.key}>{column.render ? column.render(row) : row[column.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function fmt(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return Number(value).toLocaleString('en-IN', {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  });
}

export function money(value) {
  if (value === null || value === undefined) return '—';
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
}
