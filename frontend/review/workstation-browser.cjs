/* Start the isolated workstation API and Vite first. Playwright is installed separately. */
const assert = require('node:assert/strict');
const {mkdir,writeFile} = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');

const base = process.env.APEX_PREVIEW_URL || 'http://127.0.0.1:5178';
const output = process.env.APEX_BROWSER_OUTPUT || '/tmp/apex-workstation-browser';
const screenshot = (page,name)=>page.screenshot({path:path.join(output,`${name}.png`),animations:'disabled'});
const urlFor = (domain,section)=>`${base}/?domain=${domain}&section=${section}&season=2025&round=4&session=R`;
const routes = [
  ['command','briefing','Race briefing','Race result at a glance'],
  ['command','atlas','Historical atlas','Registered layout available'],
  ['command','points','Championship record','Standings view'],
  ['command','conditions','Race conditions','Weather by session time'],
  ['track','circuit','Circuit Intelligence','Circuit evidence layer'],
  ['track','replay','Race Replay','Replay session time'],
  ['track','racing-line','Racing line analysis','Distance cursor'],
  ['field','drivers','Driver comparison','Matched race laps'],
  ['field','constructors','Constructor race pace','Eligible laps'],
  ['field','race-status','Classification & reliability','Filter by finishing status'],
  ['field','qualifying','Qualifying','Qualifying times by segment'],
  ['racecraft','overview','Race control','Event evidence'],
  ['racecraft','overtakes','Overtake autopsy','Stored evidence nodes'],
  ['racecraft','encounters','Competitive encounters','Stored evidence nodes'],
  ['racecraft','incidents','Incident archive','Event evidence'],
  ['tyres','stints','Stint explorer','Field stint timeline'],
  ['tyres','compounds','Compound comparison','Recorded lap time distributions by compound'],
  ['tyres','degradation','Tyre degradation','Inspect recorded tyre age'],
  ['tyres','encounters','Tyres & racecraft','Encounter outcomes'],
  ['strategy','scenarios','Strategy decision lab','Pit time loss sensitivity'],
  ['strategy','observed','Recorded strategy','Driver stint timelines'],
  ['strategy','comparison','Compare pit strategies','Simulated time difference'],
  ['predictive','overview','Prediction command','Prediction command'],
  ['predictive','horizons','Overtake horizons','Research horizons'],
  ['predictive','validation','Model validation','Archived development evidence'],
  ['predictive','tyre-cliff','Tyre forecast study','Lap-time error'],
  ['predictive','prospective','Prospective readiness','Awaiting witnessed forecasts'],
  ['research','encounters','Research Intelligence','Encounter conversion'],
  ['research','origins','Encounter origin coverage','Recorded origin assignments'],
  ['research','physics','Vehicle physics evidence','Estimated quantity'],
  ['research','attribution','Driver–constructor separation','Race-pace error'],
  ['research','coverage','Data coverage','Race availability'],
];

