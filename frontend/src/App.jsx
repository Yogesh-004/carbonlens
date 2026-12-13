import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import { Badge, Button3D, ErrorNote, Field, Loading, PageTransition, Panel, TextInput } from './components/ui.jsx';

function AuthGate({ onAuthed }) {
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const data = mode === 'login' ? await api.login({ email, password }) : await api.register({ email, password });
      onAuthed(data);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  return (
    <div className="auth-gate">
      <Panel title={mode === 'login' ? 'Sign in to CarbonLens' : 'Create your CarbonLens account'} subtitle="Your businesses and records are private to your account. Sessions use a secure HttpOnly cookie.">
        <div className="button-row" role="tablist" aria-label="Authentication mode">
          <button type="button" className={mode === 'login' ? '' : 'secondary'} onClick={() => setMode('login')}>Sign in</button>
          <button type="button" className={mode === 'register' ? '' : 'secondary'} onClick={() => setMode('register')}>Register</button>
        </div>
        {error && <div className="note note-error" role="alert">{error}</div>}
        <form className="form-grid" onSubmit={submit}>
          <Field label="Email"><TextInput type="email" required autoComplete="email" value={email} onChange={setEmail} /></Field>
          <Field label="Password" hint={mode === 'register' ? 'At least 8 characters.' : undefined}><TextInput type="password" required autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={setPassword} /></Field>
          <div className="form-actions"><Button3D type="submit" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</Button3D></div>
        </form>
      </Panel>
    </div>
  );
}

function NavIcon({ id }) {
  const common = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' };
  const paths = {
    overview: (<><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></>),
    business: (<><path d="M4 21h16" /><path d="M6 21V5a1 1 0 0 1 1-1h7v17" /><path d="M14 19V9h4a1 1 0 0 1 1 1v11" /><path d="M9 8h2M9 12h2M9 16h2" /></>),
    documents: (<><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /><path d="M8.5 13h7M8.5 17h5" /></>),
    carbon: (<><path d="M12 21c-4.2 0-7-3-7-7.2C5 8.6 8.8 4.6 12 3c3.2 1.6 7 5.6 7 10.8 0 4.2-2.8 7.2-7 7.2z" /><path d="M12 21v-9" /></>),
    industrial: (<><path d="M4 15a8 8 0 1 1 16 0" /><path d="M12 15l3.8-3.8" /><path d="M3 19h18" /></>),
    recommendations: (<><path d="M9 18h6M10 21h4" /><path d="M12 3a6 6 0 0 0-3.9 10.3c.6.5.9 1.1.9 1.7h6c0-.6.3-1.2.9-1.7A6 6 0 0 0 12 3z" /></>),
    optimizer: (<><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2.2" /><circle cx="9" cy="17" r="2.2" /></>),
    implementation: (<><rect x="6" y="4" width="12" height="17" rx="2" /><path d="M9.5 4.5a2.5 2.5 0 0 1 5 0" /><path d="M9 13.5l2 2 4-4.5" /></>),
    passport: (<><circle cx="12" cy="9" r="5" /><path d="M8.6 13.4 7 21l5-2.6L17 21l-1.6-7.6" /></>),
    finance: (<><rect x="3" y="6" width="18" height="12" rx="2" /><circle cx="12" cy="12" r="3" /><path d="M6.5 9.5h.01M17.5 14.5h.01" /></>),
  };
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false" {...common}>
      {paths[id]}
    </svg>
  );
}
import Overview from './pages/Overview.jsx';

// Non-overview pages load on demand (recharts-heavy pages split out of the
// initial bundle). Navigation labels and page ids are unchanged.
const BusinessPage = lazy(() => import('./pages/Business.jsx'));
const Documents = lazy(() => import('./pages/Documents.jsx'));
const Carbon = lazy(() => import('./pages/Carbon.jsx'));
const Industrial = lazy(() => import('./pages/Industrial.jsx'));
const Recommendations = lazy(() => import('./pages/Recommendations.jsx'));
const Optimizer = lazy(() => import('./pages/Optimizer.jsx'));
const PassportPage = lazy(() => import('./pages/Passport.jsx'));
const Finance = lazy(() => import('./pages/Finance.jsx'));
const Implementation = lazy(() => import('./pages/Implementation.jsx'));

