"""Automated regression tests. Run: python test_train_poker.py
All integration tests use an isolated temporary directory and a local port.
"""
import collections, concurrent.futures, copy, json, pathlib, random, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error
import train_poker as game

def make_table(n=6,mode='standard',latejoin=False):
    game.SEEN.clear();t=game.Table()
    keys=[t.join('Player '+str(i),t.code,format(i+1,'032x')) for i in range(n)]
    t.configure(keys[0],dict(t.settings,mode=mode,latejoin=latejoin))
    for k in keys:game.SEEN[k]=time.time()
    return t,keys

def done(t):
    while t.phase!='done':
        t.act(t.turn,'call')

class Engine(unittest.TestCase):
    def test_rank_categories(self):
        examples=[(['As','Ks','Qs','Js','Ts'],8),(['As','Ah','Ad','Ac','Ts'],7),(['As','Ah','Ad','Tc','Ts'],6),(['As','Js','8s','5s','2s'],5),(['As','2s','3d','4s','5h'],4),(['As','Ah','Ad','Tc','9s'],3),(['As','Ah','Td','Tc','9s'],2),(['As','Ah','Qd','Tc','9s'],1),(['As','Kh','Qd','Tc','9s'],0)]
        for cards,rank in examples:self.assertEqual(game.rank5(cards)[0],rank)

    def test_standard_casual_raises(self):
        for mode in ('standard','casual'):
            t,keys=make_table(4,mode);t.start(keys[0]);i=t.turn
            self.assertEqual(t.snapshot(keys[i])['legal']['minRaise'],40 if mode=='standard' else 21)
            if mode=='standard':
                with self.assertRaises(ValueError):t.act(i,'raise',21)
                t.act(i,'raise',60);self.assertEqual(t.snapshot(keys[t.turn])['legal']['minRaise'],100)
            else:
                t.act(i,'raise',21)
                for _ in range(3):t.act(t.turn,'raise',t.current+1)
                self.assertEqual(t.turn,i);self.assertTrue(t.snapshot(keys[i])['legal']['raiseAllowed'])
                while t.phase=='preflop': t.act(t.turn,'call')
                self.assertEqual(t.snapshot(keys[t.turn])['legal']['minRaise'],1)
            with self.assertRaises(ValueError):t.configure(keys[0],dict(t.settings,mode='casual' if mode=='standard' else 'standard'))

    def test_randomized_conservation(self):
        rng=random.Random(41)
        for trial in range(1500):
            t,keys=make_table(rng.randint(2,6),'casual' if trial%2 else 'standard')
            for p in t.players:p['stack']=rng.randint(1,600)
            total=sum(p['stack'] for p in t.players);t.start(keys[0]);actions=0
            while t.phase!='done':
                i=t.turn;l=t.snapshot(keys[i])['legal'];choices=['call','fold']
                if l['raiseAllowed']:choices+=['raise','allin']
                elif l['allin']:choices+=['allin']
                k=rng.choice(choices);t.act(i,k,l['minRaise'] if k=='raise' else 0)
                actions+=1;self.assertLess(actions,2000)
            self.assertEqual(sum(p['stack'] for p in t.players),total)
            self.assertTrue(all(p['stack']>=0 for p in t.players))

    def test_side_pots_and_tie(self):
        t,keys=make_table(3)
        # A wins main pot, B wins side pot, C gets uncalled portion returned.
        t.board=['2s','3h','4d','8c','9s'];t.dealer=0
        for p,cards,amount in zip(t.players,[['As','5c'],['Kh','Kd'],['Qh','Qd']],[50,100,150]):p.update(cards=cards,total=amount,stack=0,folded=False)
        t.settle([0,1,2])
        self.assertEqual([p['stack'] for p in t.players],[150,100,50])
        self.assertEqual(sum(x['amount'] for x in t.result),300)
        t,keys=make_table(3);t.board=['As','Ks','Qs','Js','Ts'];t.dealer=0
        for p,cards,amount,folded in zip(t.players,[['2c','3c'],['4c','5c'],['6c','7c']],[5,5,5],[False,False,True]):p.update(cards=cards,total=amount,stack=0,folded=folded)
        t.settle([0,1]);self.assertEqual([p['stack'] for p in t.players],[7,8,0])

    def test_reset_archive_vote(self):
        t,k=make_table(3,'casual');t.start(k[0]);initial=t.dirty
        with self.assertRaises(ValueError):t.request_reset(k[1])
        t.request_reset(k[0]);self.assertIsNotNone(t.reset_vote)
        t.vote_reset(k[1],False);self.assertIsNone(t.reset_vote)
        t.request_reset(k[0]);t.vote_reset(k[1],True);self.assertNotEqual(t.phase,'lobby')
        t.vote_reset(k[2],True)
        self.assertEqual(t.phase,'lobby');self.assertEqual(t.session,2)
        self.assertEqual(len(t.previous),1);self.assertEqual(t.previous[0]['mode'],'casual')
        self.assertEqual(sum(x['stack'] for x in t.previous[0]['players']),6000)
        self.assertGreater(t.dirty,initial);self.assertEqual([x['token'] for x in t.players],k)
        self.assertEqual(t.settings['mode'],'casual')
        self.assertTrue(all(x['stack']==2000 and not x['cards'] for x in t.players))

    def test_leave_kick_return(self):
        t,k=make_table(4,'casual',True);t.start(k[0]);done(t)
        q=t.players[t.idx(k[1])];before=q['stack'];t.leave(k[1])
        self.assertEqual(t.departed[-1]['stack'],before)
        self.assertEqual(t.join('Player 1',t.code,format(2,'032x')),k[1]);self.assertEqual(t.players[t.idx(k[1])]['stack'],before)
        with self.assertRaises(ValueError):t.remove(k[2],t.idx(k[1]))
        t.remove(k[0],t.idx(k[1]))
        with self.assertRaises(ValueError):t.join('Player 1',t.code,format(2,'032x'))
        t.unkick(k[0],0);self.assertEqual(t.join('Player 1',t.code,format(2,'032x')),k[1])
        t.start(k[0]);i=t.turn;who=t.players[i]['token']
        with self.assertRaises(ValueError):t.remove(k[0],i)
        t.leave(who);self.assertTrue(t.players[t.idx(who)]['folded'])
        done(t);self.assertTrue(any(x['token']==who for x in t.departed))
        self.assertEqual(sum(p['stack'] for p in t.players+t.departed),8000)

    def test_leave_allin_keeps_claim(self):
        t,k=make_table(3,'casual');t.start(k[0]);i=t.turn;who=t.players[i]['token'];t.act(i,'allin')
        t.leave(who);self.assertFalse(t.players[t.idx(who)]['folded'])
        done(t);self.assertTrue(any(p['token']==who for p in t.departed))
        self.assertEqual(sum(p['stack'] for p in t.players+t.departed),6000)

    def test_adjust_review_and_audit(self):
        t,k=make_table(3)
        with self.assertRaises(ValueError):t.adjust_stack(k[1],2,400,'Not admin')
        t.adjust_stack(k[0],2,3500,'Chip count correction')
        self.assertEqual(t.players[2]['bought'],2000);self.assertEqual(t.players[2]['admin_delta'],1500)
        self.assertEqual(t.score_row(t.players[2])['net'],0)
        with self.assertRaises(ValueError):t.start(k[0])
        t.ack_balance(k[1]);t.ack_balance(k[2]);t.start(k[0])
        with self.assertRaises(ValueError):t.adjust_stack(k[0],2,400,'During hand')
        done(t);self.assertEqual(sum(x['stack'] for x in t.players),7500)
        self.assertEqual(sum(t.score_row(x)['net'] for x in t.players),0)
        t.request_reset(k[0]);self.assertEqual(t.previous[-1]['adjustments'][0]['after'],3500)
        self.assertEqual(t.balance_epoch,0)

    def test_away_and_timeout(self):
        t,k=make_table(6);t.start(k[0]);i=t.turn;now=time.time();t.turn_since=now-65
        for j,x in enumerate(k):game.SEEN[x]=now-65 if j==i else now
        t.tick(now);self.assertNotEqual(t.turn,i)
        s,ks=make_table(4);s.start(ks[0]);now=time.time();i=s.turn
        for j,x in enumerate(ks):game.SEEN[x]=now-100 if j!=i else now
        s.tick(now);self.assertTrue(s.paused_at)
        with self.assertRaises(ValueError):s.act(i,'fold')
        s.tick(now+181);self.assertTrue(s.voided);self.assertEqual(sum(p['stack'] for p in s.players),8000)

    def test_shared_table_public_projection(self):
        t,k=make_table(6);t.start(k[0])
        seen=game.SEEN.copy();raw=t.table_snapshot()
        self.assertEqual(game.SEEN,seen)
        self.assertEqual(raw['revision'],t.dirty)
        self.assertEqual(len(raw['players']),6)
        self.assertEqual(sum(p['blind']=='SB' for p in raw['players']),1)
        self.assertEqual(sum(p['blind']=='BB' for p in raw['players']),1)
        self.assertTrue(all(p['shownCards']==[] for p in raw['players']))
        encoded=json.dumps(raw)
        for key in k:self.assertNotIn(key,encoded)
        for player in t.players:
            self.assertNotIn(player['recovery'],encoded)
            self.assertNotIn(player['nonce'],encoded)
        self.assertNotIn('legal',raw)
        self.assertNotIn('code',raw)
        self.assertNotIn('deck',raw)
        self.assertNotIn('history',raw)
        i=t.turn;t.act(i,'raise',40);raw=t.table_snapshot()
        self.assertEqual(raw['actionEvents'][-1]['action'],'Raise to 40')
        self.assertEqual(raw['players'][i]['bet'],40)
        while t.phase=='preflop':t.act(t.turn,'call')
        self.assertEqual(len(t.table_snapshot()['board']),3)
        while t.phase=='flop':t.act(t.turn,'call')
        self.assertEqual(len(t.table_snapshot()['board']),4)
        while t.phase=='turn':t.act(t.turn,'call')
        self.assertEqual(len(t.table_snapshot()['board']),5)
        done(t);raw=t.table_snapshot()
        self.assertEqual(raw['phase'],'done')
        self.assertTrue(all(p['shownCards'] for p in raw['players']))
        self.assertEqual(raw['result'],[{f:r[f] for f in ('name','amount','refund','hand')} for r in t.result])
        t.start(k[0]);self.assertTrue(all(p['shownCards']==[] for p in t.table_snapshot()['players']))
        while t.phase!='done':t.act(t.turn,'fold')
        self.assertTrue(all(p['shownCards']==[] for p in t.table_snapshot()['players']))
        t.reset(k[0]);self.assertEqual(t.table_snapshot()['board'],[]);self.assertEqual(t.table_snapshot()['actionEvents'],[])

    def test_v6_shared_display_host_only_no_game_effect(self):
        t,k=make_table(4)
        with self.assertRaises(ValueError):t.set_display(k[1],True)
        with self.assertRaises(ValueError):t.set_display(k[0],1)
        t.set_display(k[0],True)
        self.assertTrue(t.table_snapshot()['sharedTable'])
        t.configure(k[0],dict(t.settings,mode='casual'))
        self.assertTrue(t.settings['sharedTable'])
        t.start(k[0])
        before=(copy.deepcopy(t.players),list(t.deck),list(t.board),t.turn,t.current,t.deadline,t.handnum)
        t.set_display(k[0],False)
        self.assertEqual(before,(t.players,t.deck,t.board,t.turn,t.current,t.deadline,t.handnum))
        self.assertFalse(t.table_snapshot()['sharedTable'])
        t.set_display(k[0],True)
        done(t);t.reset(k[0])
        self.assertTrue(t.settings['sharedTable'])
    def test_v6_allin_events(self):
        t,k=make_table(3);t.start(k[0]);i=t.turn
        t.act(i,'allin')
        event=t.table_snapshot()['actionEvents'][-1]
        self.assertTrue(event['allIn']);self.assertGreater(event['paid'],0)
        next_actor=t.turn;t.act(next_actor,'call')
        event=t.table_snapshot()['actionEvents'][-1]
        self.assertTrue(event['allIn']);self.assertEqual(event['action'],'All in')
        self.assertTrue(all(not p['shownCards'] for p in t.table_snapshot()['players']))
        t.act(t.turn,'call')
        self.assertEqual(t.phase,'done');self.assertEqual(sum(p['stack'] for p in t.players),6000)

    def test_host_seat_reorder_between_hands(self):
        t,k=make_table(4);names=[p['name'] for p in t.players]
        with self.assertRaises(ValueError):t.reorder(k[1],[1,0,2,3])
        for bad in ([0,1,2],[0,0,1,2],[0,1,2,'3'],'0123',[0,1,2,True]):
            with self.assertRaises(ValueError):t.reorder(k[0],bad)
        t.reorder(k[0],[2,0,3,1]);self.assertEqual([p['name'] for p in t.players],[names[2],names[0],names[3],names[1]])
        t.start(k[0])
        with self.assertRaises(ValueError):t.reorder(k[0],[1,0,2,3])
        dealer=t.players[t.dealer]['token'];done(t);total=sum(p['stack'] for p in t.players)
        t.reorder(k[0],[3,2,1,0]);self.assertEqual(t.players[t.dealer]['token'],dealer)
        self.assertEqual(sum(p['stack'] for p in t.players),total)
        moved=t.dealer;t.start(k[0]);self.assertEqual(t.dealer,(moved+1)%4)

    def test_next_dealer_may_deal(self):
        t,k=make_table(4);snap=t.snapshot(k[1])
        self.assertIsNone(snap['nextDealer']);self.assertTrue(t.snapshot(k[0])['canDeal']);self.assertFalse(snap['canDeal'])
        with self.assertRaises(ValueError):t.prepare_start(k[1])  # the first dealer is drawn; only the host deals
        t.prepare_start(k[0]);self.assertIsNone(t.snapshot(k[0])['nextDealer'])
        for hand in range(6):
            done(t);nxt=(t.dealer+1)%4;tok=t.players[nxt]['token']
            self.assertEqual(t.upcoming_dealer(),nxt)
            for key in k:
                s=t.snapshot(key);self.assertEqual(s['nextDealer'],nxt);self.assertEqual(s['canDeal'],key in (tok,k[0]))
            other=next(x for x in k if x not in (tok,k[0]))
            with self.assertRaises(ValueError):t.prepare_start(other)
            total=sum(p['stack'] for p in t.players)
            t.prepare_start(tok if hand%2==0 else k[0]);self.assertEqual(t.dealer,nxt)
            self.assertEqual(sum(p['stack']+p['bet'] for p in t.players),total)
            with self.assertRaises(ValueError):t.start(tok)

    def test_public_action_events(self):
        t,k=make_table(4,'casual');t.start(k[0]);i=t.turn
        before=t.event_seq
        with self.assertRaises(ValueError):t.act(i,'raise',t.current)
        self.assertEqual(t.event_seq,before)
        t.act(i,'raise',t.current+1)
        first=t.action_events[-1]
        self.assertEqual(first['id'],before+1)
        self.assertEqual(first['name'],t.players[i]['name'])
        self.assertEqual(first['action'],'Raise to 21')
        self.assertEqual(set(first),{'id','hand','session','street','name','action','paid','allIn'})
        self.assertEqual(first['street'],'preflop')
        for key in k:self.assertEqual(t.snapshot(key)['actionEvents'],t.action_events)
        self.assertEqual(t.snapshot('')['actionEvents'],[])
        while t.phase=='preflop':t.act(t.turn,'call')
        self.assertTrue(t.action_events[-1]['action'].startswith(('Call','Check')))
        self.assertEqual(t.action_events[-1]['hand'],1)
        done(t);ids=[x['id'] for x in t.action_events]
        self.assertEqual(ids,sorted(set(ids)));self.assertLessEqual(len(ids),12)
        end=t.event_seq;t.reset(k[0]);self.assertEqual(t.action_events,[]);self.assertEqual(t.event_seq,end)
        t.start(k[0]);t.act(t.turn,'fold');self.assertEqual(t.action_events[-1]['id'],end+1)

    def test_optional_turn_timer(self):
        for limit in (0,30,60,120):
            t,k=make_table(4)
            t.configure(k[0],dict(t.settings,timer=limit))
            t.start(k[0]);i=t.turn;now=t.turn_since
            if not limit:
                for token in k:game.SEEN[token]=now+125
                t.tick(now+125);self.assertEqual(t.turn,i)
            else:
                self.assertAlmostEqual(t.deadline-now,limit,places=3)
                for token in k:game.SEEN[token]=now+limit
                t.tick(now+limit-.1);self.assertEqual(t.turn,i)
                t.tick(now+limit);self.assertTrue(t.players[i]['folded'])
                self.assertNotEqual(t.turn,i)
                while t.phase=='preflop':t.act(t.turn,'call')
                j=t.turn;deadline=t.deadline
                for token in k:game.SEEN[token]=deadline
                t.tick(deadline)
                self.assertFalse(t.players[j]['folded'])
                self.assertNotEqual(t.turn,j)

    def test_host_handoff_and_latejoin(self):
        t,k=make_table(3,latejoin=True);t.leave(k[0]);self.assertEqual(t.host,k[1])
        t.start(k[1]);done(t);new=t.join('New',t.code)
        self.assertEqual(t.players[t.idx(new)]['stack'],2000);self.assertTrue(t.players[t.idx(new)]['missed'])
        t,k=make_table(3);t.start(k[0]);done(t)
        with self.assertRaises(ValueError):t.join('New',t.code)

    def test_return_blind_and_dealer(self):
        t,k=make_table(3);t.players[1]['sitting']=True;t.start(k[0]);done(t)
        t.players[1]['sitting']=False;t.start(k[0]);self.assertEqual(t.players[1]['bet'],20)
        t,k=make_table(2);t.start(k[0]);prev=t.bb_token;done(t);t.start(k[0])
        self.assertEqual(t.players[t.dealer]['token'],prev)

