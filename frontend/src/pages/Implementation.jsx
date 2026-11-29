import React,{useEffect,useState} from 'react';
import {api} from '../api';
import {Panel,Field,Select,TextInput,NumberInput,InfoNote,money} from '../components/ui.jsx';
export default function Implementation({business,workflow,onError,onNavigate}) {
 const [plans,setPlans]=useState([]),[records,setRecords]=useState([]),[message,setMessage]=useState('');
 const [form,setForm]=useState({plan_id:'',status:'planned',implementation_date:'',actual_cost_inr:'',intervention_confirmed:false,evidence_references:'',operating_changes:'',simulated:false});
 const load=()=>business && Promise.all([api.investmentPlans(business.id),api.implementations(business.id)]).then(([p,r])=>{setPlans(p.filter(x=>x.result?.selected?.length));setRecords(r);});
 useEffect(()=>{load()?.catch(e=>onError(e.message));},[business?.id]);
 async function save(e) {e.preventDefault();try {await api.saveImplementation(business.id,{...form,plan_id:Number(form.plan_id),implementation_date:form.implementation_date||null,actual_cost_inr:form.actual_cost_inr===''?null:Number(form.actual_cost_inr),evidence_references:form.evidence_references.split(',').map(s=>s.trim()).filter(Boolean)});await load();setMessage('Implementation status saved. Upload performance evidence through Document Intelligence.');}catch(e){onError(e.message);}}
 function fillExample(){setForm({...form,plan_id:String(plans[0]?.id||''),status:'implemented',implementation_date:'2025-05-15',actual_cost_inr:plans[0]?.result?.totals?.investment_inr??'',intervention_confirmed:true,operating_changes:'SIMULATED installation; stable example production. Not a real intervention.',simulated:true,evidence_references:'SIMULATED installation declaration'});}
 return <Panel title="Track an improvement" subtitle="A saved investment plan is a proposal. Realized reduction evidence requires implementation and subsequent records.">
 {!business?<p>Select a business first.</p>:<><form className="form-grid" onSubmit={save}>
 <Field label="Saved investment plan"><Select value={form.plan_id} onChange={v=>setForm({...form,plan_id:v})} options={[{value:'',label:'Select a saved plan'},...plans.map(p=>({value:String(p.id),label:`Plan ${p.id} - ${money(p.result.totals.investment_inr)} - ${p.result.selected.map(x=>x.name).join(', ')}`}))]}/></Field>
 <Field label="Implementation status"><Select value={form.status} onChange={v=>setForm({...form,status:v})} options={['planned','financing_preparation','approved_by_business','implemented','awaiting_performance_evidence','evidence_available'].map(value=>({value,label:value.replaceAll('_',' ')}))}/></Field>
 <Field label="Actual implementation date"><TextInput type="date" value={form.implementation_date} onChange={v=>setForm({...form,implementation_date:v})}/></Field>
 <Field label="Actual investment cost (INR)"><NumberInput min={0} value={form.actual_cost_inr} onChange={v=>setForm({...form,actual_cost_inr:v})}/></Field>
 <Field label="Evidence references"><TextInput value={form.evidence_references} onChange={v=>setForm({...form,evidence_references:v})}/></Field>
 <Field label="Operating condition changes"><TextInput value={form.operating_changes} onChange={v=>setForm({...form,operating_changes:v})}/></Field>
 <label><input type="checkbox" checked={form.intervention_confirmed} onChange={e=>setForm({...form,intervention_confirmed:e.target.checked})}/>Intervention installation confirmed</label>
 <button type="submit" disabled={!form.plan_id}>Save implementation status</button>
 {workflow?.mode==='example'&&<button type="button" className="secondary" onClick={fillExample}>Fill Example implementation</button>}
 </form>{message&&<InfoNote>{message}</InfoNote>}
 {records.map(r=><article key={r.id}><strong>Plan {r.plan_id}: {r.status.replaceAll('_',' ')}</strong><p>{r.simulated?'SIMULATED example implementation. ':''}{r.implementation_date||'Implementation date pending'}</p><button className="link" onClick={()=>setForm({...r,plan_id:String(r.plan_id),implementation_date:r.implementation_date||'',actual_cost_inr:r.actual_cost_inr??'',evidence_references:r.evidence_references.join(', ')})}>Update this implementation</button></article>)}
 <div className="journey-actions"><button onClick={()=>onNavigate('documents')}>Upload subsequent performance documents</button><button className="secondary" onClick={()=>onNavigate('passport')}>Build evidence passport</button></div></>}
 </Panel>;
}