const NAV = [
  { group: 'Workspace', items: [
    { id: 'overview', label: 'Overview', component: Overview },
    { id: 'business', label: 'Business profile', component: BusinessPage },
  ]},
  { group: 'Measure', items: [
    { id: 'documents', label: 'Document intelligence', component: Documents },
    { id: 'carbon', label: 'Carbon accounting', component: Carbon },
  ]},
  { group: 'Analyze', items: [
    { id: 'industrial', label: 'Industrial intelligence', component: Industrial },
    { id: 'recommendations', label: 'Recommendations', component: Recommendations },
  ]},
  { group: 'Improve', items: [
    { id: 'optimizer', label: 'Investment optimizer', component: Optimizer },
    { id: 'implementation', label: 'Implementation tracking', component: Implementation },
  ]},
  { group: 'Prove & Finance', items: [
    { id: 'passport', label: 'Carbon proof passport', component: PassportPage },
    { id: 'finance', label: 'Green finance', component: Finance },
  ]},
];

const ALL_ITEMS = NAV.flatMap((section) => section.items);
const PAGE_IDS = new Set(ALL_ITEMS.map((item) => item.id));

function pageFromHash() {
  const id = window.location.hash.replace(/^#\/?/, '').split('?')[0];
  return PAGE_IDS.has(id) ? id : 'overview';
}

export default function App() {
  const [page, setPage] = useState(pageFromHash);
  const mainRef = useRef(null);
  const scrollByPageRef = useRef({});
  const restoringRef = useRef(false);
  const navigate = useCallback((id) => {
    const target = PAGE_IDS.has(id) ? id : 'overview';
    if (window.location.hash === `#/${target}`) {
      window.scrollTo({ top: 0 });
      mainRef.current?.focus({ preventScroll: true });
    } else {
      window.location.hash = `/${target}`;
    }
  }, []);

  // URL is the source of truth for the active module (deep links, refresh,
  // Back/Forward). Forward navigation resets scroll + focus; Back/Forward
  // restores the previous scroll position for that page.
  useEffect(() => {
    if (!window.location.hash) window.history.replaceState(null, '', '#/overview');
    const onPop = () => { restoringRef.current = true; };
    const onHash = () => {
      const next = pageFromHash();
      setPage((current) => {
        if (next === current) return current;
        const restore = restoringRef.current;
        restoringRef.current = false;
        requestAnimationFrame(() => {
          if (restore) {
            window.scrollTo(0, scrollByPageRef.current[next] || 0);
          } else {
            window.scrollTo({ top: 0 });
            mainRef.current?.focus({ preventScroll: true });
          }
        });
        return next;
      });
    };
    const onScroll = () => { scrollByPageRef.current[pageFromHash()] = window.scrollY; };
    window.addEventListener('popstate', onPop);
    window.addEventListener('hashchange', onHash);
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('popstate', onPop);
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('scroll', onScroll);
    };
  }, []);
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
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [auth, setAuth] = useState(null);
  useEffect(() => {
    api.me().then(setAuth).catch(() => setAuth({ auth_required: false, authenticated: false, user: null }));
  }, []);
  async function handleLogout() {
    try { await api.logout(); } catch { /* cookie cleared below regardless */ }
    setAuth({ auth_required: true, authenticated: false, user: null });
    setBusinesses([]); setSelectedId(null); setWorkflow(null);
  }
  useEffect(()=>{api.modelLocal().then(setLocalModel).catch(()=>setLocalModel({available:false,message:'Local model status unavailable; use explicit rules fallback.'}));},[]);
  useEffect(() => {
    let alive=true;
    const refresh=()=> { if(selectedId) api.workflow(selectedId).then(data=>alive && setWorkflow(data)).catch(err=>alive && setError(err.message)); else setWorkflow(null); };
    refresh(); window.addEventListener('carbonlens:changed',refresh);
    return ()=> {alive=false;window.removeEventListener('carbonlens:changed',refresh);};
  },[selectedId]);
  async function beginExample(reset=false) {
    try { const data=reset ? await api.resetExample(selectedId) : await api.example();
      await refreshBusinesses(); setSelectedId(data.business_id); setNotice('Guided Example ready. Inputs are labelled examples; results come from the actual engines.'); navigate('documents');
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
  const activeGroup = NAV.find((section) => section.items.some((item) => item.id === active.id))?.group || '';
  const Page = active.component;

  if (!auth) return <Loading label="Loading CarbonLens…" />;
  if (auth.auth_required && !auth.authenticated) {
    return <AuthGate onAuthed={async (data) => { setAuth({ auth_required: true, authenticated: true, user: data.user }); await refreshBusinesses(); }} />;
  }

  return (
    <div className={`shell${collapsed ? ' nav-collapsed' : ''}`}>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      {drawerOpen && <button type="button" className="drawer-scrim" aria-label="Close navigation" onClick={() => setDrawerOpen(false)} />}
      <aside className={`sidebar${drawerOpen ? ' open' : ''}`}>
        <div className="brand">
          <span className="brand-mark">CL</span>
          <div className="brand-text">
            <h1>CarbonLens</h1>
            <p>Measure · Analyze · Improve</p>
          </div>
        </div>

        <nav>
          {NAV.map((section) => (
            <div className="nav-group" key={section.group}>
              <span className="nav-label">{section.group}</span>
              {section.items.map((item) => {
                const stage = workflow?.stages?.find((s) => s.id === item.id);
                const missingText = stage && !stage.complete ? (stage.missing?.join('; ') || '') : '';
                return (
                <button
                  type="button"
                  key={item.id}
                  className={`nav-item ${page === item.id ? 'active' : ''}`}
                  aria-label={item.label}
                  aria-current={page === item.id ? "page" : undefined}
                  title={missingText ? `${item.label} — missing: ${missingText}` : (collapsed ? item.label : undefined)}
                  onClick={() => { navigate(item.id); setDrawerOpen(false); }}
                >
                  <NavIcon id={item.id} />
                  <span className="nav-text">{item.label}</span>
                  {stage && !stage.complete && <span className="nav-status-dot" aria-hidden="true" />}
                  {stage && !stage.complete && <span className="sr-only">missing: {missingText}</span>}
                </button>
                );
              })}
            </div>
          ))}
        </nav>

        <button
          type="button"
          className="nav-collapse-btn"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed}
          onClick={() => setCollapsed((value) => !value)}
        >
          {collapsed ? '›' : '‹'}
        </button>

        <div className="sidebar-foot">
          <span className={`dot ${health ? 'ok' : 'off'}`} />
          <div className="foot-text">
            {auth.authenticated && <div><strong>{auth.user?.email}</strong><button type="button" className="link" onClick={handleLogout}>Sign out</button></div>}
            <strong>{health ? 'Backend connected' : 'Backend offline'}</strong>
            <small>
              {health
                ? `${localModel?.available ? `Ollama connected (${localModel.model})` : 'Ollama unavailable — rules fallback'} · Gemini ${health.gemini_configured ? 'configured' : 'off'} · OCR ${health.ocr_available ? 'available' : 'unavailable'}`
                : 'Start the FastAPI server'}
            </small>
          </div>
        </div>
      </aside>

      <main className="main" id="main-content" tabIndex={-1} ref={mainRef}>
        <header className="topbar">
          <div className="topbar-title">
            <button type="button" className="drawer-toggle secondary" aria-label="Open navigation" onClick={() => setDrawerOpen(true)}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true" focusable="false"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
              <span aria-hidden="true">Menu</span>
            </button>
            <div>
              <span className="eyebrow">{active.id === 'overview' ? 'CarbonLens MSME / Dashboard' : `CarbonLens MSME / ${activeGroup}`}</span>
              <h2>{active.label}</h2>
            </div>
          </div>
          <div className="topbar-actions">
            {health && (
              <Badge tone={health.models_available ? 'info' : 'neutral'}>
                {health.models_available ? 'Steel demo models loaded' : 'No demo models'}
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
          <strong>{/^(TEST|DEMO|EXAMPLE)/i.test(business?.name || '') || workflow?.mode === 'example' ? 'Demonstration business' : 'Business records'}</strong>
          <span>{/^(TEST|DEMO|EXAMPLE)/i.test(business?.name || '') || workflow?.mode === 'example'
            ? 'Example data is kept separate from real business records.'
            : auth.authenticated
              ? 'Secure workspace — your records are private to your account.'
              : 'Local demonstration environment. Sign-in is not required in this mode.'}</span>
        </div>
        {localModel && <p className="small muted" role="status">Local document model: {localModel.available ? `${localModel.model} available` : localModel.message}. OCR and carbon calculations require no external key.</p>}
        {notice && <div className="note note-info" role="status">{notice}<button className="link" onClick={()=>setNotice('')}>Close confirmation</button></div>}
        {error && <ErrorNote onDismiss={() => setError('')}>{error}</ErrorNote>}

        {page === 'overview' && <section className="journey-actions"><button onClick={()=>navigate('business')}>Start My Business</button><button className="secondary" onClick={()=>beginExample()}>Explore a Guided Example</button>{workflow?.mode === 'example' && <button className="secondary" onClick={()=>beginExample(true)}>Reset Guided Example</button>}</section>}
        {workflow && <section className="next-action-card" aria-label="Recommended next action">
          <div className="next-action-text">
            <strong>{workflow.mode === 'example' ? 'Guided Example — next recommended action' : 'Next recommended action'}</strong>
            <p>{workflow.next_action?.reason ? `Missing next: ${workflow.next_action.reason}.` : 'All modules have saved evidence.'}</p>
          </div>
          <Button3D onClick={()=>navigate(workflow.next_action?.stage || workflow.next_stage)}>
            {ALL_ITEMS.find(i=>i.id===(workflow.next_action?.stage||workflow.next_stage))?.label || 'Overview'} →
          </Button3D>
          <div className="workflow-steps" aria-label="Module status">
            {workflow.stages.map((stage)=>{ const item=ALL_ITEMS.find(i=>i.id===stage.id); return <button key={stage.id} type="button" className={page===stage.id?'active':(stage.complete?'done':'secondary')} onClick={()=>navigate(stage.id)} aria-current={page===stage.id?'step':undefined} title={stage.complete?'Saved evidence recorded':`Missing: ${(stage.missing||[]).join('; ')}`}>{item?.label} <span className="stage-state">{stage.complete?'· saved':`· missing: ${(stage.missing||[])[0]||'pending'}`}</span></button>; })}
          </div>
          <button className="link" onClick={()=>navigate('finance')}>Prepare financing documents (available any time)</button>
        </section>}
        <Suspense fallback={<Loading label="Loading page…" />}>
        <PageTransition key={`${page}-${business?.id || 'none'}`}>
        <Page key={`${page}-${business?.id || "none"}`}
          workflow={workflow}
          localModel={localModel}
          onNotice={setNotice}
          onNavigate={navigate}
          business={business}
          businesses={businesses}
          health={health}
          onBusinessesChanged={refreshBusinesses}
          onSelectBusiness={setSelectedId}
          onError={setError}
        />
        </PageTransition>
        </Suspense>

        <footer className="footer">
          Local prototype · No fabricated emission factors or model metrics · Unverified
          activities are excluded from calculated totals.
        </footer>
      </main>
    </div>
  );
}
