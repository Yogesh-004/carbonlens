/* Real Playwright browser actions. Generated documents are TEST/DEMO fixtures only. */
const { chromium } = require('../../frontend/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const config = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const refs = JSON.parse(fs.readFileSync(path.join(config.folder, 'references.json'), 'utf8'));
const results = [], errors = [], network = [], responses = [];
let browser, context, page, bid, passport, downloaded;
const screenshots = path.join(config.folder, 'screenshots');
fs.mkdirSync(screenshots, {recursive:true});
const near = (a,b,t=1e-6) => assert.ok(Math.abs(a-b)<=t, `${a} != expected ${b}`);
const num = text => Number(text.replace(/[^0-9.\-]/g,''));
const panel = name => page.getByRole('region',{name,exact:true});
const stat = name => page.locator('.stat').filter({has:page.getByText(name,{exact:true})}).locator('.stat-value');
const nav = name => page.getByRole('button',{name,exact:true}).click();
const fill = (scope,label,value) => scope.getByLabel(label,{exact:true}).fill(String(value));
async function visible(locator) { await locator.waitFor({state:'visible'}); }
async function action(endpoint, method, fn, expected=200) {
  const [response] = await Promise.all([
    page.waitForResponse(r=>r.url().includes(endpoint)&&r.request().method()===method,{timeout:endpoint.includes('/documents/extract')?90000:20000}), fn()]);
  assert.equal(response.status(),expected,await response.text());
  return response.json();
}
function persist() { fs.writeFileSync(path.join(config.folder,'browser-results.json'),JSON.stringify(results,null,2)); }
async function test(name, expected, fn) {
  const started=Date.now(); const row={name,expected,status:'PASS',actual:'All browser and numerical assertions passed.'};
  try { await fn(); }
  catch(error) { row.status=error.blocked?'BLOCKED':'FAIL'; row.actual=error.stack||String(error); console.error(name,row.actual); }
  row.duration_seconds=(Date.now()-started)/1000;
  row.screenshot=path.join(screenshots,name+'.png');
  try { await page.evaluate(()=>window.scrollTo(0,0)); await page.waitForFunction(()=>window.scrollY===0); await page.screenshot({path:row.screenshot,fullPage:true}); }
  catch(error) {row.screenshot=null; row.actual+=' Screenshot unavailable: '+error.message;}
  row.trace=path.join(config.folder,'browser-trace.zip');
  results.push(row); persist(); console.log(name+': '+row.status);
}
async function upload(file, status=201) {
  await page.getByLabel('Document file').setInputFiles(path.join(config.folder,'fixtures',file));
  return action('/api/documents/upload','POST',()=>nav('Upload document'),status);
}
async function extract(status=200) {
  await page.getByLabel('Extraction provider',{exact:true}).selectOption('local');
  return action('/api/documents/extract','POST',()=>nav('Extract document'),status);
}
async function confirm() { return action('/api/documents/confirm','POST',()=>nav('Confirm & Calculate Emissions')); }
async function dismiss() { const button=page.getByRole('button',{name:'Dismiss',exact:true}); if(await button.count()) await button.click(); }

function enumerate(projects,budget,key) {
  let best=-Infinity;
  for(let mask=0;mask<(1<<projects.length);mask++) {
    const selected=projects.filter((_,i)=>mask&(1<<i)); const ids=new Set(selected.map(p=>p.project_id));
    if(selected.some(p=>!p.eligible || p.depends_on.some(id=>!ids.has(id)) || p.mutually_exclusive_with.some(id=>ids.has(id)))) continue;
    if(selected.reduce((s,p)=>s+p.cost_inr,0)>budget) continue;
    best=Math.max(best,selected.reduce((s,p)=>s+p[key],0));
  }
  return best;
}

async function main() {
  const candidates=[process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    'C:/Users/Lenovo/.cache/puppeteer/chrome/win64-152.0.7977.75/chrome-win64/chrome.exe'].filter(Boolean);
  const executablePath=candidates.find(file=>fs.existsSync(file));
  browser=await chromium.launch({headless:!config.headed, ...(executablePath?{executablePath}:{}), slowMo:config.headed?70:0});
  context=await browser.newContext({viewport:{width:1440,height:1000},acceptDownloads:true});
  await context.tracing.start({screenshots:true,snapshots:true,sources:true});
  // An allowlist prevents test documents from leaving the local app.
  await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    return ['127.0.0.1','localhost'].includes(url.hostname)||(url.protocol==='data:' || url.protocol==='blob:' || url.protocol==='chrome:' || (url.protocol==='chrome-extension:' && url.hostname==='mhjfbmdgcfjbbpaeojofohoefgiehjai'))?route.continue():route.abort();
  });
  page=await context.newPage(); page.setDefaultTimeout(20000);
  page.on('pageerror',e=>errors.push({kind:'pageerror',message:e.message}));
  page.on('console',m=>{if(m.type()==='error')errors.push({kind:'console',message:m.text()});});
  page.on('requestfailed',r=>network.push({url:r.url(),error:r.failure()?.errorText}));
  page.on('response',r=>{if(r.status()>=400) responses.push({url:r.url(),status:r.status()});});
  await page.goto(config.baseURL);
  await visible(page.getByText('Backend connected',{exact:true}));

  await test('A_business_registration','Register TEST business through React and retain it after refresh',async()=>{
    await nav('Business profile'); const form=panel('Register an MSME');
    await fill(form,'Business name',config.name); await fill(form,'Sector','Textile');
    await fill(form,'Location','TEST Indore'); await form.getByLabel('Manufacturing process',{exact:true}).selectOption('knitting');
    await fill(form,'Production unit','kg');
    const data=await action('/api/businesses','POST',()=>nav('Save business'),201); bid=data.id;
    await visible(panel('Active profile').getByText(config.name,{exact:true}));
    await page.reload(); await nav('Business profile');
    await visible(panel('Active profile').getByText(config.name,{exact:true}));
    assert.equal(await page.getByLabel('Business',{exact:true}).inputValue(),String(bid));
  });

  await test('B_digital_documents','Two actual PDFs yield distinct evidence-supported kWh, units and classification',async()=>{
    await nav('Document intelligence');
    for(const q of [1200,2400]) {
      await upload(`electricity-${q}.pdf`); const data=await extract();
      assert.equal(data.extraction_source,'local'); assert.equal(data.extraction.document_type,'electricity_bill');
      assert.equal(data.extraction.electricity_consumption_kwh,q);
      assert.equal(data.extraction.total_amount_inr,q*8+500);
      assert.equal(data.extraction.line_items[0].unit,'kWh');
      assert.ok(data.extraction.evidence.electricity_consumption_kwh.text.includes(String(q)));
      assert.equal(await page.locator('.line-card').getByLabel('Quantity',{exact:true}).inputValue(),String(q));
      await page.getByText('Original extraction evidence',{exact:true}).click();
      await visible(page.getByTestId('extracted-source-text'));
      assert.ok((await page.getByTestId('extracted-source-text').innerText()).includes(`Billed Units: ${q}`));
      await confirm(); await visible(page.getByText(/Confirmed\. 1 activity/));
    }
  });

  await test('B_scanned_document','Execute real installed OCR on a scanned image; extract 2400 kWh',async()=>{
    await upload('scanned-electricity.png'); const data=await extract();
    assert.equal(data.extraction.electricity_consumption_kwh,2400);
    assert.ok(['windows_ocr','paddleocr','tesseract'].includes(data.extraction.pages[0].engine));
    await page.getByText('Original extraction evidence',{exact:true}).click();
    await visible(page.getByTestId('extracted-source-text'));
  });

  await test('B_document_validation','Duplicate files rejected; missing quantities remain empty; invalid PDF rejected',async()=>{
    await upload('scanned-electricity.png',409); await visible(page.getByRole('alert')); await dismiss();
    await upload('missing-quantity.pdf'); const missing=await extract();
    assert.equal(missing.extraction.electricity_consumption_kwh,null); assert.equal(missing.extraction.line_items.length,0);
    await visible(page.getByText('No line items',{exact:true}));
    await upload('invalid.pdf'); const invalid=await extract(422);
    assert.equal(invalid.detail.code,'invalid_document'); await dismiss();
  });

  await test('C_carbon_accounting','Published factor arithmetic matches UI; persisted correction recalculates totals; unsupported factors blocked',async()=>{
    const factor=refs.factors.find(f=>f.factor_id==='CEA-2025-26'); assert.ok(factor);
    let summary=await action('/api/emissions/summary','GET',()=>nav('Carbon accounting'));
    near(summary.total_kg_co2e,(1200+2400)*Number(factor.factor_value));
    await visible(stat('Total calculated'));
    near(num(await stat('Total calculated').innerText()),summary.total_t_co2e,0.0001);
    const record=page.locator('details.record').filter({hasText:'2025-04'});
    await record.locator('summary').click(); await visible(record.getByRole('link',{name:'CEA source'}));
    assert.equal(await record.getByRole('link',{name:'CEA source'}).getAttribute('href'),factor.source_url);
    await fill(record,'Corrected quantity',1000);
    const updated=page.waitForResponse(r=>r.url().includes('/api/emissions/summary'));
    await action('/api/activities/','PUT',()=>record.getByRole('button',{name:'Save correction and recalculate'}).click());
    summary=await (await updated).json(); near(summary.total_kg_co2e,3400*Number(factor.factor_value));
    await nav('Document intelligence'); const manual=panel('Manual activity entry');
    await manual.getByLabel('Activity type',{exact:true}).selectOption('cotton_fibre');
    await fill(manual,'Quantity',10); await manual.getByLabel('Unit',{exact:true}).selectOption('kg'); await fill(manual,'Period','2025-05');
    const activity=await action('/api/activities/manual','POST',()=>nav('Store manual activity'),201);
    assert.equal(activity.validation_status,'blocked');
    summary=await action('/api/emissions/summary','GET',()=>nav('Carbon accounting'));
    near(summary.total_kg_co2e,3400*Number(factor.factor_value));
    await visible(panel('Blocked or unavailable calculations').getByText('factor_unavailable',{exact:true}));
  });

  await test('D_industrial_intelligence','Saved UCI metadata, evaluated predictions, anomaly scores and steel labels appear in React',async()=>{
    const metadataP=page.waitForResponse(r=>r.url().includes('/api/analytics/model-status'));
    const forecastP=page.waitForResponse(r=>r.url().includes('/api/analytics/forecast'));
    const anomalyP=page.waitForResponse(r=>r.url().includes('/api/analytics/anomalies'));
    await nav('Industrial intelligence');
    await page.getByText('Advanced Analytics - charts, metrics and reference benchmarking',{exact:true}).click();
    const metadata=await (await metadataP).json(), forecast=await (await forecastP).json(), anomalies=await (await anomalyP).json();
    assert.equal(metadata.available,true); assert.equal(metadata.metadata.source_dataset.sha256,refs.model_metadata.source_dataset.sha256);
    assert.deepEqual(forecast.points,refs.forecast_series.points.slice(-192));
    assert.deepEqual(anomalies.points,refs.anomaly_series.points.slice(-192));
    assert.equal(anomalies.flagged_total,refs.anomaly_series.flagged_total);
    await visible(page.getByText('Steel-industry demonstration.',{exact:true}));
    await visible(panel('Held-out forecast').locator('path.recharts-line-curve').first());
    near(num(await stat('Test MAE').innerText()),refs.evaluation_metrics.selected_refit_test.mae,.001);
    await visible(panel('Anomaly scores').getByRole('cell',{name:String(refs.anomaly_series.top_anomalies[0].score.toLocaleString('en-IN',{maximumFractionDigits:4}))}));
    await visible(panel('Textile energy benchmarking'));
  });

  await test('E_textile_benchmark','1200 kWh / 400 kg gives 3 kWh/kg; knitting compares like process; other unavailable',async()=>{
    await nav('Industrial intelligence'); const form=panel('Textile energy benchmarking');
    await fill(form,'Electricity (kWh)',1200); await fill(form,'Production (kg)',400);
    await form.getByLabel('Manufacturing process',{exact:true}).selectOption('knitting');
    const benchmark=await action('/api/analytics/benchmark','GET',()=>nav('Compare'));
    near(benchmark.factory.specific_energy_consumption_kwh_per_kg,1200/400);
    assert.ok(benchmark.references.every(r=>r.process==='knitting'));
    await visible(stat('Your SEC')); assert.equal(await stat('Your SEC').innerText(),'3 kWh/kg');
    await form.getByLabel('Manufacturing process',{exact:true}).selectOption('other');
    const missing=await action('/api/analytics/benchmark','GET',()=>nav('Compare'));
    assert.equal(missing.available,false); await visible(page.getByText(missing.message,{exact:true}));
  });

  await test('F_recommendations','Insufficient inputs produce no estimate; measured lighting inputs use library formula and visible sources',async()=>{
    await nav('Recommendations');
    const missing=await action('/api/recommendations','POST',()=>nav('Get recommendations'));
    assert.equal(missing.results.find(r=>r.action_id==='LED').estimate,null);
    const form=panel('Applicability inputs');
    await fill(form,'Industry','textile'); await fill(form,'Manufacturing process','knitting');
    await form.getByLabel('Equipment type',{exact:true}).selectOption('lighting');
    for(const [label,value] of [['Operating hours / year',2000],['Marginal tariff (INR/kWh)',8],['Light quantity',10],['Existing lamp watts',60],['Proposed lamp watts',9],['Quoted investment INR',20000]]) await fill(form,label,value);
    const result=await action('/api/recommendations','POST',()=>nav('Get recommendations'));
    const led=result.results.find(r=>r.action_id==='LED');
    near(led.estimate.annual_energy_savings_kwh,10*(60-9)*2000/1000);
    near(led.estimate.annual_savings_inr,10*(60-9)*2000/1000*8);
    assert.ok(JSON.stringify(refs.actions).includes(led.source_url));
    await visible(panel('Evidence-based recommendations').getByRole('link',{name:'Source',exact:true}).first());
    assert.ok((await page.locator('.action-card').filter({hasText:led.name}).innerText()).includes('8,160'));
    await page.getByLabel('Equipment type',{exact:true}).selectOption('motor');
    await visible(page.getByLabel('Motor shaft load kW',{exact:true}));
    await visible(page.getByLabel('Measured before kW',{exact:true}));
    await page.getByLabel('Equipment type',{exact:true}).selectOption('solar');
    await visible(page.getByLabel('Self-consumed solar kWh/yr',{exact:true}));
    await page.getByLabel('Equipment type',{exact:true}).selectOption('lighting');
  });

  const projects=[
    {project_id:'TEST-A',name:'TEST LED',cost_inr:40000,annual_savings_inr:24000,annual_carbon_reduction_kg:300,eligible:true,depends_on:[],mutually_exclusive_with:['TEST-C']},
    {project_id:'TEST-B',name:'TEST controls',cost_inr:60000,annual_savings_inr:50000,annual_carbon_reduction_kg:500,eligible:true,depends_on:['TEST-A'],mutually_exclusive_with:[]},
    {project_id:'TEST-C',name:'TEST replacement',cost_inr:100000,annual_savings_inr:65000,annual_carbon_reduction_kg:1000,eligible:true,depends_on:[],mutually_exclusive_with:['TEST-A']},
    {project_id:'TEST-D',name:'TEST ineligible',cost_inr:1000,annual_savings_inr:999999,annual_carbon_reduction_kg:99999,eligible:false,depends_on:[],mutually_exclusive_with:[]}
  ];
  await test('G_optimizer','Browser-entered project constraints yield enumerated optimum for 3 budgets and both objectives',async()=>{
    await nav('Investment optimizer');
    for(let i=0;i<projects.length;i++) {
      if(i) await nav('Add project'); const row=page.getByTestId('project-row-'+i), p=projects[i];
      for(const [label,value] of [['Project name',p.name],['Project ID',p.project_id],['Project cost',p.cost_inr],['Project savings',p.annual_savings_inr],['Project carbon',p.annual_carbon_reduction_kg],['Project dependencies',p.depends_on.join(',')],['Project exclusions',p.mutually_exclusive_with.join(',')]]) await fill(row,label,value);
      await row.getByLabel('Project eligible',{exact:true}).setChecked(p.eligible);
    }
    for(const objective of ['max_savings','max_carbon']) for(const budget of [50000,100000,200000]) {
      await fill(page,'Budget (INR)',budget); await page.getByLabel('Objective',{exact:true}).selectOption(objective);
      const result=await action('/api/optimizer','POST',()=>nav('Run optimizer'));
      assert.equal(result.status,'optimal'); const ids=new Set(result.selected.map(p=>p.project_id));
      assert.ok(!ids.has('TEST-D')); assert.ok(!ids.has('TEST-B')||ids.has('TEST-A')); assert.ok(!(ids.has('TEST-A')&&ids.has('TEST-C')));
      const cost=result.selected.reduce((s,p)=>s+p.cost_inr,0), savings=result.selected.reduce((s,p)=>s+p.annual_savings_inr,0);
      assert.ok(cost<=budget); near(result.totals.investment_inr,cost); near(result.totals.annual_savings_inr,savings);
      const key=objective==='max_savings'?'annual_savings_inr':'annual_carbon_reduction_kg';
      near(result.selected.reduce((s,p)=>s+p[key],0),enumerate(projects,budget,key));
      await visible(stat('Investment')); near(num(await stat('Investment').innerText()),cost);
      await page.screenshot({path:path.join(screenshots,`G-${objective}-${budget}.png`),fullPage:true});
    }
    await fill(page,'Budget (INR)',-1); await nav('Run optimizer');
    assert.equal(await page.getByLabel('Budget (INR)',{exact:true}).evaluate(e=>e.validity.valid),false);
    await fill(page,'Budget (INR)',200000);
  });

  await test('G_published_case_projects','Supplied intervention records load through UI and execute the actual solver',async()=>{
    await nav('Load published reference projects');
    await page.getByLabel('Objective',{exact:true}).selectOption('max_savings');
    const data=await action('/api/optimizer','POST',()=>nav('Run optimizer'));
    assert.equal(data.status,'optimal'); assert.ok(data.totals.investment_inr<=200000);
    assert.ok(data.selected.every(p=>p.evidence_status));
  });

  await test('H_passport','Actual comparison: -1200 kWh and -50%; evidence and unverified status persist after refresh',async()=>{
    await nav('Carbon proof passport');
    const form=panel('Before / after evidence');
    for(const [label,value] of [['Business name',config.name],['Intervention','TEST compressor maintenance'],['Equipment','TEST compressor'],['Baseline period','2025-04'],['Current period','2025-05'],['Baseline electricity (kWh)',2400],['Current electricity (kWh)',1200],['Baseline production',400],['Current production',400],['Production unit','kg'],['Tariff (INR/kWh)',8],['Document references','TEST generated bills; not independently verified']]) await fill(form,label,value);
    passport=await action('/api/passport/generate','POST',()=>nav('Generate passport'),201);
    near(passport.energy.absolute_change_kwh,-1200); near(passport.energy.percent_change,-50);
    assert.ok(passport.verification_status.includes('unadjusted'));
    await visible(page.getByRole('link',{name:'Download PDF',exact:true}));
    assert.ok((await panel('Passport '+passport.passport_id).innerText()).includes('Not independently verified'));
    await page.reload(); await nav('Carbon proof passport');
    await page.getByRole('button',{name:passport.passport_id,exact:true}).click();
    await visible(page.getByRole('link',{name:'Download PDF',exact:true}));
    assert.ok((await stat('Energy change').innerText()).includes('-1,200'));
    assert.ok((await page.getByTestId('passport-evidence').innerText()).includes('TEST generated bills'));
  });

  await test('I_pdf_download','Actual browser download is a valid PDF with the test business, calculation, sources and status',async()=>{
    const pending=page.waitForEvent('download'); await page.getByRole('link',{name:'Download PDF',exact:true}).click();
    const download=await pending; downloaded=path.join(config.folder,'passport.pdf'); await download.saveAs(downloaded);
    assert.ok(fs.readFileSync(downloaded).subarray(0,4).equals(Buffer.from('%PDF')));
    fs.writeFileSync(path.join(config.folder,'passport.json'),JSON.stringify(passport));
    const result=spawnSync(path.resolve('.venv/Scripts/python.exe'),['-m','tools.inspect_test_pdf',downloaded,path.join(config.folder,'passport.json')],{encoding:'utf8'});
    assert.equal(result.status,0,result.stdout+result.stderr);
  });

  await test('J_green_finance','Checklist changes documented readiness, uses reference schemes and never approval probability',async()=>{
    await nav('Green finance'); const form=panel('Documentation checklist');
    let result=await action('/api/finance/check','POST',()=>nav('Assess readiness'));
    const initial=result.completeness_percent;
    for(const box of await form.getByRole('checkbox').all()) await box.check();
    await fill(form,'Expected energy savings (%)',20); await fill(form,'Requested amount (INR)',100000);
    result=await action('/api/finance/check','POST',()=>nav('Assess readiness'));
    assert.equal(result.completeness_percent,100); assert.ok(initial<100);
    await visible(stat('Documentation completeness')); assert.equal(await stat('Documentation completeness').innerText(),'100%');
    assert.ok(result.completeness_explanation.includes('not an approval probability'));
    assert.ok(result.schemes.every(s=>JSON.stringify(refs.finance).includes(s.source_url)));
    await form.getByLabel('Equipment quotation',{exact:true}).uncheck();
    result=await action('/api/finance/check','POST',()=>nav('Assess readiness'));
    assert.ok(result.completeness_percent<100); assert.ok(result.missing_documents.includes('Equipment quotation'));
  });

  let exampleBid,examplePlan,exampleImplementation,examplePassport;
  await test('L_registration_continue','Save & Upload persists the business before navigating with its ID',async()=>{
    await nav('Business profile');const form=panel('Register an MSME');
    await fill(form,'Business name','TEST Continue '+config.name);await fill(form,'Location','TEST Tiruppur');
    const created=await action('/api/businesses','POST',()=>nav('Save & Upload Documents'),201);
    await visible(page.getByRole('heading',{name:'Document intelligence',exact:true}));
    assert.equal(await page.getByLabel('Business',{exact:true}).inputValue(),String(created.id));
  });
  await test('M_guided_example_tinyllama','Guided Example uses actual TinyLlama, contextual validation, distinct bills and automatic carbon calculations',async()=>{
    await nav('Overview');const created=await action('/api/examples/initialize','POST',()=>nav('Explore a Guided Example'));
    exampleBid=created.business_id;
    for(const [period,quantity,label] of [['2025-04',2400,'Load Example baseline bill'],['2025-06',1800,'Load Example current bill']]) {
      await action('/api/documents/upload','POST',()=>nav(label),201);
      await page.getByLabel('Extraction provider',{exact:true}).selectOption('tinyllama');
      const extracted=await action('/api/documents/extract','POST',()=>nav('Extract document'));
      assert.equal(extracted.extraction.provider,'tinyllama_validated');
      assert.equal(extracted.extraction.llm.inference_executed,true);
      assert.ok(extracted.extraction.llm.accepted_fields.includes('electricity_consumption_kwh'));
      assert.equal(extracted.extraction.electricity_consumption_kwh,quantity);
      await confirm();
    }
    const summaryP=page.waitForResponse(r=>r.url().includes('/api/emissions/summary'));
    await nav('View calculated carbon emissions');const summary=await (await summaryP).json();
    near(summary.total_kg_co2e,4200*.675);assert.equal(summary.emissions_label,'CO2');assert.equal(summary.rows.length,2);
  });
  await test('N_business_energy_and_real_inference','Numerical business history and production are separate from actual saved steel-model inference',async()=>{
    await nav('Industrial intelligence');await visible(panel('My Business Energy Intelligence'));
    near(num(await stat('Latest recorded consumption').innerText()),1800);
    near(num(await stat('Recorded change').innerText()),-600);
    await visible(page.getByText(/Forecast not available yet/));
    for(const period of ['2025-04','2025-06']) {
      await page.getByLabel('Matched production period',{exact:true}).selectOption(period);
      await nav('Fill Example production');await action('/api/production','POST',()=>nav('Save matched production'),201);
    }
    await visible(stat('Energy per production unit').filter({hasText:'4.5 kWh/kg'}));
    near(num(await stat('Energy per production unit').innerText()),4.5);
    const responseP=page.waitForResponse(r=>r.url().includes('/api/analytics/steel-inference'),{timeout:90000});
    await nav('Run real steel model inference');const response=await responseP;assert.equal(response.status(),200);
    const inference=await response.json();assert.equal(inference.domain,'steel');assert.equal(inference.horizon_minutes,15);
    assert.ok(Number.isFinite(inference.predicted_kwh));
    await visible(stat('Next 15-minute prediction'));near(num(await stat('Next 15-minute prediction').innerText()),inference.predicted_kwh,.001);
  });
  await test('O_recommendation_investment_transfer','Automatically observed business evidence becomes a quantified selected project without retyping it',async()=>{
    const analyzed=page.waitForResponse(r=>r.url().includes(`/businesses/${exampleBid}/analyze`));
    await nav('Find Ways to Reduce My Energy Consumption');assert.ok((await (await analyzed).json()).length>0);
    await nav('Fill Example lighting assumptions');
    const result=await action('/api/recommendations','POST',()=>nav('Get recommendations'));
    const opportunity=result.results.find(r=>r.action_id==='LED');near(opportunity.estimate.annual_energy_savings_kwh,1020);
    await action(`/recommendations/${opportunity.recommendation_id}/select`,'POST',()=>panel('Evidence-based recommendations').getByRole('button',{name:'Add to Investment Plan',exact:true}).first().click());
    await nav('Create My Investment Plan');await visible(page.getByLabel('Project name',{exact:true}).first());
    assert.equal(await page.getByLabel('Project name',{exact:true}).first().inputValue(),opportunity.name);
    await nav('Fill Example budget');examplePlan=await action('/api/optimizer','POST',()=>nav('Run optimizer'));
    assert.equal(examplePlan.totals.investment_inr,10000);assert.ok(examplePlan.plan_id);
    await fill(panel('Investment scenario'),'Budget (INR)',5000);const lower=await action('/api/optimizer','POST',()=>nav('Run optimizer'));assert.equal(lower.selected.length,0);
    await fill(panel('Investment scenario'),'Budget (INR)',50000);examplePlan=await action('/api/optimizer','POST',()=>nav('Run optimizer'));
  });
  await test('P_implementation_passport_finance','Saved plan, simulated implementation and matched source documents generate a labelled evidence passport and financing checklist',async()=>{
    await nav('Save My Improvement Plan & Continue');await visible(panel('Track an improvement'));
    await nav('Fill Example implementation');exampleImplementation=await action(`/businesses/${exampleBid}/implementations`,'POST',()=>nav('Save implementation status'));
    assert.equal(exampleImplementation.simulated,true);assert.equal(exampleImplementation.plan_id,examplePlan.plan_id);
    await nav('Build evidence passport');
    await page.getByLabel('Implemented intervention',{exact:true}).selectOption(String(exampleImplementation.id));
    await page.getByLabel('Evidence baseline period',{exact:true}).selectOption('2025-04');
    await page.getByLabel('Evidence current period',{exact:true}).selectOption('2025-06');
    const prefill=await action('/passport-prefill','GET',()=>nav('Retrieve linked evidence'));
    assert.equal(prefill.equipment,'lighting');
    assert.equal(prefill.baseline_energy_kwh,2400);assert.equal(prefill.current_energy_kwh,1800);
    examplePassport=await action('/api/passport/generate','POST',()=>nav('Generate passport'),201);
    assert.equal(examplePassport.energy.absolute_change_kwh,-600);assert.equal(examplePassport.production.production_normalized_saving_kwh,600);
    assert.equal(examplePassport.data_mode,'EXAMPLE / SIMULATED');assert.equal(examplePassport.document_hashes.length,2);
    const downloadP=page.waitForEvent('download');await page.getByRole('link',{name:'Download PDF',exact:true}).click();const download=await downloadP;
    const file=path.join(config.folder,'guided-example-passport.pdf');await download.saveAs(file);
    fs.writeFileSync(path.join(config.folder,'guided-example-passport.json'),JSON.stringify(examplePassport));
    const inspected=spawnSync(path.resolve('.venv/Scripts/python.exe'),['-m','tools.inspect_test_pdf',file,path.join(config.folder,'guided-example-passport.json')],{encoding:'utf8'});
    assert.equal(inspected.status,0,inspected.stdout+inspected.stderr);
    await nav('Prepare My Green Finance Documents');await nav('Fill Example document checklist');const finance=await action('/api/finance/check','POST',()=>nav('Assess readiness'));
    assert.ok(finance.project_financial_information.some(p=>p.plan_id===examplePlan.plan_id));
    const checklistP=page.waitForEvent('download');await nav('Export financing checklist');await (await checklistP).saveAs(path.join(config.folder,'guided-finance-checklist.json'));
    await page.reload();await page.waitForFunction(id=>document.querySelector('select[aria-label="Business"]')?.value===String(id),exampleBid);assert.equal(await page.getByLabel('Business',{exact:true}).inputValue(),String(exampleBid));
    await page.getByLabel('Business',{exact:true}).selectOption(String(bid));await nav('Implementation tracking');
    assert.equal(await page.getByText('SIMULATED example implementation.',{exact:false}).count(),0);
    await page.getByLabel('Business',{exact:true}).selectOption(String(exampleBid));
  });

  await test('K_responsive_layout','Mobile dashboard stays within viewport and business context remains visible',async()=>{
    await nav('Overview'); await page.setViewportSize({width:768,height:1024});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth + 1),'Page overflows tablet viewport');
    await page.screenshot({path:path.join(config.folder,'screenshots','tablet-dashboard.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    await visible(page.getByRole('status').filter({hasText:'Demonstration business'}));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth + 1),'Page overflows mobile viewport');
    await page.screenshot({path:path.join(config.folder,'screenshots','mobile-dashboard.png'),fullPage:true});
    await page.setViewportSize({width:1440,height:1000});
  });

  await test('Q_url_routing','Deep link, refresh, Back and Forward preserve the active module',async()=>{
    await nav('Carbon accounting');
    assert.ok(page.url().includes('#/carbon'),'URL should contain #/carbon, got '+page.url());
    await visible(page.getByRole('heading',{name:'Carbon accounting'}));
    await page.reload();
    await visible(page.getByRole('heading',{name:'Carbon accounting'}));
    assert.ok(page.url().includes('#/carbon'),'Refresh should preserve #/carbon, got '+page.url());
    await page.goBack();
    await visible(page.getByRole('heading',{name:'Overview'}));
    await page.goForward();
    await visible(page.getByRole('heading',{name:'Carbon accounting'}));
  });

  await test('R_draft_persistence','Passport form draft survives module navigation within the session',async()=>{
    await nav('Carbon proof passport');
    await fill(page,'Intervention','Draft intervention 8B');
    await nav('Overview');
    await nav('Carbon proof passport');
    assert.equal(await page.getByLabel('Intervention',{exact:true}).inputValue(),'Draft intervention 8B');
  });

  await test('S_inline_validation','Invalid passport period shows inline error and focuses the field',async()=>{
    await fill(page,'Baseline electricity (kWh)','100');
    await fill(page,'Current electricity (kWh)','90');
    await fill(page,'Baseline period','2025-13');
    await page.getByRole('button',{name:'Generate passport',exact:true}).click();
    await visible(page.getByText('Use YYYY-MM (e.g. 2025-04).',{exact:true}));
    assert.equal(await page.evaluate(()=>document.activeElement?.getAttribute('aria-invalid')),'true');
  });

  await test('Z_browser_health' ,'No JavaScript runtime errors or unexpected HTTP 5xx responses',async()=>{
    assert.deepEqual(errors.filter(e=>e.kind==='pageerror'),[]);
    assert.deepEqual(errors.filter(e=>e.kind==='console'&&!/Failed to load resource: the server responded with a status of (409|422)/.test(e.message)),[]);
    assert.deepEqual(responses.filter(r=>r.status>=500),[]);
    assert.deepEqual(network.filter(r=>!(r.error.includes('ERR_ABORTED')&&r.url.includes('/api/reports/'))),[]);
    await nav('Overview'); await visible(page.getByText('Backend connected',{exact:true}));
    await visible(panel('Monthly emission trend').locator('.recharts-bar-rectangle path').first());
  });
  fs.writeFileSync(path.join(config.folder,'browser-errors.json'),JSON.stringify({errors,network,responses},null,2));
  await context.tracing.stop({path:path.join(config.folder,'browser-trace.zip')});
  persist();
  fs.writeFileSync(path.join(config.folder,'browser-complete.json'),JSON.stringify({completed:true}));
  if(config.keepOpen) {
    console.log('Demo complete. Final dashboard remains open. Close Chromium to finish and release isolated services.');
    await new Promise(resolve=>browser.on('disconnected',resolve));
  } else await browser.close();
  process.exitCode=results.some(r=>r.status!=='PASS')?1:0;
}
main().catch(async error=>{
  console.error(error);
  results.push({name:'browser runner',status:'BLOCKED',expected:'Complete actual browser workflows',actual:error.stack}); persist();
  if(context) { try { await context.tracing.stop({path:path.join(config.folder,'browser-trace.zip')}); } catch {} }
  fs.writeFileSync(path.join(config.folder,'browser-errors.json'),JSON.stringify({errors,network,responses},null,2));
  if(browser) await browser.close(); process.exitCode=1;
});
