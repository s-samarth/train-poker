/* End-to-end client-script test with six isolated simulated phone DOMs
   and a real HTTP server. No actual Android/iOS device is required. */
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),crypto=require('crypto').webcrypto,cp=require('child_process'),os=require('os'),path=require('path');
const source=path.resolve(__dirname,'..','train_poker.py'),dir=fs.mkdtempSync(path.join(os.tmpdir(),'train-poker-ui-'));
fs.copyFileSync(source,path.join(dir,'train_poker.py'));
// TRAIN_POKER_TEST_PORT plays against a server that is already running: the Android app, over adb forwarding.
const external=Number(process.env.TRAIN_POKER_TEST_PORT)||0,port=external||18901,base='http://127.0.0.1:'+port;
const server=external?{kill(){}}:cp.spawn('python',[path.join(dir,'train_poker.py'),'--port',String(port)],{stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function eventually(check){for(let n=0;n<180;n++){if(await check())return;await delay(25)}throw Error('Timed out')}
function client(storage=new Map(),search=''){
 const nodes=new Map(),prompts=[],listeners={};let disconnected=false;
 function classes(){const c=new Set();return {add(...x){x.forEach(v=>c.add(v))},remove(...x){x.forEach(v=>c.delete(v))},toggle(v,f){const on=f===undefined?!c.has(v):!!f;on?c.add(v):c.delete(v);return on},contains(v){return c.has(v)}}}
 function node(id){if(!nodes.has(id))nodes.set(id,{id,value:'',checked:false,innerHTML:'',textContent:'',open:false,classList:classes(),querySelector(){return null},setAttribute(k,v){this[k]=v}});return nodes.get(id)}
 const context={document:{getElementById:node,activeElement:null,hidden:false,addEventListener(k,fn){listeners[k]=fn}},window:{addEventListener(k,fn){listeners[k]=fn}},localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},location:{hostname:'127.0.0.1',port:String(port),origin:base,search},crypto,Uint8Array,URLSearchParams,AbortController,fetch:(url,opts)=>disconnected?Promise.reject(new Error('offline')):fetch(base+url,opts),setTimeout:(fn,ms)=>{const t=setTimeout(fn,ms);t.unref();return t},clearTimeout,setInterval:()=>0,confirm:()=>true,prompt:()=>prompts.shift()??null,console};
 vm.createContext(context);vm.runInContext(script,context);
 const read=()=>JSON.parse(vm.runInContext('JSON.stringify(state)',context)||'null');
 const idle=()=>eventually(()=>!vm.runInContext('busy||polling',context));
 async function poll(){await idle();await vm.runInContext('poll()',context);await idle();return read()}
 async function run(code){await idle();await vm.runInContext(code,context);await idle();return read()}
 // Between-hand and menu buttons are rendered as HTML; Fold, Check/Call and Raise are fixed elements.
 function buttons(){const mine=node('game').classList.contains('myturn')&&node('game').classList.contains('focus'),fixed=mine?['foldnear','mainbtn','raisebtn'].map(id=>({attrs:node(id).disabled?'disabled':'',text:node(id).textContent,handler:"$('"+id+"').onclick()"})):[];
  return fixed.concat(Array.from((node('actionpanel').innerHTML+node('menupanel').innerHTML).matchAll(/<button([^>]*)>(.*?)<\/button>/gs)).map(m=>({attrs:m[1],text:m[2].replace(/<[^>]*>/g,''),handler:m[1].match(/onclick="([^"]*)"/)?.[1]})))}
 async function click(label){const b=buttons().find(x=>x.text===label);assert(b,'missing button: '+label+' from '+buttons().map(x=>x.text));assert(!/\bdisabled\b/.test(b.attrs),'disabled: '+label);assert(b.handler,'no handler');return run(b.handler)}
 async function adminClick(label,index){const b=buttons().filter(x=>x.text===label)[index];assert(b,'missing '+label+' at '+index);return run(b.handler)}
 return {node,read,poll,run,eval:code=>vm.runInContext(code,context),visibility(hidden){context.document.hidden=hidden;listeners.visibilitychange()},click,adminClick,buttons,prompts,storage,setOffline(v){disconnected=v},async join(name,code){node('name').value=name;node('code').value=code;node('joinform').onsubmit({preventDefault(){}});await idle();return read()},async recover(code,key){node('recovercode').value=code;node('recoverkey').value=key;node('recoverform').onsubmit({preventDefault(){}});await idle();return read()}};
}
let script;
function sharedViewer(tableScript){
 const nodes=new Map();let offline=false,requests=0;
 function node(id){if(!nodes.has(id))nodes.set(id,{id,innerHTML:'',textContent:'',className:'',classList:{add(){},remove(){}}});return nodes.get(id)}
 const context={document:{getElementById:node,hidden:false,addEventListener(){}},AbortController,setTimeout,clearTimeout,setInterval:()=>0,
  fetch:(url,opts)=>{requests++;assert.equal(url,'/table/state');assert.equal(opts.credentials,'omit');assert(!opts.method);return offline?Promise.reject(Error('disconnected')):fetch(base+url,opts)},console};
 vm.createContext(context);vm.runInContext(tableScript,context);
 const idle=()=>eventually(()=>!vm.runInContext('busy',context));
 async function poll(){await idle();await vm.runInContext('poll()',context);await idle();return JSON.parse(vm.runInContext('JSON.stringify(snapshot)',context))}
 return {node,poll,setOffline(v){offline=v},count:()=>requests};
}
(async()=>{
 try{
  await eventually(async()=>{try{const r=await fetch(base+'/');if(!r.ok)return false;const html=await r.text();script=html.split('<script>')[1].split('</script>')[0];return true}catch{return false}});
  for(const fx of ['/fx/table.js','/fx/phone.js']){const r=await fetch(base+fx);assert.equal(r.status,200);assert(r.headers.get('content-type').startsWith('text/javascript'));new vm.Script(await r.text())}
  const tableHtml=await (await fetch(base+'/table')).text();assert(tableHtml.includes('Shared table · read-only'));
  const tableScript=tableHtml.split('<script>')[1].split('</script>')[0];const viewer=sharedViewer(tableScript);
  assert.equal((await viewer.poll()).players.length,0);assert.equal(viewer.node('turn-title').textContent,'Ready to deal');
  const clients=[];let code='';
  for(let i=0;i<6;i++){const c=client();await c.poll();const snap=await c.join('P'+i,code);assert.equal(snap.me,i);code=snap.code;clients.push(c)}
  const all=async()=>{await Promise.all(clients.map(c=>c.poll()))};
  const host=()=>clients.find(c=>c.read()?.host);
  const byName=name=>clients.find(c=>{const s=c.read();return s?.me!==null&&s.players[s.me].name===name});
  const actor=()=>{const s=host().read();return byName(s.players[s.turn].name)};
  await all();assert.equal(host().read().players.length,6);
  const publicLobby=await viewer.poll();assert.equal(publicLobby.players.length,6);
  const privateToken=clients[1].storage.get('trainPokerToken');
  const publicWithToken=await (await fetch(base+'/table/state?token='+encodeURIComponent(privateToken))).json();
  assert(!JSON.stringify(publicWithToken).includes(privateToken));assert(!('legal' in publicWithToken));
  const denied=await fetch(base+'/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'start',revision:publicLobby.revision})});assert.equal(denied.status,400);
  assert.equal(host().read().phase,'lobby');
  const inviteClient=client(new Map(),'?code='+code.toLowerCase());await inviteClient.poll();assert.equal(inviteClient.node('code').value,code);assert.equal(inviteClient.node('recovercode').value,code);
  // Local screens (menu) never touch the shared game.
  const pref=clients[2],revView=host().read().revision;assert(pref.node('game').classList.contains('rest'));await pref.run("$('menubtn').onclick()");
  assert(pref.node('game').classList.contains('menu'));assert(clients[3].node('game').classList.contains('rest'));await all();assert.equal(host().read().revision,revView);await pref.run("$('menubtn').onclick()");
  // A seated player can fetch the join QR without shared mode when the address is shareable; strangers cannot.
  assert.equal((await fetch(base+'/invite')).status,403);assert.equal((await fetch(base+'/invite?token='+'0'.repeat(32))).status,403);{ const r=await fetch(base+'/invite?token='+privateToken); // Only the app knows the phone's hotspot address.
    if(external){const text=await r.text();assert.equal(r.status,200,text);assert.match(JSON.parse(text).joinUrl,/^http:\/\/(?!127)\d+\.\d+\.\d+\.\d+:8765\/\?code=/);assert(!text.includes(privateToken))}
    else assert.equal(r.status,400); }

  // Configure using the actual form fields, not direct API.
  let h=host();h.node('mode').value='casual';h.node('starting').value='2000';h.node('smallblind').value='10';h.node('bigblind').value='20';h.node('increase').value='0';h.node('timer').value='0';h.node('rebuy').checked=true;h.node('latejoin').checked=true;
  h.node('settingsform').onsubmit({preventDefault(){}});await all();assert.equal(h.read().settings.mode,'casual');
  h.prompts.push('2750','Physical chip count correction');await h.adminClick('Adjust chips',1);await all();
  assert.equal(h.read().players[2].stack,2750);assert(h.read().pending>0);assert(h.buttons().find(b=>b.text==='Start game').attrs.includes('disabled'));
  for(const c of clients){await all();if(!c.read().players[c.read().me].ack)await c.click('Acknowledge updated balances')}
  await all();assert.equal(h.read().pending,0);assert(h.node('adjustments').innerHTML.includes('Physical chip count correction'));
  await h.click('Start game');await all();let a=actor();assert.equal(a.read().legal.minRaise,21);
  let shared=await viewer.poll();assert.equal(shared.turn,h.read().turn);assert.equal(shared.pot,h.read().pot);assert(shared.players.every(p=>!p.shownCards.length));
  assert.equal(viewer.node('turn-title').textContent,shared.players[shared.turn].name+"'s turn");
  assert.equal((viewer.node('board').innerHTML.match(/Undealt card/g)||[]).length,5);

  // Explicit turn labels on all six clients, and private cards covered in BOTH locations.
  for(const c of clients){
    const snap=c.read(),who=snap.players[snap.turn].name;
    assert(c.node('turntitle').textContent.includes(snap.turn===snap.me?'YOUR TURN':who));
    assert.equal((c.node('privatecards').innerHTML.match(/card back/g)||[]).length,2);
    assert((c.node('top').innerHTML+c.node('bottom').innerHTML).includes('turntag'));
  }
  // Shared mode can be switched safely during a hand and cannot be enabled by a non-host.
  const originalTurn=h.read().turn,originalPot=h.read().pot;
  await clients.find(c=>c!==h).run("send('display',{enabled:true})");await all();assert(!h.read().settings.sharedTable);
  await h.run("$('displaytoggle').onclick()");await all();assert.equal(h.read().turn,originalTurn);assert.equal(h.read().pot,originalPot);
  for(const c of clients){assert(c.read().settings.sharedTable);assert.equal(c.node('top').innerHTML,'');assert.equal(c.node('bottom').innerHTML,'');assert.equal(c.node('board').innerHTML,'');assert(c.node('privatecards').innerHTML.includes('card back'))}
  assert((await viewer.poll()).sharedTable);
  await a.run("$('peekbutton').onpointerdown({button:0,pointerType:'touch',preventDefault(){}})");assert(!a.node('privatecards').innerHTML.includes('card back'));
  await a.run("$('peekbutton').onpointercancel()");assert(a.node('privatecards').innerHTML.includes('card back'));
  await a.run("$('peekbutton').onkeydown({key:' ',preventDefault(){}})");assert(!a.node('privatecards').innerHTML.includes('card back'));
  await a.run("$('peekbutton').onkeyup({key:' ',preventDefault(){}})");assert(a.node('privatecards').innerHTML.includes('card back'));
  // V7: a player may opt in to seeing the table on their phone (off by default, stored per phone only).
  assert.equal(a.node('tabletoggle').textContent,'Show the table on my phone: off');
  await a.run("$('tabletoggle').onclick()");assert(a.node('top').innerHTML.includes('seat'));assert.equal(a.node('tabletoggle').textContent,'Show the table on my phone: on');
  assert.equal(a.storage.get('trainPokerShowTable'),'1');assert(a.read().settings.sharedTable);assert.equal(clients.find(c=>c!==a).node('top').innerHTML,'');
  await a.run("$('tabletoggle').onclick()");assert.equal(a.node('top').innerHTML,'');
  { const t=actor(),l=t.read().legal,focus=t.node('game').classList;assert(focus.contains('myturn'));assert(t.node('actionpanel').innerHTML.includes(l.due?l.due+' to call.':'Nothing to call.'));
    if(l.raiseAllowed&&l.maxRaise>=l.fullMin)assert(t.node('actionpanel').innerHTML.includes(' '+l.minRaise+' or more.')); }
  // V7.1: play screen during the hand, Menu escape hatch, two-tap Fold beside the cards.
  for(const c of clients)assert(c.node('game').classList.contains('focus'));
  await a.run("$('menubtn').onclick()");assert(!a.node('game').classList.contains('focus'));assert.equal(a.node('menubtn').textContent,'Back to game');
  await a.run("$('menubtn').onclick()");assert(a.node('game').classList.contains('focus'));
  { const t=actor(),o=clients.find(c=>c!==t),rev=h.read().revision;assert(!t.node('foldnear').disabled);assert(o.node('foldnear').disabled);
    await t.run("$('foldnear').onclick()");assert.equal(t.node('foldnear').textContent,'Tap again to fold');await all();assert.equal(h.read().revision,rev);await t.run('disarmFold()');assert.equal(t.node('foldnear').textContent,'Fold'); }
  await a.run("beginPeek()");a.visibility(true);assert(a.node('privatecards').innerHTML.includes('card back'));a.visibility(false);await all();
  await h.run("$('displaytoggle').onclick()");await all();assert(!a.read().settings.sharedTable);assert(a.node('top').innerHTML.includes('seat'));
  // Raise opens a sheet with its own number pad: bounds, typing, and nothing sent until confirmed.
  await a.run("$('raisebtn').onclick()");assert(!a.node('raisesheet').classList.contains('hide'));assert.equal(+a.node('raiseAmount').value,a.read().legal.minRaise);
  await a.run("typeRaise('5');typeRaise('0')");assert.equal(a.node('raiseAmount').value,'50');assert.equal(a.node('raisego').textContent,'Raise to 50');
  await a.run("typeRaise('del')");assert.equal(a.node('raiseAmount').value,'5');assert(a.node('raisego').disabled);
  await a.run('setRaise(99999999)');assert(a.node('raisego').textContent.startsWith('Go all in'));assert.equal(+a.node('raiseAmount').value,a.read().legal.maxRaise);
  await a.run('setRaise(-99)');assert.equal(+a.node('raiseAmount').value,a.read().legal.minRaise);
  const revisionBefore=h.read().revision;a.node('raiseAmount').value='2.5';await a.run('submitRaise()');await all();assert.equal(h.read().revision,revisionBefore);
  // Chips stacked by hand and typed amounts share one meaning.
  { const l=a.read().legal,plan=n=>a.run('globalThis.__p=JSON.stringify(planThrow('+n+'))').then(()=>a.eval('__p')).then(JSON.parse),bet=a.read().players[a.read().me].bet;
    assert.equal((await plan(l.due)).kind,'call');assert((await plan(l.due-1)).error.includes('more to call'));assert.deepEqual((await plan(l.minRaise-bet)).extra,{amount:l.minRaise});assert.equal((await plan(l.maxRaise-bet)).kind,'allin');assert(clients.find(c=>c!==a).eval('planThrow(20)').error.startsWith('Wait for ')); }
  const visibleBefore=a.read().players[a.read().me].cards.slice(),stackBefore=a.read().players[a.read().me].stack;
  await a.run('toggleCards()');assert(!a.node('privatecards').innerHTML.includes('card back'));assert.equal(a.node('cardtoggle').textContent,'Hide cards');
  // A reveal is strictly local, doesn't change revision and survives a poll.
  const rev=a.read().revision;await all();assert.equal(a.read().revision,rev);assert.equal(a.read().players[a.read().me].stack,stackBefore);
  assert.equal(a.node('cardtoggle').textContent,'Hide cards');
  for(const c of clients.filter(c=>c!==a)){assert.equal((c.node('privatecards').innerHTML.match(/card back/g)||[]).length,2);assert.deepEqual(c.read().players[a.read().me].cards,['XX','XX'])}
  a.visibility(true);assert.equal(a.node('cardtoggle').textContent,'Show cards');assert.equal((a.node('privatecards').innerHTML.match(/card back/g)||[]).length,2);
  a.visibility(false);await all();
  await a.run("toggleCards()");assert.deepEqual(a.read().players[a.read().me].cards,visibleBefore);await a.run("toggleCards()");
  // New accepted actions are announced with actor and amount, and polling does not replay.
  const who=a.read().players[a.read().me].name;
  await a.click('Raise');a.node('raiseAmount').value='21';await a.run("$('raisego').onclick()");assert(a.node('raisesheet').classList.contains('hide'));await all();assert.equal(actor().read().legal.minRaise,22);
  for(const c of clients){assert(c.node('eventline').innerHTML.includes(who+' raised to 21'));assert.equal(c.read().actionEvents.at(-1).action,'Raise to 21')}
  shared=await viewer.poll();assert(viewer.node('event').innerHTML.includes(who+' raised to 21'));assert.equal(shared.pot,h.read().pot);
  viewer.setOffline(true);await viewer.poll();assert.equal(viewer.node('connection').textContent,'Reconnecting…');assert.equal(viewer.node('turn-title').textContent,'Connection lost · awaiting live state');
  const eventId=h.read().actionEvents.at(-1).id,shown=h.node('eventline').innerHTML;await all();assert.equal(h.read().actionEvents.at(-1).id,eventId);assert.equal(h.node('eventline').innerHTML,shown);

  // A deliberate disconnection does not send moves, then reconnection works.
  a=actor();const spectator=clients.find(c=>c!==a&&c!==h);spectator.setOffline(true);await spectator.poll();const previousEvent=h.read().actionEvents.at(-1).id;
  await a.click('Call '+a.read().legal.due);await all();assert(h.read().actionEvents.at(-1).id>previousEvent);
  spectator.setOffline(false);await spectator.poll();assert.equal(spectator.read().actionEvents.at(-1).id,h.read().actionEvents.at(-1).id);assert(!spectator.node('eventline').innerHTML.includes('event-in'));
  a=actor();a.setOffline(true);await a.poll();assert.equal(a.node('connection').textContent,'Reconnecting…');await a.run("send('call')");a.setOffline(false);await all();assert.equal(a.node('connection').textContent,'LAN connected');
  await h.click('Request reset (unanimous)');await all();assert(h.read().resetVote);let non=clients.find(c=>!c.read().host);await non.click('Keep playing');await all();assert.equal(h.read().resetVote,null);
  let moves=0;while(h.read().phase!=='done'){a=actor();let label=a.buttons().find(b=>b.text==='Check'||b.text.startsWith('Call ')).text;await a.click(label);await all();assert(++moves<100)}
  viewer.setOffline(false);shared=await viewer.poll();assert.equal(shared.phase,'done');assert.equal(shared.board.length,5);assert(viewer.node('turn-title').textContent.startsWith('Winner'));assert(!viewer.node('event').innerHTML.includes('new-action'));
  assert.equal(shared.players.length,6);assert(shared.players.some(p=>p.shownCards.length===2));assert.equal(h.read().players.reduce((v,p)=>v+p.stack,0),12750);assert(h.node('turntitle').textContent.startsWith('Winner'));assert(h.node('eventline').innerHTML.includes('Last:'));assert(h.read().actionEvents.length>0);
  // V7.1: the hand is over, so every phone leaves the play screen; the next dealer is told to deal.
  { const nd=h.read().nextDealer,dealerName=h.read().players[nd].name;assert(Number.isInteger(nd));
    for(const c of clients){const html=c.node('actionpanel').innerHTML;assert(c.node('game').classList.contains('rest'));assert.equal(c.read().nextDealer,nd);
      if(c.read().me===nd){assert(html.includes("You're the dealer"));assert(c.buttons().some(b=>b.text==='Deal the cards'));assert(c.read().canDeal)}
      else if(c.read().host)assert(html.includes(dealerName+' deals next'));
      else{assert(html.includes('Waiting for '+dealerName+' to deal.'));assert(!c.read().canDeal)}} }
  // Voluntary leave / saved return, including real UI state and localStorage.
  await clients[5].click('Sit out next hand');await all();assert(clients[5].read().players[clients[5].read().me].sitting);await clients[5].click('Return to table');await all();assert(!clients[5].read().players[clients[5].read().me].sitting);
  let c=clients[2],p=c.read().players[c.read().me],balance=p.stack;await c.click('Leave table');await all();assert.equal(c.read().me,null);assert.equal(h.read().departed[0].stack,balance);
  await c.join('P2',code);await all();assert.equal(c.read().players[c.read().me].stack,balance);
  // Kick / block same nonce / allow return.
  let target=clients[3],idx=target.read().me;await h.adminClick('Kick',idx-1);await all();assert.equal(target.read().me,null);
  await target.join('P3',code);assert.equal(target.read().me,null);
  await h.click('Allow return');await all();await target.join('P3',code);await all();assert.notEqual(target.read().me,null);
  // Kick, add a late entrant after hand (mode allowed), and return after vacancy.
  idx=target.read().me;await h.adminClick('Kick',idx-1);await all();let extra=client();await extra.poll();let j=await extra.join('New player',code);assert.notEqual(j.me,null);assert.equal(j.players[j.me].stack,2000);await extra.poll();await extra.click('Leave table');await all();
  await h.click('Allow return');await all();await target.join('P3',code);await all();
  // Rebuy only when zero; manual zero adjustment requires ack.
  idx=clients[4].read().me;h.prompts.push('0','Reconcile stack before rebuy');await h.run('adjustStack('+idx+')');await all();assert.equal(clients[4].read().players[idx].stack,0);await clients[4].click('Rebuy 2000 chips');await all();assert.equal(clients[4].read().players[clients[4].read().me].stack,2000);
  for(const c of clients){await all();if(!c.read().players[c.read().me].ack)await c.click('Acknowledge updated balances')}
  await all();assert.equal(h.read().pending,0);
  // Restore from same browser token (simulated browser refresh).
  let reload=client(clients[5].storage);await reload.poll();assert.equal(reload.read().players[reload.read().me].name,'P5');let key=reload.read().recovery;let recovered=client();await recovered.poll();let rr=await recovered.recover(code,key);assert.equal(rr.players[rr.me].name,'P5');clients[5]=recovered;
  let t=clients[1].read().me;await h.adminClick('Make host',t-1);await all();assert(!h.read().host);h=host();assert.equal(h.read().players[h.read().me].name,'P1');
  await h.click('Reset session');await all();assert.equal(h.read().session,2);assert.equal(h.read().phase,'lobby');assert.equal(h.read().actionEvents.length,0);shared=await viewer.poll();assert.equal(shared.phase,'lobby');assert.equal(shared.board.length,0);assert(shared.players.every(p=>p.shownCards.length===0));assert(h.node('previous').innerHTML.includes('Physical chip count correction'));
  h.node('mode').value='standard';h.node('settingsform').onsubmit({preventDefault(){}});await all();assert.equal(h.read().settings.mode,'standard');await h.click('Start game');await all();assert.equal(actor().read().legal.minRaise,40);for(const c of clients){assert.equal(c.node('cardtoggle').textContent,'Show cards')}await actor().click('Raise');await actor().run("$('raiseall').onclick();$('raisego').onclick()");await all();assert(h.read().actionEvents.at(-1).allIn);assert(h.node('allinflash').innerHTML.includes('ALL IN'));{const f=actor();await f.click('Fold');await f.click('Tap again to fold')}await all();
  await h.click('Request reset (unanimous)');await all();for(const c of clients){if(c===h)continue;await c.click('Approve reset');await all()}
  assert.equal(h.read().phase,'lobby');assert.equal(h.read().session,3);assert(h.read().players.every(p=>p.stack===2000));
  // A tap made on a slightly old screen goes through when nothing about the decision changed, and stops when it did.
  const elsewhere=(c,kind)=>fetch(base+'/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:c.storage.get('trainPokerToken'),kind,revision:revNow})}).then(r=>r.json()).then(r=>{assert(!r.error,r.error);revNow=r.revision});
  let revNow=h.read().revision;await elsewhere(clients[3],'sit');await elsewhere(clients[3],'sit');assert(h.read().revision<revNow);
  await h.click('Start game');assert.equal(h.read().phase,'preflop');await all();
  { const t=actor(),was=t.read();revNow=was.revision;await elsewhere(t,'fold');await t.click('Call '+was.legal.due);await all();
    assert.equal(t.read().actionEvents.at(-1).action,'Fold');assert(t.node('error').textContent.startsWith('The table just changed')); }
  // Leave no hand open: the emulator test restarts the host after this and compares chips.
  for(let i=0;i<6&&h.read().phase!=='done';i++){await actor().click('Fold');await actor()?.click('Tap again to fold');await all()}
  assert.equal(h.read().phase,'done');
  console.log('PASS browser-script end-to-end: six clients, configuration, chips and confirmations, both raises, offline/reconnect, reset votes, full hand, leave/return, kick/restore, late join, rebuy, refresh, host transfer, previous ledger, resets, turn labels, action announcements, privacy toggle and auto-cover, winner announcement, seven-device shared display, menu screen, raise number pad, seated-only invites, public-only snapshot, read-only permission and reconnect, host-enforced shared display, QR prefill, hold-to-peek cancellation, raise bounds and all-in splash, FX scripts served, opt-in table on phone, call/raise guidance, play screen and menu, fold beside the cards, next-dealer prompt, safe retry of a stale tap.');
 }catch(e){console.error(e);process.exitCode=1}
 finally{server.kill();fs.rmSync(dir,{recursive:true,force:true})}
})();
