/* Installs no runtime dependency. Run with the separate Playwright test environment. */
const {mkdir} = require('node:fs/promises');
const {setTimeout:hold} = require('node:timers/promises');
const path = require('node:path');
const {chromium} = require('playwright');

const base = process.env.APEX_PREVIEW_URL || 'http://127.0.0.1:5178';
const output = process.env.APEX_BROWSER_OUTPUT || '/tmp/apex-phase2-walkthrough';

async function main() {
  await mkdir(output,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.APEX_CHROME_PATH,headless:true});
  const context = await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'no-preference',
    recordVideo:{dir:path.join(output,'video-cache'),size:{width:1280,height:800}}});
  try {
    const page = await context.newPage();
    const recording = page.video();
    page.setDefaultTimeout(8500);
    await page.goto(base+'/?domain=command&section=briefing&season=2025&round=4&mode=explorer');
    await page.getByRole('button',{name:'Inspect the pass evidence'}).waitFor();
    await hold(650);
    await page.getByRole('button',{name:'Inspect the pass evidence'}).click();
    await page.getByRole('button',{name:'How to read this event'}).click();
    const guide = page.getByRole('dialog',{name:'APEX Intelligence Guide'});
    await guide.getByRole('heading',{name:'What the archive can tell you about a pass'}).waitFor();
    await hold(1200);
    await page.keyboard.press('Escape');
    await page.getByRole('button',{name:'Compare event lap'}).click();
    await page.getByRole('slider',{name:'Distance cursor'}).waitFor();
    await page.getByLabel('Registered corner',{exact:true}).selectOption('8');
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('researcher');
    await page.getByRole('button',{name:'Acceleration',exact:true}).click();
    const plot = await page.getByRole('img',{name:/^Speed by distance/}).boundingBox();
    await page.mouse.move(plot.x+55,plot.y+40);
    await page.mouse.move(plot.x+plot.width-35,plot.y+40,{steps:49});
    await hold(750);
    await page.getByRole('navigation',{name:'Intelligence domains'}).getByRole('button',{name:'Strategy',exact:true}).click();
    await page.getByRole('button',{name:'Strategy comparison',exact:true}).click();
    await page.getByRole('heading',{name:'Simulated time difference'}).waitFor();
    await hold(925);
    await page.getByRole('combobox',{name:'Presentation mode'}).selectOption('explorer');
    await page.getByRole('button',{name:'Intelligence Guide',exact:true}).click();
    await guide.getByRole('heading',{name:'Reading a simulated strategy distribution'}).waitFor();
    await hold(1100);
    await context.close();
    await recording.saveAs(path.join(output,'APEX_PHASE_II_WALKTHROUGH.webm'));
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
