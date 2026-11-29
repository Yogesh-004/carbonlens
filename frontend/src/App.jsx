import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './api';
import { Badge, ErrorNote } from './components/ui.jsx';
import Overview from './pages/Overview.jsx';
import BusinessPage from './pages/Business.jsx';
import Documents from './pages/Documents.jsx';
import Carbon from './pages/Carbon.jsx';
import Industrial from './pages/Industrial.jsx';
import Recommendations from './pages/Recommendations.jsx';
import Optimizer from './pages/Optimizer.jsx';
import PassportPage from './pages/Passport.jsx';
import Finance from './pages/Finance.jsx';
import Implementation from './pages/Implementation.jsx';

const NAV = [
  { group: 'Workspace', items: [
    { id: 'overview', label: 'Overview', component: Overview },
    { id: 'business', label: 'Business profile', component: BusinessPage },
  ]},
  { group: 'Carbon', items: [
    { id: 'documents', label: 'Document intelligence', component: Documents },
    { id: 'carbon', label: 'Carbon accounting', component: Carbon },
  ]},
  { group: 'Intelligence', items: [
    { id: 'industrial', label: 'Industrial intelligence', component: Industrial },
    { id: 'recommendations', label: 'Recommendations', component: Recommendations },
    { id: 'optimizer', label: 'Investment optimizer', component: Optimizer },
  ]},
  { group: 'Evidence & finance', items: [
    { id: 'implementation', label: 'Implementation tracking', component: Implementation },
    { id: 'passport', label: 'Carbon proof passport', component: PassportPage },
    { id: 'finance', label: 'Green finance', component: Finance },
  ]},
];

const ALL_ITEMS = NAV.flatMap((section) => section.items);

