import React,{useEffect,useState} from 'react';
import {api} from '../api';
import {Panel,Stat,Field,Select,NumberInput,InfoNote,fmt,money} from './ui.jsx';
export default function BusinessEnergy({business,workflow,onError,onNavigate}) {
 const [saving,setSaving]=useState(false);
 const [data,setData]=useState(null),[period,setPeriod]=useState(''),[production,setProduction]=useState(''),[inference,setInference]=useState(null),[index,setIndex]=useState(0),[busy,setBusy]=useState(false);
 const load=()=>business&&api.energy(business.id).then(d=>{setData(d);setPeriod(p=>p||d.latest?.period||'');});
 useEffect(()=>{load()?.catch(e=>onError(e.message));},[business?.id]);
 async function save(e){e.preventDefault();setSaving(true);try {await api.saveProduction({business_id:business.id,period,quantity:Number(production),unit:business.production_unit||'kg'});await load();}catch(e){onError(e.message);}finally{setSaving(false);}}
 async function infer(){setBusy(true);try {setInference(await api.inferSteel(index));}catch(e){onError(e.message);}finally{setBusy(false);}}
 return <>
 <Panel title="My Business Energy Intelligence" subtitle="Confirmed records for the selected business. A forecast is different from an efficiency target.">
 {!data?.latest?<p>Confirm an electricity bill to begin. No business forecast is inferred from demonstration data.</p>:<>
 <div className="stat-grid"><Stat label="Previous recorded consumption" value={data.previous?`${fmt(data.previous.electricity_kwh)} kWh`:'Another bill needed'} hint={data.previous?.period}/><Stat label="Latest recorded consumption" value={`${fmt(data.latest.electricity_kwh)} kWh`} hint={data.latest.period}/><Stat label="Recorded change" value={data.comparison?`${fmt(data.comparison.change_kwh)} kWh`:'Not available'} hint={data.comparison?.percent!=null?`${fmt(data.comparison.percent)}%`:''}/><Stat label="Latest recorded expenditure" value={data.latest.expenditure_inr!=null?money(data.latest.expenditure_inr):'Not recorded'}/><Stat label="Energy per production unit" value={data.latest.intensity!=null?`${fmt(data.latest.intensity,3)} kWh/${data.latest.production_unit}`:'Production record needed'}/></div>
 <InfoNote>{data.forecast.message}</InfoNote><p>{data.comparison?.basis}</p>
 {data.benchmark?.comparison && <p>Compatible process reference: {data.benchmark.comparison.reference_value} kWh/kg ({data.benchmark.comparison.reference_period}; {data.benchmark.comparison.geography}). Review boundary differences before drawing conclusions.</p>}
 <form className="form-grid" onSubmit={save}><Field label="Matched production period"><Select value={period} onChange={setPeriod} options={data.periods.map(r=>({value:r.period,label:r.period}))}/></Field><Field label={`Matched production quantity (${business.production_unit||'kg'})`}><NumberInput required step="any" min={0.001} value={production} onChange={setProduction}/></Field><button type="submit" disabled={saving}>{saving?"Saving production...":"Save matched production"}</button>{workflow?.mode==='example'&&<button type="button" className="secondary" onClick={()=>setProduction(400)}>Fill Example production</button>}</form>
 </>}
 <button onClick={()=>onNavigate('recommendations')}>Find Ways to Reduce My Energy Consumption</button>
 </Panel>
 <Panel title="Industrial AI Model Demonstration" subtitle="Real held-out UCI steel observations. One 15-minute interval ahead, never a textile monthly forecast.">
 <div className="form-grid"><Field label="Held-out observation index"><NumberInput min={0} max={5241} value={index} onChange={setIndex}/></Field><button disabled={busy} onClick={infer}>{busy?'Running saved models...':'Run real steel model inference'}</button></div>
 {inference&&<><div className="stat-grid"><Stat label="Previous 15-minute consumption" value={`${fmt(inference.previous_actual_kwh,3)} kWh`}/><Stat label="Next 15-minute prediction" value={`${fmt(inference.predicted_kwh,3)} kWh`} hint={inference.timestamp}/><Stat label="Predicted change" value={`${fmt(inference.predicted_change_kwh,3)} kWh`}/><Stat label="Observed held-out consumption" value={`${fmt(inference.actual_kwh,3)} kWh`}/><Stat label="Anomaly status" value={inference.flagged?'Investigation suggested':'Not flagged'}/></div><p>{inference.anomaly_interpretation}</p><details><summary>Anomaly threshold and observed conditions</summary><p>{inference.aggregate_rate_basis}</p><p>Previous load regime: {inference.conditions.previous_load_type}; hour: {inference.conditions.hour}; previous reactive energy: {inference.conditions.previous_reactive_kvarh} kVarh.</p></details></>}
 </Panel></>;
}