async function run() {
  await mkdir(output,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.APEX_CHROME_PATH, headless:true});
  const errors = [];
  const timings = {};
  const checks = [];
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'no-preference'});
    page.setDefaultTimeout(8000);
    page.on('pageerror',error=>errors.push(error.message));
    async function open(domain,section) {
      await page.goto(urlFor(domain,section));
    }
    async function ready(domain,section,title,readyValue) {
      await page.getByRole('heading',{level:1,name:title}).waitFor();
      await page.getByRole('main').locator('section.desk-content').locator(
        `[aria-label=${JSON.stringify(readyValue)}], :text-is(${JSON.stringify(readyValue)})`
      ).first().waitFor();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${domain}/${section} overflow`);
    }
    for (const [domain,section,title,readyValue] of routes) {
      const started = performance.now();
      await open(domain,section);
      await ready(domain,section,title,readyValue);
      timings[`${domain}/${section}`] = Math.round(performance.now()-started);
      checks.push(`${domain}/${section} real evidence renders`);
      if (['briefing','circuit','replay','racing-line','overtakes','degradation','scenarios','validation','physics','drivers',
        'points','conditions','qualifying','comparison','prospective','origins'].includes(section) || domain==='tyres'&&section==='encounters') {
        await screenshot(page,`1440-${domain==='tyres'&&section==='encounters'?'tyre-encounters':section}`);
      }
    }
    await open('command','atlas');
    await page.getByPlaceholder('Grand Prix or circuit').fill('bahrain');
    await page.getByRole('button',{name:'2024 · Bahrain Grand Prix'}).click();
    await page.getByRole('heading',{name:'Race briefing'}).waitFor();
    assert.match(page.url(),/season=2024&round=1/);
    await page.keyboard.press('Control+k');
    await page.getByRole('textbox',{name:'Search workspaces'}).fill('racing line');
    await page.keyboard.press('Enter');
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    assert.match(page.url(),/section=racing-line.*season=2024/);
    assert.equal(await page.evaluate(()=>document.activeElement.id),'workbench');
    assert.equal(await page.getByLabel('Registered corner',{exact:true}).locator('option').count(),1);
    await page.goBack();
    await page.getByRole('heading',{name:'Race briefing'}).waitFor();
    await open('track','racing-line');
    await page.getByLabel('Registered corner',{exact:true}).selectOption('8');
    assert.match(page.url(),/corner=8/);
    await page.getByRole('heading',{name:'Segment inspector'}).waitFor();
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('select[aria-label="Registered corner"]')?.value==='8');
    checks.push('Atlas filter, race context, command keyboard focus, corner refresh and history');

    await page.goto(urlFor('racecraft','overtakes')+'&event=OVT-2025-04-L02-OCO-ALO');
    await page.getByRole('group',{name:'Stored evidence nodes'}).waitFor();
    await page.getByRole('button',{name:/Reconstruction/}).click();
    assert.ok(await page.getByText(/Reconstruction/).count()>1);
    await page.getByRole('button',{name:'Open replay'}).click();
    await page.getByLabel('Replay session time').waitFor();
    assert.match(page.url(),/event=OVT-2025-04/);
    await page.getByRole('button',{name:'Play',exact:true}).click();
    await page.getByRole('button',{name:'Pause',exact:true}).click();
    await page.getByRole('button',{name:'Reset replay'}).click();
    await page.getByLabel('Driver focus').selectOption('VER');
    await page.getByLabel('Jump to archived lap').selectOption('VER-10');
    assert.match(page.url(),/driver=VER.*time=/);
    checks.push('Stored overtake evidence, replay handoff, playback, reset and observed lap jump');

    await open('field','drivers');
    await page.getByRole('button',{name:'Compare telemetry'}).click();
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    assert.match(page.url(),/lapB=[A-Z]+-[0-9]+/);
    await page.getByLabel('Comparison lap driver').selectOption('');
    await page.getByText('Choose a comparison lap to see the time difference.').waitFor();
    checks.push('Paired development lap handoff and missing comparison');
    await page.goto(urlFor('track','racing-line')+'&lap=VER-999&lapB=PIA-10&lapC=PIA-10');
    await page.getByText(/Requested lap unavailable.*VER-999/).waitFor();
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    assert.equal(await page.getByLabel('Reference lap',{exact:true}).inputValue(),'PIA-10');
    assert.equal(await page.getByLabel('Comparison lap driver').inputValue(),'');
    checks.push('Unavailable reference and duplicate comparison retain one genuine lap');

    await open('research','physics');
    await page.getByLabel('Estimated quantity').selectOption('drag_proxy_inv_m');
    await page.getByRole('button',{name:'Review the archived sample lap'}).click();
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    assert.match(page.url(),/round=1.*lap=BOR-39/);
    checks.push('V5 archived physics quantity and source-lap handoff');

    await open('tyres','compounds');
    await page.getByLabel('Driver cohort').selectOption('VER');
    await page.getByLabel('Recorded tyre age').selectOption('old');
    await page.getByRole('group',{name:'Recorded lap time distributions by compound'}).waitFor();
    checks.push('Compound cohort and recorded age filters');

    await open('tyres','encounters');
    await page.getByLabel('Relative tyre age').selectOption('younger');
    await page.getByRole('button',{name:/^[A-Z]{3} \/ [A-Z]{3}$/}).last().click();
    await page.getByRole('group',{name:'Stored evidence nodes'}).waitFor();
    assert.match(page.url(),/event=ENC-2025-04.*eventPage=(50|100|150)/);
    checks.push('Tyre cohort filter and deep link to a later encounter page');

    await open('command','points');
    await page.getByLabel('Standings view').selectOption('constructor');
    await page.getByRole('rowheader',{name:'McLaren',exact:true}).waitFor();
    await page.getByLabel('Season').selectOption('2024');
    await page.getByText('24 calendar rounds',{exact:false}).waitFor();
    checks.push('Historical points scope, constructor grouping and season change');

    await open('command','briefing');
    await page.getByRole('button',{name:'Inspect the pass evidence'}).click();
    await page.getByText('On-track pass (detector classification)',{exact:true}).first().waitFor();
    await page.getByRole('button',{name:'Compare event lap'}).click();
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    assert.match(page.url(),/lap=OCO-2.*lapB=ALO-2/);
    const mode = page.getByRole('combobox',{name:'Presentation mode'});
    assert.equal(await mode.inputValue(),'explorer');
    await page.getByRole('button',{name:'More controls'}).click();
    await page.getByRole('button',{name:'Export segment'}).waitFor();
    await page.getByLabel('Registered corner',{exact:true}).selectOption('8');
    await page.waitForFunction(()=>document.querySelector('.rl-map-plane')?.style.transform!=='translate(0px, 0px) scale(1)');
    const compareContext = new URL(page.url()).searchParams.get('lapB');
    await mode.selectOption('researcher');
    assert.equal(new URL(page.url()).searchParams.get('lapB'),compareContext);
    assert.equal(new URL(page.url()).searchParams.get('corner'),'8');
    await page.getByRole('button',{name:'Acceleration',exact:true}).click();
    await page.getByText('Lap A · derived',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Intelligence Guide',exact:true}).click();
    const guide = page.getByRole('dialog',{name:'APEX Intelligence Guide'});
    const question = guide.getByLabel('Find a metric or ask what it means');
    await question.fill('What is a Brier score?');
    await guide.getByRole('button',{name:'Search',exact:true}).click();
    await guide.getByRole('heading',{name:'Brier score, calibration and uncertainty'}).waitFor();
    await screenshot(page,'1440-intelligence-guide');
    await question.fill('Who will win the next grand prix?');
    await question.press('Enter');
    await guide.getByText('The available evidence cannot answer that question.',{exact:false}).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await page.evaluate(()=>document.activeElement.textContent.trim()),'Intelligence Guide');
    checks.push('Explorer briefing to pass, paired telemetry, corner focus, researcher context and grounded Guide');

    await open('track','circuit');
    await page.getByRole('button',{name:'Encounter origins',exact:true}).click();
    await page.getByRole('button',{name:'Select turn 8',exact:true}).click();
    await page.getByText('0 passes / 1 resolved detector encounters.',{exact:false}).waitFor();
    await page.getByRole('button',{name:'Fit full circuit',exact:true}).click();
    checks.push('Observed zero conversions with a real denominator and reversible circuit focus');

    await open('research','origins');
    await page.getByLabel('Study season').selectOption('2022');
    await page.getByText('0 of 2,474 stored encounters have an origin marker',{exact:false}).waitFor();
    await page.getByRole('button',{name:'Bahrain Grand Prix',exact:true}).click();
    await page.getByRole('heading',{name:'Circuit Intelligence'}).waitFor();
    assert.match(page.url(),/season=2022&round=1/);
    checks.push('Origin study separates missing origins from absent events and opens a supporting race');

    await open('field','qualifying');
    await page.getByLabel('Qualifying segment').selectOption('q1_ms');
    await page.getByText('20 timed of 20 result records').waitFor();
    await page.getByText('Qualifying telemetry is unavailable',{exact:false}).waitFor();
    await open('command','conditions');
    await page.getByLabel('Weather measurement').selectOption('air_temp_c');
    const weather = page.getByLabel('Inspect weather sample');
    await weather.waitFor();
    const indices = await weather.locator('option').evaluateAll(options=>options.map(option=>option.value));
    await weather.selectOption(indices.at(-1));
    await page.getByRole('button',{name:'Open replay at this time'}).click();
    await page.getByRole('slider',{name:'Replay session time'}).waitFor();
    checks.push('Qualifying segment gaps and genuine weather-to-replay handoff');

    await open('research','coverage');
    await page.getByRole('heading',{name:'Audited archive channels'}).waitFor();
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('researcher');
    await page.getByText('Snapshot manifest SHA-256',{exact:false}).waitFor();
    await open('predictive','prospective');
    await page.getByRole('heading',{name:'Awaiting witnessed forecasts'}).waitFor();
    checks.push('Manifest-linked coverage and isolated prospective-readiness evidence');
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('explorer');

    await open('predictive','validation');
    const target = page.getByLabel('Prediction target');
    await target.selectOption({label:'Green-flag lap pace'});
    await page.getByText('A separate development benchmark is unavailable',{exact:false}).waitFor();
    await page.getByRole('button',{name:'Overview',exact:true}).click();
    await page.getByRole('button',{name:'Review benchmarks'}).click();
    await page.getByText('A separate development benchmark is unavailable',{exact:false}).waitFor();
    assert.match(page.url(),/model=next_lap_conditional_green_ms/);
    checks.push('Predictive benchmark gap and persisted model selection across workspaces');

    await open('strategy','scenarios');
    await page.getByLabel('Pit time loss (s)',{exact:true}).fill('0');
    await page.getByRole('button',{name:'Calculate scenario'}).click();
    await page.getByLabel('Inspect pit lap').selectOption('3');
    await page.getByLabel('Pit time loss sensitivity').selectOption('8');
    await page.getByText('Pit after 3 laps').waitFor();
    await page.getByRole('button',{name:'View recorded strategy'}).click();
    await page.getByRole('heading',{name:'Recorded strategy'}).waitFor();
    checks.push('Illustrative pit timing, sensitivity and observed strategy separation');

    await open('strategy','comparison');
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('researcher');
    await page.getByRole('columnheader',{name:'Mean simulation SE'}).waitFor();
    await page.getByLabel('Strategy B name').fill('Bahrain trial');
    await page.getByRole('button',{name:'Run comparison',exact:true}).click();
    await page.getByRole('heading',{name:/Bahrain trial/}).waitFor();
    const exported = page.waitForEvent('download');
    await page.getByRole('button',{name:'Export displayed run'}).click();
    assert.equal((await exported).suggestedFilename(),'apex-paired-strategy-comparison.json');
    checks.push('Paired strategy distributions, researcher risk columns, edit and reproducible export');
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('explorer');

    await open('command','briefing');
    await page.getByRole('heading',{name:'Race briefing'}).waitFor();
    await page.getByRole('combobox',{name:'Grand Prix'}).selectOption('extract');
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    await page.getByText('Bundled historical extract').waitFor();
    checks.push('Explicit offline Bahrain extract');

    for (const [width,height] of [[1280,800],[1920,1080],[390,844]]) {
      await page.setViewportSize({width,height});
      for (const spec of routes.filter(row=>['briefing','racing-line','degradation','validation'].includes(row[1]))) {
        await open(...spec);
        await ready(...spec);
        await screenshot(page,`${width}-${spec[1]}`);
      }
      checks.push(`${width}×${height} viewport fit for briefing, telemetry, tyres and validation`);
    }
    await open('racecraft','incidents');
    const mobileTab = page.getByRole('button',{name:'Incident archive',exact:true});
    await mobileTab.waitFor();
    const rect = await mobileTab.boundingBox();
    assert.ok(rect.x>=0&&rect.x+rect.width<=391,'Selected mobile tab is clipped');
    await page.locator('.desk-event-list button').first().click();
    await page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='Event evidence');
    await page.getByRole('button',{name:'Toggle navigation'}).click();
    await page.getByRole('button',{name:'Find a workspace'}).click();
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('button',{name:'Toggle navigation',includeHidden:true}).getAttribute('aria-expanded'),'true');
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('button',{name:'Toggle navigation'}).getAttribute('aria-expanded'),'false');
    checks.push('Mobile tab visibility, event inspection and nested Escape');
    await page.setViewportSize({width:1440,height:900});
    await open('track','racing-line');
    await page.setViewportSize({width:390,height:844});
    const activeLine = page.getByRole('button',{name:'Racing line',exact:true});
    await activeLine.waitFor();
    assert.ok(await activeLine.evaluate(node=>node.getBoundingClientRect().right<=node.closest('nav').getBoundingClientRect().right+1),
      'Active mobile workspace clipped after resize');
    await page.getByRole('button',{name:'Intelligence Guide',exact:true}).click();
    await page.getByRole('dialog',{name:'APEX Intelligence Guide'}).waitFor();
    await screenshot(page,'390-intelligence-guide');
    checks.push('Mobile resize keeps the active tab and Guide reachable');
    assert.deepEqual(errors,[]);
    await page.close();
  } finally {
    await browser.close();
    const results = {checks, timings_ms:timings, errors};
    await writeFile(path.join(output,'browser-results.json'),JSON.stringify(results,null,2)+'\n');
    console.log(JSON.stringify(results,null,2));
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
