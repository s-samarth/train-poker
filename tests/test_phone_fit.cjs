/* Real-browser check that a hand never needs scrolling: six phones of different sizes play one hand and
   every control must be on screen, unclipped and big enough to hit. Needs Playwright (docs/DEVELOPMENT.md).
   CHROME=/path/to/chrome picks the browser. SHOTS=dir also saves screenshots. */
const assert=require('assert/strict'),cp=require('child_process'),fs=require('fs'),net=require('net'),os=require('os'),path=require('path');
const {chromium}=(()=>{for(const m of ['playwright','playwright-core'])try{return require(m)}catch{}console.error('Playwright is not installed.');process.exit(2)})();
// Visible page area with the browser's own bars showing: small iPhone, older Android, iPhone, Android, large, sideways.
const SIZES=[[375,553],[360,620],[390,664],[412,730],[430,760],[740,340]],NAMES=['Samarth','Ben','Chetan','Diya','Venkateshwaran','Fatima'];
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
/* Runs in the page: everything wrong with what is visible right now. */
function inspect(){
 const out=[],W=innerWidth,H=innerHeight,root=document.documentElement;
 if(root.scrollHeight>H+1||root.scrollWidth>W+1)out.push('page scrolls: '+root.scrollWidth+'x'+root.scrollHeight);
 for(const e of document.querySelectorAll('#game button,#game canvas,#game .turnbar,#game .guide,#game .seat,#game .restcta p,#raiseAmount')){
  const r=e.getBoundingClientRect(),name=e.id||e.textContent.trim().slice(0,24);if(!r.width||e.closest('.restbody'))continue;
  if(r.left<-1||r.top<-1||r.right>W+1||r.bottom>H+1)out.push(name+' is off screen');
  if(e.tagName==='BUTTON'){if(r.height<(e.closest('#raisekeys')?30:43))out.push(name+' is only '+Math.round(r.height)+'px tall');if(e.scrollWidth>e.clientWidth+1)out.push(name+' text is cut off')}}
 const c=document.getElementById('fxphone').getBoundingClientRect();if(c.width&&c.height<180)out.push('cards get only '+Math.round(c.height)+'px');
 return out}
/* A free port, so a leftover server can never be mistaken for ours. */
const freePort=()=>new Promise(r=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>r(port))})});
async function play(browser,shared){
 const port=await freePort(); const dir=fs.mkdtempSync(path.join(os.tmpdir(),'train-poker-fit-')),base='http://127.0.0.1:'+port,label=shared?'ipad':'phones';
 fs.copyFileSync(path.resolve(__dirname,'..','train_poker.py'),path.join(dir,'train_poker.py'));
 const server=cp.spawn(process.env.PYTHON||'python3',[path.join(dir,'train_poker.py'),'--port',String(port)],{stdio:'ignore'}),phones=[],errors=[];let code='';
 try{
  for(let n=0;n<100;n++){try{if((await fetch(base)).ok)break}catch{}await sleep(50)}
  for(const [i,[width,height]] of SIZES.entries()){
   const page=await (await browser.newContext({viewport:{width,height},hasTouch:true,isMobile:true})).newPage();page.setDefaultTimeout(8000);page.on('pageerror',e=>errors.push(e.message));
   await page.goto(base);await page.fill('#name',NAMES[i]);if(code)await page.fill('#code',code);await page.tap('#joinform button');await page.waitForFunction(()=>state&&state.me!==null);code=await page.evaluate(()=>state.code);phones.push(page)}
  const host=phones[0],now=()=>host.evaluate(()=>state);
  const synced=async()=>{const rev=(await now()).revision;await Promise.all(phones.map(p=>p.waitForFunction(r=>state.revision>=r&&!busy,rev)))};
  const fits=async(what)=>{await synced();await Promise.all(phones.map(async(p,i)=>{const bad=await p.evaluate(inspect);if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,[label,what.replace(/ /g,'-'),SIZES[i].join('x')].join('_')+'.png')});assert.deepEqual(bad,[],label+', '+what+', '+SIZES[i].join('x'))}))};
  await fits('lobby');if(shared){await host.getByRole('button',{name:'Yes',exact:true}).tap();await host.waitForFunction(()=>state.settings.sharedTable)}
  await host.getByText('Start game',{exact:true}).tap();await host.waitForFunction(()=>state.phase!=='lobby');await fits('hand');
  // Everyone opens the raise sheet once on their turn; the first one stacks chips and throws them.
  for(let k=0;k<SIZES.length;k++){const p=phones[(await now()).turn],events=(await now()).actionEvents.at(-1)?.id||0;await p.waitForFunction(()=>myLegal());await p.tap('#raisebtn');
   assert.deepEqual(await p.evaluate(inspect),[],label+', raise sheet');if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,label+'_raise_'+k+'.png')});
   if(k===0){for(const d of '120')await p.tap('#raisekeys [data-k="'+d+'"]');await p.tap('#raisestack');await p.waitForFunction(()=>document.getElementById('throwgo').textContent==='Throw · Raise to 120');assert.deepEqual(await p.evaluate(inspect),[],label+', chips stacked');await p.tap('#throwgo')}
   else{await p.tap('#raisekeys [data-k="close"]');await p.tap('#mainbtn')}
   await host.waitForFunction(id=>(state.actionEvents.at(-1)?.id||0)>id,events)}
  await fits('flop');
  // A flick must not move the page, nor swallow the tap that follows it (BUILD_LOG FM#18): the loop below taps this phone next.
  const p=phones[(await now()).turn];await p.waitForFunction(()=>myLegal()&&!busy);const touch=await p.context().newCDPSession(p),at=(type,y)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x:20,y}]});
  await at('touchStart',420);for(let y=400;y>100;y-=40)await at('touchMove',y);await at('touchEnd');assert.equal(await p.evaluate(()=>scrollY+visualViewport.pageTop),0);
  for(let n=0;n<60&&(await now()).phase!=='done';n++){const s=await now(),q=phones[s.turn];await q.waitForFunction(()=>myLegal()&&!busy);await q.tap('#mainbtn');await host.waitForFunction(r=>state.revision>r,s.revision)}
  await fits('result');assert.deepEqual(errors,[]);console.log('PASS '+label+': lobby, hand, raise sheet, stacked chips, flop and result fit '+SIZES.map(s=>s.join('x')).join(', '));
 }catch(e){
  // Say what every phone was showing, so a failure in CI can be understood without a rerun.
  for(const [i,p] of phones.entries())console.error(label,SIZES[i].join('x'),await p.evaluate(()=>({turn:state?.turn,me:state?.me,rev:state?.revision,phase:state?.phase,busy,online,error:document.getElementById('error').textContent,main:document.getElementById('mainbtn').textContent,classes:document.getElementById('game').className})).catch(x=>x.message));
  throw e;
 }finally{server.kill();for(const p of phones)await p.context().close().catch(()=>{});fs.rmSync(dir,{recursive:true,force:true})}}
(async()=>{const browser=await chromium.launch(process.env.CHROME?{executablePath:process.env.CHROME}:{});
 for(const r of await Promise.allSettled([play(browser,true),play(browser,false)]))if(r.status==='rejected'){console.error(r.reason.stack);process.exitCode=1}
 await browser.close()})();
