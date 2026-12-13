import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api, BASE } from '../api';
import {
  Badge,
  DataTable,
  Empty,
  Field,
  InfoNote,
  NumberInput,
  Panel,
  Select,
  TextInput,
  fmt,
  loadDraft,
  saveDraft,
  clearDraft,
} from '../components/ui.jsx';

const ACTIVITY_OPTIONS = [
  { value: 'grid_electricity', label: 'Grid electricity (kWh)' },
  { value: 'diesel', label: 'Diesel (kg)' },
  { value: 'lpg', label: 'LPG (kg)' },
  { value: 'petrol', label: 'Petrol (kg)' },
  { value: 'natural_gas', label: 'Natural gas (kg)' },
  { value: 'cotton_fibre', label: 'Cotton fibre (Scope 3, unavailable)' },
  { value: 'cotton_yarn', label: 'Cotton yarn (Scope 3, unavailable)' },
  { value: 'polyester_fibre', label: 'Polyester fibre (Scope 3, unavailable)' },
  { value: 'polyester_yarn', label: 'Polyester yarn (Scope 3, unavailable)' },
  { value: 'steel', label: 'Steel (Scope 3, unavailable)' },
  { value: 'paper_packaging', label: 'Paper packaging (Scope 3, unavailable)' },
  { value: 'plastic_packaging', label: 'Plastic packaging (Scope 3, unavailable)' },
  { value: 'road_freight', label: 'Road freight (Scope 3, unavailable)' },
];

const UNIT_OPTIONS = ['kWh', 'MWh', 'kg', 'tonne', 'L', 'm3', 'unit'];

const DOC_TYPES = [
  'electricity_bill',
  'diesel_bill',
  'lpg_bill',
  'petrol_receipt',
  'material_invoice',
  'production_record',
  'unknown',
];

const EMPTY_LINE = {
  description: '',
  activity_type: 'grid_electricity',
  quantity: '',
  unit: 'kWh',
  amount_inr: '',
};

const MANUAL = {
  activity_type: 'grid_electricity',
  quantity: '',
  unit: 'kWh',
  period: new Date().toISOString().slice(0, 7),
  amount_inr: '',
  usage_purpose: '',
};