class HttpFlow(unittest.TestCase):
    def test_full_six_client_flow(self):
        with tempfile.TemporaryDirectory() as d:
            source=pathlib.Path(game.__file__);dst=pathlib.Path(d)/source.name;shutil.copy(source,dst)
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            base='http://127.0.0.1:'+str(port);tokens=[];nonces=[format(i+111,'032x') for i in range(6)]
            def up():
                proc=subprocess.Popen([sys.executable,str(dst),'--port',str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for i in range(100):
                    try:req('/state');return proc
                    except OSError:time.sleep(.03)
                proc.terminate();proc.wait();raise RuntimeError('server not ready')
            def req(path,data=None):
                try:
                    r=urllib.request.urlopen(urllib.request.Request(base+path,json.dumps(data).encode() if data is not None else None,{'Content-Type':'application/json'}),timeout=3)
                    return r.status,json.load(r)
                except urllib.error.HTTPError as e:return e.code,json.load(e)
            def get(i):return req('/state?token='+tokens[i])[1]
            def act(i,kind,expected=200,**kw):
                status,out=req('/action',dict(token=tokens[i],revision=get(i)['revision'],kind=kind,**kw))
                self.assertEqual(status,expected,out);return out
            proc=up()
            try:
                code=''
                for i in range(6):
                    status,out=req('/join',dict(name='P'+str(i),code=code,nonce=nonces[i]));self.assertEqual(status,200);tokens.append(out['token']);code=out['state']['code']
                self.assertEqual(req('/join',dict(name='Overflow',code=code))[0],400)
                def invite(path,host):
                    try:
                        with urllib.request.urlopen(urllib.request.Request(base+path,headers={'Host':host}),timeout=3) as r:
                            return r.status,r.headers.get('Content-Type'),r.read()
                    except urllib.error.HTTPError as e:return e.code,e.headers.get('Content-Type'),e.read()
                lan='10.222.207.101:'+str(port)
                self.assertEqual(invite('/invite',lan)[0],403)
                act(1,'display',400,enabled=True)
                act(0,'display',enabled=True)
                status,mime,body=invite('/invite',lan)
                self.assertEqual(status,200)
                self.assertEqual(json.loads(body)['joinUrl'],'http://'+lan+'/?code='+code)
                status,mime,body=invite('/invite.svg',lan)
                self.assertEqual(status,200);self.assertIn('image/svg+xml',mime);self.assertIn(b'<svg ',body)
                self.assertEqual(invite('/invite','127.0.0.1:'+str(port))[0],400)
                self.assertEqual(invite('/invite','10.222.207.101:1')[0],400)
                public=req('/table/state')[1]
                self.assertTrue(public['sharedTable']);self.assertNotIn('code',public)
                act(0,'display',enabled=False)
                self.assertEqual(invite('/invite.svg',lan)[0],403)

                settings=dict(get(0)['settings'],mode='casual',latejoin=True)
                act(0,'settings',settings=settings);act(0,'adjust',seat=2,stack=2500,reason='Count correction')
                act(0,'start',400)
                for i in range(1,6):act(i,'ack')
                act(0,'start')
                s=get(0);i=s['turn'];self.assertEqual(get(i)['legal']['minRaise'],21)
                # Duplicate requests: one wins, one is rejected by revision.
                body=dict(token=tokens[i],revision=get(i)['revision'],kind='raise',amount=21)
                with concurrent.futures.ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:req('/action',body)[0],range(2)))
                self.assertEqual(sorted(results),[200,400])
                self.assertTrue(all(c=='XX' for j,p in enumerate(get(0)['players']) if j!=0 for c in p['cards']))
                act(0,'kick',400,seat=1);act(0,'adjust',400,seat=1,stack=200,reason='Invalid timing');act(0,'skip',400)
                act(0,'reset');self.assertIsNotNone(get(0)['resetVote'])
                act(1,'vote_reset',approve=False)
                while get(0)['phase']!='done':
                    s=get(0);act(s['turn'],'call')
                self.assertEqual(sum(x['stack'] for x in get(0)['players']),12500)
                balance=get(2)['players'][2]['stack'];act(2,'leave')
                self.assertIsNone(get(2)['me'])
                code2,out=req('/join',dict(name='P2',code=code,nonce=nonces[2]));self.assertEqual(code2,200);self.assertEqual(out['token'],tokens[2]);self.assertEqual(out['state']['players'][out['state']['me']]['stack'],balance)
                idx=get(1)['me'];act(0,'kick',seat=idx);self.assertEqual(get(1)['departedStatus'],'kicked')
                self.assertEqual(req('/join',dict(name='P1',code=code,nonce=nonces[1]))[0],400)
                parked=get(0)['departed'];target=next(i for i,p in enumerate(parked) if p['name']=='P1')
                act(0,'unkick',seat=target)
                self.assertEqual(req('/join',dict(name='P1',code=code,nonce=nonces[1]))[0],200)
                act(0,'transfer',seat=get(1)['me'])
                act(0,'reset',400);act(1,'reset');s=get(1)
                self.assertEqual(s['session'],2);self.assertEqual(s['phase'],'lobby');self.assertEqual(s['previous'][0]['adjustments'][0]['after'],2500)
                self.assertTrue(all(x['stack']==2000 for x in s['players']))
                # Full restart and restoration.
                proc.terminate();proc.wait();proc=up()
                for i in range(6):self.assertIsNotNone(get(i)['me'])
                s=get(1);self.assertTrue(s['host']);self.assertEqual(s['session'],2)
                act(1,'settings',settings=dict(s['settings'],mode='standard'));act(1,'start')
                i=get(1)['turn'];turn_token=get(1)['players'][i]['name'];j=int(turn_token[1:]);self.assertEqual(get(j)['legal']['minRaise'],40)
                act(1,'reset')
                for i in range(6):
                    if i!=1:act(i,'vote_reset',approve=True)
                self.assertEqual(get(1)['phase'],'lobby');self.assertEqual(get(1)['session'],3)
            finally:
                proc.terminate();proc.wait()

if __name__=='__main__':unittest.main(verbosity=2)
