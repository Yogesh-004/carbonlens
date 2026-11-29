import React, { useEffect, useState } from 'react';
import { api } from '../api';
import {
  Badge,
  DataTable,
  Empty,
  Field,
  NumberInput,
  Panel,
  Select,
  TextInput,
  fmt,
} from '../components/ui.jsx';

const PROCESSES = [
  'knitting',
  'weaving',
  'spinning',
  'dyeing',
  'printing',
  'garmenting',
  'compacting',
  'embroidery',
  'other',
];

const EMPTY = {
  name: '',
  sector: 'Textile',
  location: '',
  manufacturing_process: 'knitting',
  production_unit: 'kg',
  msme_registration: '',
};

export default function BusinessPage({ business, businesses, onBusinessesChanged, onSelectBusiness, onError, onNavigate, onNotice }) {
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [equipment, setEquipment] = useState([]);
  const [equipForm, setEquipForm] = useState({
    equipment_type: '',
    quantity: 1,
    rated_power_kw: '',
    operating_hours_per_day: '',
    age_years: '',
  });

  useEffect(() => {
    if (!business) {
      setEquipment([]);
      return;
    }
    api.equipment(business.id).then(setEquipment).catch((err) => onError(err.message));
  }, [business?.id]);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const created = await api.createBusiness(form);
      setForm(EMPTY);
      await onBusinessesChanged();
      onSelectBusiness(created.id);
      onNotice?.("Business registered successfully. Next step: Upload business documents to calculate your carbon footprint.");
      if(event.nativeEvent.submitter?.value === 'continue') onNavigate('documents');
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function addEquipment(event) {
    event.preventDefault();
    if (!business) return;
    try {
      await api.addEquipment(business.id, {
        equipment_type: equipForm.equipment_type,
        quantity: equipForm.quantity === '' ? null : Number(equipForm.quantity),
        rated_power_kw: equipForm.rated_power_kw === '' ? null : Number(equipForm.rated_power_kw),
        operating_hours_per_day:
          equipForm.operating_hours_per_day === ''
            ? null
            : Number(equipForm.operating_hours_per_day),
        age_years: equipForm.age_years === '' ? null : Number(equipForm.age_years),
      });
      setEquipForm({ equipment_type: '', quantity: 1, rated_power_kw: '', operating_hours_per_day: '', age_years: '' });
      setEquipment(await api.equipment(business.id));
    } catch (err) {
      onError(err.message);
    }
  }

  const completeness = business
    ? ['name', 'sector', 'location', 'manufacturing_process', 'production_unit', 'msme_registration'].filter(
        (key) => business[key],
      ).length
    : 0;

  return (
    <>
      <div className="grid-2">
        <Panel title="Register an MSME" subtitle="Minimum fields are required; the rest improve applicability checks.">
          <p>Supported documents: electricity bills, diesel and petrol receipts, LPG invoices, material invoices and production records.</p>
          <form className="form-grid" onSubmit={submit}>
            <Field label="Business name">
              <TextInput
                required
                maxLength={200}
                value={form.name}
                onChange={(value) => setForm({ ...form, name: value })}
              />
            </Field>
            <Field label="Sector">
              <TextInput
                required
                maxLength={100}
                value={form.sector}
                onChange={(value) => setForm({ ...form, sector: value })}
              />
            </Field>
            <Field label="Location">
              <TextInput
                required
                maxLength={200}
                value={form.location}
                onChange={(value) => setForm({ ...form, location: value })}
              />
            </Field>
            <Field label="Manufacturing process">
              <Select
                value={form.manufacturing_process}
                onChange={(value) => setForm({ ...form, manufacturing_process: value })}
                options={PROCESSES}
              />
            </Field>
            <Field label="Production unit">
              <TextInput
                value={form.production_unit}
                onChange={(value) => setForm({ ...form, production_unit: value })}
              />
            </Field>
            <Field label="MSME / Udyam registration" hint="Used only for the finance checklist.">
              <TextInput
                value={form.msme_registration}
                onChange={(value) => setForm({ ...form, msme_registration: value })}
              />
            </Field>
            <div className="form-actions">
              <button type="submit" disabled={busy}>
                {busy ? 'Saving…' : 'Save business'}
              </button>
            </div>
            <button type="submit" value="continue" disabled={busy}>Save &amp; Upload Documents</button>
          </form>
        </Panel>

        <Panel
          title="Active profile"
          subtitle="The selected business drives every calculation."
          actions={business && <Badge tone="info">{business.sector}</Badge>}
        >
          {!business ? (
            <Empty title="No business selected" />
          ) : (
            <>
              <ul className="kv">
                <li><span>Name</span><strong>{business.name}</strong></li>
                <li><span>Location</span><strong>{business.location}</strong></li>
                <li><span>Process</span><strong>{business.manufacturing_process || 'Not set'}</strong></li>
                <li><span>Production unit</span><strong>{business.production_unit || 'Not set'}</strong></li>
                <li><span>MSME registration</span><strong>{business.msme_registration ? 'Recorded' : 'Not recorded'}</strong></li>
              </ul>
              <div className="coverage">
                <div className="coverage-bar">
                  <span style={{ width: `${(completeness / 6) * 100}%` }} />
                </div>
                <p>{completeness} of 6 profile fields recorded.</p>
              </div>
            </>
          )}
        </Panel>
      </div>

      <Panel title="Registered businesses">
        <DataTable
          empty="No businesses registered."
          rowKey={(row) => row.id}
          rows={businesses}
          columns={[
            { key: 'name', label: 'Name' },
            { key: 'sector', label: 'Sector' },
            { key: 'location', label: 'Location' },
            { key: 'manufacturing_process', label: 'Process', render: (row) => row.manufacturing_process || '—' },
            {
              key: 'select',
              label: '',
              render: (row) =>
                row.id === business?.id ? (
                  <Badge tone="good">selected</Badge>
                ) : (
                  <button type="button" className="link" onClick={() => onSelectBusiness(row.id)}>
                    Select
                  </button>
                ),
            },
          ]}
        />
      </Panel>

      <Panel
        title="Equipment inventory"
        subtitle="Optional. Equipment details improve recommendation applicability; no savings are inferred without measured inputs."
      >
        {business ? (
          <>
            <form className="form-grid" onSubmit={addEquipment}>
              <Field label="Equipment type">
                <TextInput
                  required
                  value={equipForm.equipment_type}
                  onChange={(value) => setEquipForm({ ...equipForm, equipment_type: value })}
                  placeholder="e.g. knitting machine, compressor"
                />
              </Field>
              <Field label="Quantity">
                <NumberInput
                  min={0}
                  value={equipForm.quantity}
                  onChange={(value) => setEquipForm({ ...equipForm, quantity: value })}
                />
              </Field>
              <Field label="Rated power (kW)">
                <NumberInput
                  min={0}
                  value={equipForm.rated_power_kw}
                  onChange={(value) => setEquipForm({ ...equipForm, rated_power_kw: value })}
                />
              </Field>
              <Field label="Operating hours/day">
                <NumberInput
                  min={0}
                  max={24}
                  value={equipForm.operating_hours_per_day}
                  onChange={(value) => setEquipForm({ ...equipForm, operating_hours_per_day: value })}
                />
              </Field>
              <Field label="Age (years)">
                <NumberInput
                  min={0}
                  value={equipForm.age_years}
                  onChange={(value) => setEquipForm({ ...equipForm, age_years: value })}
                />
              </Field>
              <div className="form-actions">
                <button type="submit">Add equipment</button>
              </div>
            </form>
            <DataTable
              empty="No equipment recorded."
              rowKey={(row) => row.id}
              rows={equipment}
              columns={[
                { key: 'equipment_type', label: 'Equipment' },
                { key: 'quantity', label: 'Qty', render: (row) => fmt(row.quantity, 0) },
                { key: 'rated_power_kw', label: 'Rated kW', render: (row) => fmt(row.rated_power_kw, 2) },
                {
                  key: 'operating_hours_per_day',
                  label: 'Hours/day',
                  render: (row) => fmt(row.operating_hours_per_day, 1),
                },
                { key: 'age_years', label: 'Age (yr)', render: (row) => fmt(row.age_years, 1) },
              ]}
            />
          </>
        ) : (
          <Empty title="Select a business first" />
        )}
      </Panel>
    </>
  );
}