export default function App() {
  const [page, setPage] = useState('overview');
  const [businesses, setBusinesses] = useState([]);
  const [selectedId, setSelectedId] = useState(() => {
    const stored = window.localStorage.getItem('carbonlens.business');
    return stored ? Number(stored) : null;
  });
  const [health, setHealth] = useState(null);
  const [error, setError] = useState('');
  const [notice,setNotice]=useState('');
  const [workflow, setWorkflow] = useState(null);
  const [localModel,setLocalModel]=useState(null);
  useEffect(()=>{api.modelLocal().then(setLocalModel).catch(()=>setLocalModel({available:false,message:'Local model status unavailable; use explicit rules fallback.'}));},[]);
  useEffect(() => {
    let alive=true;
    const refresh=()=> { if(selectedId) api.workflow(selectedId).then(data=>alive && setWorkflow(data)).catch(err=>alive && setError(err.message)); else setWorkflow(null); };
    refresh(); window.addEventListener('carbonlens:changed',refresh);
    return ()=> {alive=false;window.removeEventListener('carbonlens:changed',refresh);};
  },[selectedId]);
  async function beginExample(reset=false) {
    try { const data=reset ? await api.resetExample(selectedId) : await api.example();
      await refreshBusinesses(); setSelectedId(data.business_id); setNotice('Guided Example ready. Inputs are labelled examples; results come from the actual engines.'); setPage('documents');
    } catch(err) {setError(err.message);}
  }


  const refreshBusinesses = useCallback(async () => {
    try {
      const rows = await api.businesses();
      setBusinesses(rows);
      setSelectedId((current) => {
        if (current && rows.some((row) => row.id === current)) return current;
        return rows.length ? rows[0].id : null;
      });
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    refreshBusinesses();
    api.health().then(setHealth).catch((err) => setError(err.message));
  }, [refreshBusinesses]);

  useEffect(() => {
    if (selectedId) window.localStorage.setItem('carbonlens.business', String(selectedId));
  }, [selectedId]);

  const business = useMemo(
    () => businesses.find((row) => row.id === selectedId) || null,
    [businesses, selectedId],
  );

  const active = ALL_ITEMS.find((item) => item.id === page) || ALL_ITEMS[0];
  const Page = active.component;

  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">CL</span>
          <div>
            <h1>CarbonLens</h1>
            <p>MSME carbon intelligence</p>
          </div>
        </div>

        <nav>
          {NAV.map((section) => (
            <div className="nav-group" key={section.group}>
              <span className="nav-label">{section.group}</span>
              {section.items.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={`nav-item ${page === item.id ? 'active' : ''}`}
                  aria-current={page === item.id ? "page" : undefined}
                  onClick={() => setPage(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <span className={`dot ${health ? 'ok' : 'off'}`} />
          <div>
            <strong>{health ? 'Backend connected' : 'Backend offline'}</strong>
            <small>
              {health
                ? `Local document extraction · Gemini optional`
                : 'Start the FastAPI server'}
            </small>
          </div>
        </div>
      </aside>

      <main className="main" id="main-content" tabIndex={-1}>
        <header className="topbar">
          <div>
            <span className="eyebrow">CarbonLens MSME · Prototype</span>
            <h2>{active.label}</h2>
          </div>
          <div className="topbar-actions">
            {health && (
              <Badge tone={health.models_available ? 'good' : 'warn'}>
                {health.models_available ? 'ML models loaded' : 'ML models not trained'}
              </Badge>
            )}
            <label className="inline-select">
              <span>Business</span>
              <select
                aria-label="Business"
                value={selectedId ?? ''}
                onChange={(e) => setSelectedId(e.target.value ? Number(e.target.value) : null)}
              >
                {businesses.length === 0 && <option value="">No businesses</option>}
                {businesses.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </header>

        <div className="context-banner" role="status">
          <strong>{/^(TEST|DEMO|EXAMPLE)/i.test(business?.name || '') ? 'Demonstration business' : 'Business records'}</strong>
          <span>Local demonstration environment | No authentication | Published cases and steel model results are separate references.</span>
        </div>
        {localModel && <p className="small muted" role="status">Local document model: {localModel.available ? `${localModel.model} available` : localModel.message}. OCR and carbon calculations require no external key.</p>}
        {notice && <div className="note note-info" role="status">{notice}<button className="link" onClick={()=>setNotice('')}>Close confirmation</button></div>}
        {error && <ErrorNote onDismiss={() => setError('')}>{error}</ErrorNote>}

        {page === 'overview' && <section className="journey-actions"><button onClick={()=>setPage('business')}>Start My Business</button><button className="secondary" onClick={()=>beginExample()}>Explore a Guided Example</button>{workflow?.mode === 'example' && <button className="secondary" onClick={()=>beginExample(true)}>Reset Guided Example</button>}</section>}
        {workflow && <section className="workflow-strip" aria-label="Business workflow">
          <p><strong>{workflow.mode === 'example' ? 'Explore CarbonLens - Guided Example' : 'My Business'}</strong> | Progress is based on saved records.</p>
          <div className="workflow-steps">{workflow.stages.map((stage,index)=><button key={stage.id} className={page===stage.id?'active':'secondary'} onClick={()=>setPage(stage.id)} aria-current={page===stage.id?'step':undefined}>{index+1}. {ALL_ITEMS.find(i=>i.id===stage.id)?.label} {stage.complete?'(saved)':'(pending)'}</button>)}</div>
          <button className="link" onClick={()=>setPage(workflow.next_stage)}>Resume next incomplete step</button>
          <button className="link" onClick={()=>setPage('finance')}>Prepare financing before implementation</button>
        </section>}
        <Page key={`${page}-${business?.id || "none"}`}
          workflow={workflow}
          onNotice={setNotice}
          onNavigate={setPage}
          business={business}
          businesses={businesses}
          health={health}
          onBusinessesChanged={refreshBusinesses}
          onSelectBusiness={setSelectedId}
          onError={setError}
        />

        {workflow && page !== 'overview' && <div className="journey-actions">
          <button className="secondary" onClick={()=>{const i=workflow.stages.findIndex(s=>s.id===page);setPage(i>0?workflow.stages[i-1].id:'overview');}}>Previous Step</button>
          <button onClick={()=>{const i=workflow.stages.findIndex(s=>s.id===page);setPage(workflow.stages[i+1]?.id || 'overview');}}>Continue to next step</button>
          <small>Continue does not save unsaved form inputs or mark a stage complete.</small>
        </div>}
        <footer className="footer">
          Local prototype · No fabricated emission factors or model metrics · Unverified
          activities are excluded from calculated totals.
        </footer>
      </main>
    </div>
  );
}
