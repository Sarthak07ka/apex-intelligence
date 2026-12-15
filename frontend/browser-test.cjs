// Run: APEX_BROWSER=/path/to/chromium node frontend/browser-test.cjs
const {chromium}=require(require.resolve('playwright',{paths:[process.cwd(),'/opt/codex/runtimes/codex-primary-runtime/dependencies/node/node_modules']}));
const fs=require('node:fs');
(async()=>{
 const b=await chromium.launch({headless:true,...(process.env.APEX_BROWSER?{executablePath:process.env.APEX_BROWSER}:{}),args:['--no-sandbox']});
 fs.mkdirSync('screenshots',{recursive:true});const reports=[];
 for(const width of [1440,768,375]){
  const p=await b.newPage({viewport:{width,height:1000},reducedMotion:'reduce'});const errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto(process.env.APEX_URL||'http://127.0.0.1:5173',{waitUntil:'domcontentloaded'});await p.getByRole('button',{name:'Enable development fixtures'}).click();
  for(const [i,view] of ['Command Centre','Interactive Circuit Intelligence','Race Replay Studio','Overtake Autopsy Studio'].entries()){
   await p.getByRole('button',{name:view,exact:true}).click();await p.waitForTimeout(150);await p.screenshot({path:`screenshots/apex-${width}-${i}.png`,fullPage:true});
   reports.push({width,view,errors:[...errors],...await p.evaluate(()=>({scrollWidth:document.documentElement.scrollWidth,viewport:innerWidth}))});
  }
  await p.close();
 }
 await b.close();fs.writeFileSync('screenshots/browser-report.json',JSON.stringify(reports,null,2));console.log(JSON.stringify(reports,null,2));if(reports.some(r=>r.errors.length||r.scrollWidth>r.viewport))process.exitCode=1;
})().catch(e=>{console.error(e.message);process.exitCode=1});
