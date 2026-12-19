const {webkit} = require('playwright');
const assert = require('node:assert/strict');
const {mkdir,writeFile} = require('node:fs/promises');
const path = require('node:path');

const base = process.env.APEX_PREVIEW_URL || 'http://127.0.0.1:5178';
const output = process.env.APEX_BROWSER_OUTPUT || '/tmp/apex-phase2-webkit';
const cases = [
  ['command','briefing','Race briefing'],
  ['track','racing-line','Racing line analysis'],
  ['track','replay','Race Replay'],
  ['tyres','degradation','Tyre degradation'],
  ['strategy','comparison','Compare pit strategies'],
  ['predictive','validation','Model validation'],
  ['research','origins','Encounter origin coverage'],
  ['research','physics','Vehicle physics evidence'],
];

async function main() {
  await mkdir(output,{recursive:true});
  const browser = await webkit.launch();
  const page = await browser.newPage({viewport:{width:390,height:844},reducedMotion:'reduce'});
  const checks = [];
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  page.setDefaultTimeout(8500);
  try {
    for (const [domain,section,title] of cases) {
      await page.goto(`${base}/?domain=${domain}&section=${section}&season=2025&round=4&mode=researcher`);
      await page.getByRole('heading',{name:title,level:1}).waitFor();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),title);
      checks.push(title);
    }
    await page.getByRole('button',{name:'Intelligence Guide',exact:true}).click();
    await page.getByRole('dialog',{name:'APEX Intelligence Guide'}).getByRole('heading',{name:'What a vehicle-physics proxy can tell you'}).waitFor();
    assert.equal(await page.locator('.guide-dialog').evaluate(node=>getComputedStyle(node).animationName),'none');
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('dialog',{name:'APEX Intelligence Guide'}).count(),0);
    checks.push('Reduced-motion Guide opens, renders its relevant topic and closes');
    assert.deepEqual(errors,[]);
    const report = {viewport:[390,844],reducedMotion:true,checks,errors};
    await writeFile(path.join(output,'webkit-results.json'),JSON.stringify(report,null,2)+'\n');
    console.log(JSON.stringify(report,null,2));
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