export default function Documents({ business, onError, onNavigate, workflow, localModel }) {
  const [documents, setDocuments] = useState([]);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState('');
  const [active, setActive] = useState(null);
  const [meta, setMeta] = useState({ document_type: '', document_number: '', supplier_name: '', invoice_date: '', period: '', energy_tariff: '' });
  const [lines, setLines] = useState([]);
  const [extraction, setExtraction] = useState(null);
  const [message, setMessage] = useState('');
  const [manual, setManual] = useState(MANUAL);
  const [manualResult, setManualResult] = useState(null);
  const [provider, setProvider] = useState('local');
  const providerTouched = useRef(false);
  const [metaErrors, setMetaErrors] = useState({});

  // Default to TinyLlama only when Ollama is actually connected; otherwise
  // rules/OCR is the honest default (no silent AI labelling).
  useEffect(() => {
    if (localModel && !providerTouched.current) setProvider(localModel.available ? 'tinyllama' : 'local');
  }, [localModel]);
  const [production, setProduction] = useState({quantity:'',unit:'kg'});
  const [dragActive, setDragActive] = useState(false);

  // Persist unsaved review edits per business+document for this session.
  useEffect(() => {
    if (active && business) saveDraft(`cl-draft-doc-${business.id}-${active.id}`, { meta, lines, production });
  }, [meta, lines, production, active?.id, business?.id]);

  function pickFile(candidate) {
    if (!candidate) return;
    const ext = candidate.name.split('.').pop()?.toLowerCase();
    if (!['pdf', 'jpg', 'jpeg', 'png'].includes(ext)) { onError('Only PDF, JPG or PNG documents are supported.'); return; }
    if (candidate.size > 10 * 1024 * 1024) { onError('File exceeds the 10 MB limit.'); return; }
    setFile(candidate);
    setMessage(`Selected ${candidate.name}. Upload it, then run extraction and review every field before confirming.`);
  }

  async function loadExample(period) {
    try { const response=await fetch(`${BASE}/api/examples/${business.id}/document/${period}`); if(!response.ok) throw new Error('Example document unavailable');
      const doc=await api.uploadDocument(business.id,new File([await response.blob()],`EXAMPLE-${period}.pdf`,{type:'application/pdf'})); await refresh();openDocument(doc);
    } catch(err){onError(err.message);}
  }
  async function refresh() {
    if (!business) return;
    const rows = await api.documents(business.id);
    setDocuments(rows);
  }

  useEffect(() => {
    refresh().catch((err) => onError(err.message));
    setActive(null);
    setExtraction(null);
    setLines([]);
    setMessage('');
  }, [business?.id]);

  const periodFromDoc = (doc) =>
    doc?.confirmed_values?.period || (doc?.raw_extraction?.billing_period_end || doc?.invoice_date || '').slice(0, 7);

  function openDocument(doc) {
    setActive(doc);
    setExtraction(doc.raw_extraction || null);
    const draft = loadDraft(`cl-draft-doc-${business?.id}-${doc.id}`, null);
    setProduction(draft?.production || {quantity:doc.confirmed_values?.production_quantity ?? doc.raw_extraction?.production_quantity ?? '',unit:doc.confirmed_values?.production_unit || doc.raw_extraction?.production_unit || 'kg'});
    setMeta(draft?.meta || {
      document_type: doc.document_type || '',
      document_number: doc.document_number || '',
      supplier_name: doc.supplier_name || '',
      invoice_date: doc.invoice_date || '',
      period: periodFromDoc(doc),
      energy_tariff: doc.confirmed_values?.energy_tariff ?? doc.raw_extraction?.energy_tariff ?? '',
    });
    setLines(draft?.lines || (doc.confirmed_values?.line_items || doc.raw_extraction?.line_items || []));
    setMetaErrors({});
    setMessage(draft ? 'Unsaved review restored from this session. Confirm to save it permanently.' : '');
  }

  async function upload(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    if (!business || !file) return;
    setBusy('upload');
    try {
      const doc = await api.uploadDocument(business.id, file);
      setFile(null);
      formElement.reset();
      await refresh();
      openDocument(doc);
      setMessage('Uploaded. Run extraction or enter line items manually.');
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy('');
    }
  }

  async function extract() {
    if (!active) return;
    setBusy('extract');
    setMessage('');
    try {
      const result = await api.extractDocument(active.id, provider);
      setActive(result.document);
      setExtraction(result.extraction);
      setProduction({quantity:result.extraction.production_quantity ?? '',unit:result.extraction.production_unit || 'kg'});
      setMeta({
        document_type: result.extraction.document_type || '',
        document_number: result.extraction.document_number || '',
        supplier_name: result.extraction.supplier_name || '',
        invoice_date: result.extraction.invoice_date || '',
        period: (result.extraction.billing_period_end || result.extraction.invoice_date || '').slice(0, 7) || periodFromDoc(active),
        energy_tariff: result.extraction.energy_tariff ?? '',
      });
      setLines(
        (result.extraction.line_items || []).map((item) => ({
          description: item.description || '',
          activity_type: item.activity_type || '',
          quantity: item.quantity ?? '',
          unit: item.unit || '',
          amount_inr: item.amount_inr ?? '',
        })),
      );
      await refresh();
      setMessage('Extraction complete. Review every field before confirming.');
    } catch (err) {
      setMessage(
        err.status === 503
          ? `${err.message} Use manual line entry below. No values were invented.`
          : err.message,
      );
      if (err.status !== 503) onError(err.message);
    } finally {
      setBusy('');
    }
  }

  function updateLine(index, patch) {
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  }

  async function confirm() {
    if (!active) return;
    if (!meta.period) {
      setMetaErrors({ period: 'Reporting period (YYYY-MM) is required.' });
      requestAnimationFrame(() => document.querySelector('[aria-invalid="true"]')?.focus());
      return;
    }
    setMetaErrors({});
    if (lines.length === 0 && meta.document_type !== 'production_record') {
      onError('Add at least one line item before confirming.');
      return;
    }
    setBusy('confirm');
    try {
      const result = await api.confirmDocument({
        document_id: active.id,
        document_type: meta.document_type || null,
        document_number: meta.document_number || null,
        supplier_name: meta.supplier_name || null,
        invoice_date: meta.invoice_date || null,
        period: meta.period,
        total_amount_inr: extraction?.total_amount_inr ?? null,
        energy_tariff: meta.energy_tariff === '' ? null : Number(meta.energy_tariff),
        line_items: lines.map((line) => ({
          description: line.description || null,
          activity_type: line.activity_type,
          quantity: Number(line.quantity),
          unit: line.unit,
          amount_inr: line.amount_inr === '' ? null : Number(line.amount_inr),
        })),
        corrections: { reviewed: true },
        production_quantity: meta.document_type === 'production_record' && production.quantity !== '' ? Number(production.quantity) : null,
        production_unit: meta.document_type === 'production_record' ? production.unit : null,
      });
      clearDraft(`cl-draft-doc-${business.id}-${active.id}`);
      await refresh();
      setActive((current) => ({ ...current, status: 'confirmed' }));
      setMessage(
        result.production_id ? `Confirmed. Production record #${result.production_id} stored; no energy consumption inferred.` : `Confirmed. ${result.activity_ids.length} activity record(s) stored and calculated where a verified factor exists.`,
      );
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy('');
    }
  }

  async function submitManual(event) {
    event.preventDefault();
    if (!business) return;
    setBusy('manual');
    try {
      const activity = await api.manualActivity({
        business_id: business.id,
        activity_type: manual.activity_type,
        quantity: Number(manual.quantity),
        unit: manual.unit,
        period: manual.period,
        amount_inr: manual.amount_inr === '' ? null : Number(manual.amount_inr),
        usage_purpose: manual.usage_purpose || 'Manual entry',
      });
      setManual({ ...MANUAL, period: manual.period });
      setManualResult(activity);
      setMessage('Manual activity stored. It is labelled as manual, not AI-extracted.');
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy('');
    }
  }

  const extractionWarnings = extraction?.extraction_warnings || [];

  const docOptions = useMemo(() => DOC_TYPES.map((value) => ({ value, label: value })), []);

  if (!business) {
    return <Panel title="Document intelligence"><Empty title="Select a business first" /></Panel>;
  }

  return (
    <>
      <div className="context-banner"><strong>1. Upload</strong><span>2. Extract locally</span><span>3. Review and confirm</span><span>4. Calculate carbon automatically</span></div>
      {workflow?.mode==='example' && <div className="journey-actions"><button onClick={()=>loadExample('2025-04')}>Load Example baseline bill</button><button className="secondary" onClick={()=>loadExample('2025-06')}>Load Example current bill</button></div>}
      {busy==='extract' && <InfoNote>Processing document text / OCR and {provider==='tinyllama'?'TinyLlama interpretation with evidence validation':'selected extraction provider'}. Waiting for the backend result.</InfoNote>}
      {active?.status==='confirmed' && <button onClick={()=>onNavigate('carbon')}>View calculated carbon emissions</button>}

      <Panel
        title="Upload an MSME document"
        subtitle="PDF, JPG or PNG up to 10 MB. Local text extraction and OCR are the default; no API key is required."
      >
        <div
          className={`dropzone${dragActive ? ' drag-active' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setDragActive(true); }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => { e.preventDefault(); setDragActive(false); pickFile(e.dataTransfer.files?.[0] || null); }}
        >
          Drag &amp; drop a bill here, or choose a file. PDF, JPG or PNG up to 10 MB. Extracted values always require your review before confirmation.
          {file && <div><strong>{file.name}</strong> ({(file.size / 1024).toFixed(0)} KB)</div>}
        </div>
        <form className="inline-form" onSubmit={upload}>
          <input
            type="file"
            aria-label="Document file"
            accept=".pdf,.jpg,.jpeg,.png"
            onChange={(e) => pickFile(e.target.files?.[0] || null)}
          />
          <button type="submit" disabled={!file || busy === 'upload'}>
            {busy === 'upload' ? 'Uploading…' : 'Upload document'}
          </button>
        </form>
        <InfoNote tone="warn">
          Local extraction keeps documents on this computer. Gemini sends the selected document to Google only when explicitly selected. Manual entry remains available.
        </InfoNote>
      </Panel>

      <div className="grid-2">
        <Panel title="Documents" subtitle="Newest first.">
          <DataTable
            empty="No documents uploaded."
            rowKey={(row) => row.id}
            rows={documents}
            columns={[
              { key: 'id', label: '#', render: (row) => `#${row.id}` },
              { key: 'filename', label: 'File' },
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
                key: 'open',
                label: '',
                render: (row) => (
                  <button type="button" className="link" onClick={() => openDocument(row)}>
                    Open
                  </button>
                ),
              },
            ]}
          />
        </Panel>

        <Panel
          title={active ? `Document #${active.id}` : 'Review'}
          subtitle={active ? active.filename : 'Select a document to extract or correct values.'}
          actions={active && <Badge tone="neutral">{active.status}</Badge>}
        >
          {!active ? (
            <Empty title="No document selected" />
          ) : (
            <>
              <div className="button-row">
                <Field label="Extraction provider"><Select value={provider} onChange={(v) => { providerTouched.current = true; setProvider(v); }} options={[{value:'local',label:'Local OCR + rules'},{value:'tinyllama',label:'TinyLlama interpretation (only if connected)'},{value:'ollama',label:'Local Ollama (optional)'},{value:'gemini',label:'Gemini (external, optional)'},{value:'manual',label:'Manual entry'}]} /></Field>
                <button type="button" onClick={extract} disabled={busy === 'extract' || active.status === 'confirmed'}>
                  {busy === 'extract' ? 'Extracting…' : 'Extract document'}
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() =>
                    setLines((current) => [...current, { ...EMPTY_LINE }])
                  }
                >
                  Add line item
                </button>
              </div>

              {message && <InfoNote tone="info">{message}</InfoNote>}

              <div className="form-grid">
                <Field label="Document type">
                  <Select
                    value={meta.document_type}
                    onChange={(value) => setMeta({ ...meta, document_type: value })}
                    options={docOptions}
                  />
                </Field>
                <Field label="Document number">
                  <TextInput
                    value={meta.document_number}
                    onChange={(value) => setMeta({ ...meta, document_number: value })}
                  />
                </Field>
                <Field label="Supplier">
                  <TextInput
                    value={meta.supplier_name}
                    onChange={(value) => setMeta({ ...meta, supplier_name: value })}
                  />
                </Field>
                <Field label="Invoice date">
                  <TextInput
                    placeholder="YYYY-MM-DD"
                    value={meta.invoice_date}
                    onChange={(value) => setMeta({ ...meta, invoice_date: value })}
                  />
                </Field>
                <Field label="Reporting period" hint="Required. YYYY-MM" error={metaErrors.period}>
                  <TextInput
                    placeholder="YYYY-MM"
                    value={meta.period}
                    onChange={(value) => { setMeta({ ...meta, period: value }); if (metaErrors.period) setMetaErrors({}); }}
                  />
                </Field>
                <Field label="Energy tariff (INR/kWh)" hint="Optional. Enter to confirm the tariff with this document; blank leaves any extracted tariff unconfirmed.">
                  <NumberInput
                    min={0}
                    step="any"
                    value={meta.energy_tariff}
                    onChange={(value) => setMeta({ ...meta, energy_tariff: value })}
                  />
                </Field>
              </div>

              {extractionWarnings.length > 0 && (
                <InfoNote tone="warn">
                  Extraction warnings: {extractionWarnings.join(' · ')}
                </InfoNote>
              )}
              {active && <details><summary>View original document</summary><iframe title="Original business document" src={`${BASE}/api/documents/${active.id}/original?business_id=${business.id}`} style={{width:'100%',height:520,border:0}}/></details>}
              {extraction?.source_text && <details><summary>Original extraction evidence</summary><p>Provider: {extraction.provider}; quality: rule coverage, not calibrated confidence.</p><pre style={{whiteSpace:'pre-wrap'}} data-testid="extracted-source-text">{extraction.source_text}</pre><p>Fields supported by evidence: {extraction.quality?.fields_with_evidence}</p><div className="table-wrap"><table><thead><tr><th>Field</th><th>Value</th><th>Evidence</th><th>Review status</th></tr></thead><tbody>{Object.entries(extraction.evidence || {}).map(([key,item]) => <tr key={key}><td>{key.replaceAll('_',' ')}</td><td>{item.value ?? 'Missing'}</td><td>{item.text || 'Not established'}{item.page ? ` | Page ${item.page}` : ''}</td><td>{item.validation_status?.replaceAll('_',' ')}</td></tr>)}</tbody></table></div></details>}
              {meta.document_type === 'production_record' && <div className="form-grid"><Field label="Production quantity"><NumberInput min={0} value={production.quantity} onChange={quantity=>setProduction({...production,quantity})}/></Field><Field label="Production unit"><TextInput value={production.unit} onChange={unit=>setProduction({...production,unit})}/></Field></div>}

              {lines.length === 0 ? (
                <Empty title="No line items">
                  Run extraction or add a line item manually. Emissions are only calculated after
                  confirmation.
                </Empty>
              ) : (
                <div className="line-list">
                  {lines.map((line, index) => (
                    <div className="line-card" key={index}>
                      <div className="line-head">
                        <strong>Line {index + 1}</strong>
                        <button
                          type="button"
                          className="link danger"
                          onClick={() => setLines((current) => current.filter((_, i) => i !== index))}
                        >
                          Remove
                        </button>
                      </div>
                      <div className="form-grid">
                        <Field label="Description">
                          <TextInput
                            value={line.description}
                            onChange={(value) => updateLine(index, { description: value })}
                          />
                        </Field>
                        <Field label="Activity type">
                          <Select
                            value={line.activity_type}
                            onChange={(value) => updateLine(index, { activity_type: value })}
                            options={ACTIVITY_OPTIONS}
                          />
                        </Field>
                        <Field label="Quantity">
                          <NumberInput
                            min={0}
                            step="any"
                            value={line.quantity}
                            onChange={(value) => updateLine(index, { quantity: value })}
                          />
                        </Field>
                        <Field label="Unit">
                          <Select
                            value={line.unit}
                            onChange={(value) => updateLine(index, { unit: value })}
                            options={UNIT_OPTIONS}
                          />
                        </Field>
                        <Field label="Amount (INR)">
                          <NumberInput
                            min={0}
                            step="any"
                            value={line.amount_inr}
                            onChange={(value) => updateLine(index, { amount_inr: value })}
                          />
                        </Field>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="button-row">
                <button type="button" onClick={confirm} disabled={busy === 'confirm' || active.status === 'confirmed'}>
                  {busy === 'confirm' ? 'Confirming…' : 'Confirm & Calculate Emissions'}
                </button>
              </div>
              <p className="muted small">
                Original extracted values remain in the document record. Confirmations are stored
                with the corrected values and a timestamp.
              </p>
            </>
          )}
        </Panel>
      </div>

      <Panel
        title="Manual activity entry"
        subtitle="A first-class alternative when extraction is unavailable. Stored as source_type = manual."
      >
        <form className="form-grid" onSubmit={submitManual}>
          <Field label="Activity type">
            <Select
              value={manual.activity_type}
              onChange={(value) => setManual({ ...manual, activity_type: value })}
              options={ACTIVITY_OPTIONS}
            />
          </Field>
          <Field label="Quantity">
            <NumberInput
              required
              min={0}
              step="any"
              value={manual.quantity}
              onChange={(value) => setManual({ ...manual, quantity: value })}
            />
          </Field>
          <Field label="Unit">
            <Select
              value={manual.unit}
              onChange={(value) => setManual({ ...manual, unit: value })}
              options={UNIT_OPTIONS}
            />
          </Field>
          <Field label="Period" hint="YYYY-MM">
            <TextInput
              required
              value={manual.period}
              onChange={(value) => setManual({ ...manual, period: value })}
            />
          </Field>
          <Field label="Amount (INR)">
            <NumberInput
              min={0}
              step="any"
              value={manual.amount_inr}
              onChange={(value) => setManual({ ...manual, amount_inr: value })}
            />
          </Field>
          <Field label="Purpose">
            <TextInput
              value={manual.usage_purpose}
              onChange={(value) => setManual({ ...manual, usage_purpose: value })}
              placeholder="e.g. DG set diesel"
            />
          </Field>
          <div className="form-actions">
            <button type="submit" disabled={busy === 'manual'}>
              {busy === 'manual' ? 'Saving…' : 'Store manual activity'}
            </button>
          </div>
        </form>
        {manualResult && (
          <InfoNote tone="good">
            Stored activity #{manualResult.id} · {manualResult.activity_type} ·{' '}
            {fmt(manualResult.quantity)} {manualResult.unit} · status {manualResult.validation_status}
          </InfoNote>
        )}
        <InfoNote tone="warn">
          Diesel, LPG and petrol quantities in litres are blocked: the supplied reference pack has
          no verified density. Enter fuel mass in kilograms or use electricity, which has a
          published CEA factor.
        </InfoNote>
      </Panel>
    </>
  );
}
