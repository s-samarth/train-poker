#!/usr/bin/env python3
"""Train Poker - offline, virtual-chip Texas Hold'em. Python 3 standard library only."""
import argparse, collections, copy, itertools, json, os, pathlib, random, secrets, socket, threading, time, unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

"""Offline IPv4 join links and QR Model 2 version 3-L encoder.

Only Python standard library is needed. Version 3-L has 55 data codewords,
15 Reed-Solomon error-correction codewords in one block, and 7 remainder
bits; its 53-byte capacity comfortably contains an IPv4 join URL.
"""
import ipaddress
import re


def join_url_from_host(host, code):
    """Validate the HTTP Host header and return a private IPv4 join URL."""
    if not isinstance(host, str) or not isinstance(code, str):
        raise ValueError('QR invitations need a local IPv4 address.')
    match = re.fullmatch(r'([0-9]{1,3}(?:\.[0-9]{1,3}){3})(?::([0-9]{1,5}))?', host)
    if not match:
        raise ValueError('Open the table using the host\'s Wi-Fi IPv4 address.')
    try:
        address = ipaddress.IPv4Address(match[1])
    except ValueError:
        raise ValueError('Invalid host IPv4 address.') from None
    # Do not emit unusable loopback URLs, public addresses or arbitrary Host
    # header text. Link-local and shared IPv4 hotspots are also supported.
    if not any(address in ipaddress.IPv4Network(network) for network in (
        '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
        '169.254.0.0/16', '100.64.0.0/10',
    )):
        raise ValueError('Open the table using the host\'s Wi-Fi IPv4 address.')
    port = int(match[2] or '80')
    if not 1 <= port <= 65535:
        raise ValueError('Invalid host port.')
    if not re.fullmatch(r'[0-9A-Fa-f]{4}', code):
        raise ValueError('Invalid table code.')
    return f"http://{address}" + (f":{port}" if port != 80 else '') + f"/?code={code.upper()}"


def _qr_mult(a, b):
    """GF(256) multiplication, primitive polynomial x^8+x^4+x^3+x^2+1."""
    c = 0
    while b:
        if b & 1:
            c ^= a
        a = (a << 1) ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return c


def _qr_rs(data, degree=15):
    polynomial = [1]
    root = 1
    for _ in range(degree):
        new = [0] * (len(polynomial) + 1)
        for i, coefficient in enumerate(polynomial):
            new[i] ^= coefficient
            new[i + 1] ^= _qr_mult(coefficient, root)
        polynomial = new
        root = _qr_mult(root, 2)
    remainder = list(data) + [0] * degree
    for i in range(len(data)):
        factor = remainder[i]
        for j, coefficient in enumerate(polynomial):
            remainder[i + j] ^= _qr_mult(factor, coefficient)
    return remainder[-degree:]


def _qr_mask(mask, x, y):
    xy = x * y
    return (
        (x+y) % 2 == 0,
        y % 2 == 0,
        x % 3 == 0,
        (x+y) % 3 == 0,
        (y//2 + x//3) % 2 == 0,
        xy % 2 + xy % 3 == 0,
        (xy % 2 + xy % 3) % 2 == 0,
        ((x+y) % 2 + xy % 3) % 2 == 0,
    )[mask]


def _qr_penalty(matrix):
    n = len(matrix)
    cost = 0
    for row in matrix + [list(column) for column in zip(*matrix)]:
        run_color = None
        run_length = 0
        for color in row:
            if color == run_color:
                run_length += 1
                if run_length == 5:
                    cost += 3
                elif run_length > 5:
                    cost += 1
            else:
                run_length = 1
                run_color = color
        for i in range(n - 10):
            pattern = row[i:i+11]
            if pattern in ([1,0,1,1,1,0,1,0,0,0,0], [0,0,0,0,1,0,1,1,1,0,1]):
                cost += 40
    for y in range(n-1):
        for x in range(n-1):
            if matrix[y][x] == matrix[y][x+1] == matrix[y+1][x] == matrix[y+1][x+1]:
                cost += 3
    cost += abs(sum(map(sum, matrix))*20 - n*n*10) // (n*n) * 10
    return cost


def qr_matrix(text):
    """Return a 29x29 bool QR matrix for a short ASCII/UTF-8 payload."""
    encoded = text.encode('utf-8')
    if len(encoded) > 53:
        raise ValueError('Join URL is too long for the offline QR encoder.')
    # Byte mode, 8-bit length; terminator, byte alignment, pad codewords.
    bits = [0, 1, 0, 0]
    bits.extend((len(encoded) >> i) & 1 for i in range(7, -1, -1))
    for byte in encoded:
        bits.extend((byte >> i) & 1 for i in range(7, -1, -1))
    bits.extend([0] * min(4, 440 - len(bits)))
    bits.extend([0] * ((-len(bits)) % 8))
    data = [sum(bits[i+j] << (7-j) for j in range(8)) for i in range(0,len(bits),8)]
    while len(data) < 55:
        data.append((0xEC, 0x11)[(len(data) - len(bits)//8) % 2])
    stream = [((byte >> i) & 1) for byte in data + _qr_rs(data) for i in range(7,-1,-1)] + [0]*7
    n = 29
    base = [[None] * n for _ in range(n)]

    def put(matrix, x, y, color):
        matrix[y][x] = bool(color)

    # Finder patterns with separators.
    for cx, cy in ((3,3),(n-4,3),(3,n-4)):
        for dy in range(-4,5):
            for dx in range(-4,5):
                x, y = cx+dx, cy+dy
                if 0 <= x < n and 0 <= y < n:
                    distance = max(abs(dx), abs(dy))
                    put(base, x,y, distance not in (2,4))
    # Timing and single version-3 alignment pattern.
    for i in range(8,n-8):
        put(base, i,6,i%2==0)
        put(base, 6,i,i%2==0)
    for dy in range(-2,3):
        for dx in range(-2,3):
            put(base,22+dx,22+dy,max(abs(dx),abs(dy)) != 1)

    def draw_format(matrix, mask):
        # ECC level L = 01. BCH(15,5) and format XOR mask.
        value = 8 | mask
        remainder = value
        for _ in range(10):
            remainder = (remainder << 1) ^ ((remainder >> 9) * 0x537)
        pattern = ((value << 10) | remainder) ^ 0x5412
        f = lambda i: (pattern >> i) & 1
        for i in range(6):
            put(matrix,8,i,f(i))
        put(matrix,8,7,f(6))
        put(matrix,8,8,f(7))
        put(matrix,7,8,f(8))
        for i in range(9,15):
            put(matrix,14-i,8,f(i))
        for i in range(8):
            put(matrix,n-1-i,8,f(i))
        for i in range(8,15):
            put(matrix,8,n-15+i,f(i))
        put(matrix,8,n-8,1)

    draw_format(base,0)
    # Data traverses two-column stripes, from bottom-right upward first.
    coords = []
    right, upward = n-1, True
    while right >= 1:
        if right == 6:
            right = 5
        for y in (range(n-1,-1,-1) if upward else range(n)):
            for x in (right,right-1):
                if base[y][x] is None:
                    coords.append((x,y))
        right -= 2
        upward = not upward
    assert len(coords) == len(stream) == 567
    best, best_cost = None, None
    for mask in range(8):
        matrix = [row[:] for row in base]
        draw_format(matrix,mask)
        for (x,y), bit in zip(coords,stream):
            put(matrix,x,y,bit ^ _qr_mask(mask,x,y))
        cost = _qr_penalty(matrix)
        if best_cost is None or cost < best_cost:
            best,best_cost = matrix,cost
    return best


def qr_svg(text):
    """Generate an SVG with an exact four-module white quiet zone."""
    matrix = qr_matrix(text)
    n = len(matrix) + 8
    path = ''.join(f'M{x+4} {y+4}h1v1h-1z' for y,row in enumerate(matrix) for x,on in enumerate(row) if on)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{n*8}" height="{n*8}" '
        f'viewBox="0 0 {n} {n}" shape-rendering="crispEdges" role="img" aria-label="Join table QR code">'
        f'<rect x="0" y="0" width="{n}" height="{n}" fill="#fff"/>'
        f'<path fill="#000" d="{path}"/></svg>'
    )


SB, BB, START = 10, 20, 2000
LOCK = threading.RLock()
SEEN = {}
ONLINE_WINDOW = 12
AWAY_GRACE = 60
VOID_AFTER = 180
DEFAULTS = dict(start=2000,sb=10,bb=20,rebuy=True,increase=0,timer=0,mode='standard',latejoin=False,sharedTable=False)
RANKS = '23456789TJQKA'
SUITS = 'shdc'
HAND_NAMES = ['High card','One pair','Two pair','Three of a kind','Straight','Flush','Full house','Four of a kind','Straight flush']

def rank5(cards):
    rs=sorted([RANKS.index(c[0])+2 for c in cards],reverse=True)
    counts=collections.Counter(rs)
    groups=sorted([(v,k) for k,v in counts.items()],reverse=True)
    unique=sorted(counts,reverse=True)
    high=unique[0] if len(unique)==5 and unique[0]-unique[-1]==4 else (5 if unique==[14,5,4,3,2] else 0)
    flush=len({c[1] for c in cards})==1
    if flush and high:return (8,high)
    if groups[0][0]==4:return (7,groups[0][1],groups[1][1])
    if groups[0][0]==3 and groups[1][0]==2:return (6,groups[0][1],groups[1][1])
    if flush:return (5,*rs)
    if high:return (4,high)
    if groups[0][0]==3:return (3,groups[0][1],*sorted([k for k,v in counts.items() if v==1],reverse=True))
    if groups[0][0]==2 and groups[1][0]==2:return (2,groups[0][1],groups[1][1],groups[2][1])
    if groups[0][0]==2:return (1,groups[0][1],*sorted([k for k,v in counts.items() if v==1],reverse=True))
    return (0,*rs)

def rank(cards): return max(rank5(c) for c in itertools.combinations(cards,5))
def best_cards(cards):return list(max(itertools.combinations(cards,5),key=rank5))

class Table:
    def __init__(self):
        self.players=[]; self.host=''; self.code=secrets.token_hex(2).upper()
        self.phase='lobby'; self.handnum=0; self.dealer=-1; self.turn=None
        self.board=[]; self.deck=[]; self.current=0; self.minraise=BB
        self.logs=[]; self.result=[]; self.finalpot=0
        self.dirty=0; self.settings=DEFAULTS.copy(); self.history=[]; self.sb=SB; self.bb=BB; self.deadline=0
        self.session=1; self.previous=[]; self.retired=[]; self.bb_token=''; self.turn_since=0; self.paused_at=0; self.voided=False; self.reset_vote=None; self.departed=[]; self.adjustments=[]; self.balance_epoch=0
        self.event_seq=0;self.action_events=[]

    def record_action(self,p,paid):
        # Only confirmed public actions; no private cards, identities or credentials.
        self.event_seq+=1
        self.action_events=(self.action_events+[dict(id=self.event_seq,hand=self.handnum,session=self.session,name=p['name'],action=p['action'],paid=paid,allIn=not p['stack'] and not p['folded'])])[-12:]

    def say(self,msg): self.logs=(self.logs+[msg])[-12:]
    def touch(self): self.dirty+=1
    def join(self,name,code,nonce=''):
        if nonce:
            if len(nonce)!=32 or any(c not in '0123456789abcdef' for c in nonce):raise ValueError('Invalid join key.')
            for p in self.players:
                if p.get('nonce') and secrets.compare_digest(p['nonce'],nonce):return p['token']
            for p in self.departed:
                if p.get('nonce') and secrets.compare_digest(p['nonce'],nonce):return self.return_seat(p['token'])
        if (self.players or self.departed) and code.upper()!=self.code:raise ValueError('Incorrect table code.')
        if len(self.players)>=6:raise ValueError('The table is full (6 players).')
        if self.phase not in ('lobby','done') or (self.handnum and not self.settings.get('latejoin')):raise ValueError('New seats are closed. Existing players can return between hands, or the host can start a new session.')
        if len(self.players)+len(self.departed)>=24:raise ValueError('Session registration limit reached. Reset to admit more players.')
        name=name.strip()[:20]
        if not name or any(unicodedata.category(c) in ('Cc','Cs') for c in name):raise ValueError('Enter a valid name.')
        if any(p['name'].casefold()==name.casefold() for p in self.players+self.departed):raise ValueError('Name already in use. Choose a different name.')
        token=secrets.token_urlsafe(24)
        self.players.append(dict(token=token,nonce=nonce,name=name,stack=self.settings['start'],bought=self.settings['start'],admin_delta=0,ack=0,leaving=False,missed=bool(self.handnum),recovery=secrets.token_hex(5).upper(),sitting=False,cards=[],folded=False,bet=0,total=0,acted=False,at=0,action=''))
        if not self.host:self.host=token
        self.say(name+' joined the table');self.touch()
        return token

    def configure(self,token,settings):
        if not isinstance(settings,dict):raise ValueError('Invalid settings.')
        if token!=self.host or self.phase!='lobby':raise ValueError('Settings can only be changed before the first hand.')
        if self.adjustments:raise ValueError('Reset the lobby before changing settings after manual chip adjustments.')
        start,sb,bb,increase,timer=(settings.get(k) for k in ('start','sb','bb','increase','timer'))
        if any(type(x) is not int for x in (start,sb,bb,increase,timer)):raise ValueError('Settings must be whole numbers.')
        if not 100<=start<=100000 or not 1<=sb<bb<=start or increase not in (0,10,20) or timer not in (0,30,60,120):raise ValueError('Invalid table settings.')
        if type(settings.get('rebuy')) is not bool:raise ValueError('Invalid rebuy setting.')
        mode=settings.get('mode',self.settings.get('mode','standard'))
        if mode not in ('standard','casual'):raise ValueError('Invalid poker mode.')
        latejoin=settings.get('latejoin',self.settings.get('latejoin',False))
        if type(latejoin) is not bool:raise ValueError('Invalid late-join setting.')
        self.settings=dict(start=start,sb=sb,bb=bb,increase=increase,timer=timer,rebuy=settings['rebuy'],mode=mode,latejoin=latejoin,sharedTable=self.settings.get('sharedTable',False))
        self.sb=sb;self.bb=bb
        for p in self.players+self.departed:p['stack']=start;p['bought']=start;p['admin_delta']=0
        self.say('Host updated table settings · '+mode.capitalize()+' poker');self.touch()

    def set_display(self,token,enabled):
        if token!=self.host:raise ValueError('Only the host can change the table display mode.')
        if type(enabled) is not bool:raise ValueError('Invalid display mode.')
        if enabled!=self.settings.get('sharedTable',False):
            self.settings['sharedTable']=enabled
            self.say('Host switched to '+('shared table display' if enabled else 'phone-only display'));self.touch()

    def park_seat(self,i,kicked=False):
        if self.phase not in ('lobby','done'):raise ValueError('Seat changes take effect between hands.')
        p=self.players.pop(i)
        if i<=self.dealer:self.dealer-=1
        p.update(cards=[],folded=False,bet=0,total=0,acted=False,at=0,action='',sitting=False,leaving=False,kicked=kicked,departed_hand=self.handnum)
        self.departed.append(p);SEEN.pop(p['token'],None)
        self.say(p['name']+(' was kicked by the host' if kicked else ' left the table')+'; stack preserved: '+str(p['stack']))
        if p['token']==self.host:
            successor=next((x for x in self.players if time.time()-SEEN.get(x['token'],0)<ONLINE_WINDOW),self.players[0] if self.players else None)
            self.host=successor['token'] if successor else ''
            if successor:self.say(successor['name']+' is now host')
        self.touch()

    def remove(self,token,target):
        if token!=self.host or self.phase not in ('lobby','done'):raise ValueError('Only the host can kick between hands.')
        if type(target) is not int or not 0<=target<len(self.players) or self.players[target]['token']==self.host:raise ValueError('Invalid seat.')
        self.park_seat(target,True)

    def leave(self,token):
        i=self.idx(token);p=self.players[i]
        if self.phase in ('lobby','done'):self.park_seat(i);return
        if p.get('leaving'):
            p['leaving']=False;self.say(p['name']+' cancelled leaving');self.touch();return
        p['leaving']=True;self.say(p['name']+' will leave after the hand');self.touch()
        if self.turn==i and not self.paused_at and not self.should_pause(time.time()):self.act(i,'fold')

    def finish_departures(self):
        for i in range(len(self.players)-1,-1,-1):
            if self.players[i].get('leaving'):self.park_seat(i)

    def return_seat(self,token):
        if self.phase not in ('lobby','done'):raise ValueError('Wait for the current hand to finish before returning.')
        if len(self.players)>=6:raise ValueError('The table is full. Your stack is still saved.')
        p=next((x for x in self.departed if x['token']==token),None)
        if p is None:raise ValueError('Seat not found.')
        if p.get('kicked'):raise ValueError('The host must allow you to return.')
        self.departed.remove(p);p.update(leaving=False,kicked=False,sitting=False,missed=bool(p.get('missed') or self.handnum>p.get('departed_hand',0)))
        self.players.append(p)
        if not self.host:self.host=token
        self.say(p['name']+' returned with '+str(p['stack'])+' chips');self.touch()
        return token

    def unkick(self,token,target):
        if token!=self.host or self.phase not in ('lobby','done'):raise ValueError('Only the host can allow a return between hands.')
        if type(target) is not int or not 0<=target<len(self.departed):raise ValueError('Invalid departed seat.')
        p=self.departed[target]
        if not p.get('kicked'):raise ValueError('Player can already return.')
        p['kicked']=False;self.say('Host allowed '+p['name']+' to return with the saved stack.');self.touch()

    def score_row(self,p):
        bought=p.get('bought');delta=p.get('admin_delta',0)
        return dict(name=p['name'],stack=p['stack'],bought=bought,admin_delta=delta,net=p['stack']-bought-delta if bought is not None else None)

    def adjust_stack(self,token,target,stack,reason):
        if token!=self.host or self.phase not in ('lobby','done'):raise ValueError('Only the host can adjust balances between hands.')
        if type(target) is not int or not 0<=target<len(self.players):raise ValueError('Invalid seat.')
        if type(stack) is not int or not 0<=stack<=1000000000:raise ValueError('Enter a whole chip balance from 0 to 1,000,000,000.')
        if not isinstance(reason,str):raise ValueError('Enter a public reason.')
        reason=reason.strip()[:80]
        if not reason or any(unicodedata.category(c) in ('Cc','Cs') for c in reason):raise ValueError('Enter a public reason.')
        p=self.players[target];before=p['stack']
        if stack==before:raise ValueError('Balance is unchanged.')
        p['stack']=stack;p['admin_delta']=p.get('admin_delta',0)+stack-before
        entry=dict(name=p['name'],before=before,after=stack,reason=reason,host=self.players[self.idx(token)]['name'],hand=self.handnum)
        self.adjustments=(self.adjustments+[entry])[-100:]
        self.balance_epoch+=1;self.players[self.idx(token)]['ack']=self.balance_epoch
        self.say('Admin balance: '+p['name']+' '+str(before)+' → '+str(stack)+' ('+reason+')');self.touch()

    def ack_balance(self,token):
        if self.phase not in ('lobby','done'):raise ValueError('Balance reviews happen between hands.')
        p=self.players[self.idx(token)]
        if self.balance_epoch>p.get('ack',0):p['ack']=self.balance_epoch;self.touch()

    def minimum_increment(self):
        return 1 if self.settings.get('mode')=='casual' else self.minraise

    def request_reset(self,token):
        if token!=self.host:raise ValueError('Only the host can request a reset.')
        if self.phase in ('lobby','done'):return self.reset(token)
        if self.reset_vote:raise ValueError('A reset vote is already open.')
        self.reset_vote=dict(yes=[token],expires=time.time()+60)
        self.say('Host requested a reset during the hand. All seated players must approve.');self.touch()

    def vote_reset(self,token,approve):
        self.idx(token)
        if type(approve) is not bool:raise ValueError('Choose approve or decline.')
        if not self.reset_vote or self.phase in ('lobby','done') or time.time()>=self.reset_vote['expires']:
            raise ValueError('There is no active reset request.')
        if not approve:
            self.reset_vote=None;self.say('Reset request declined; play continues.');self.touch();return
        if token not in self.reset_vote['yes']:
            self.reset_vote['yes'].append(token);self.touch()
        if set(self.reset_vote['yes'])=={p['token'] for p in self.players}:
            self.void_hand('All seated players approved reset')
            self.reset(self.host)
            self.say('Unanimous mid-hand reset: every committed chip was returned first.')

    def reset(self,token):
        if token!=self.host:raise ValueError('Only the host can reset the session.')
        if self.phase not in ('lobby','done'):raise ValueError('Finish the current hand before resetting the session.')
        # Archive the completed session; keep seats, private keys, code and settings.
        if self.handnum or self.adjustments:
            self.previous=(self.previous+[dict(session=self.session,hands=self.handnum,mode=self.settings.get('mode','standard'),players=[self.score_row(p) for p in self.players+self.departed]+self.retired[:],adjustments=self.adjustments[:])])[-5:]
        self.session+=1;self.phase='lobby';self.handnum=0;self.dealer=-1;self.bb_token='';self.turn=None
        self.board=[];self.deck=[];self.current=0;self.minraise=1 if self.settings.get('mode')=='casual' else self.settings['bb'];self.sb=self.settings['sb'];self.bb=self.settings['bb']
        self.result=[];self.finalpot=0;self.history=[];self.retired=[];self.departed=[];self.adjustments=[];self.balance_epoch=0;self.deadline=0;self.turn_since=0;self.paused_at=0;self.voided=False;self.reset_vote=None
        for p in self.players:
            p.update(stack=self.settings['start'],bought=self.settings['start'],cards=[],folded=False,bet=0,total=0,acted=False,at=0,action='',sitting=False,missed=False,leaving=False,admin_delta=0,ack=0)
        self.action_events=[];self.logs=[];self.say('Host reset the session. All players have equal starting chips.');self.touch()

    def transfer_host(self,token,target=None):
        if self.phase not in ('lobby','done'):raise ValueError('Host changes are allowed only between hands.')
        if token==self.host:
            i=target
            if type(i) is not int or not 0<=i<len(self.players) or self.players[i]['token']==token:raise ValueError('Select another player.')
            if time.time()-SEEN.get(self.players[i]['token'],0)>=ONLINE_WINDOW:raise ValueError('Select a connected player.')
        else:
            if target is not None or time.time()-SEEN.get(self.host,0)<AWAY_GRACE:raise ValueError('The host is still available.')
            i=self.idx(token)
        self.host=self.players[i]['token'];self.say(self.players[i]['name']+' is now host');self.touch()

    def prepare_start(self,token,now=None):
        if token!=self.host or self.phase not in ('lobby','done'):raise ValueError('Only the host can deal between hands.')
        now=time.time() if now is None else now
        for p in self.players:
            if p['stack']<=0 or p['sitting']:continue
            away=now-SEEN.get(p['token'],0)
            if away>=AWAY_GRACE:
                p['sitting']=True;self.say(p['name']+' is away and will sit out')
            elif away>=ONLINE_WINDOW:raise ValueError('Waiting for '+p['name']+' to reconnect (up to 60 seconds).')
        self.start(token)

    def should_pause(self,now):
        live=self.live()
        # If every other live player loses the LAN, do not award the pot to a lone connected phone.
        if self.turn is None or len(live)<2:return False
        online=sum(now-SEEN.get(self.players[i]['token'],0)<ONLINE_WINDOW for i in live)
        return online<(1 if len(self.canact())==1 else max(2,(len(live)+1)//2))

    def void_hand(self,reason='Prolonged network outage'):
        # A sustained whole-table outage cannot award an uncontested pot.
        self.finalpot=sum(p['total'] for p in self.players);self.result=[]
        for p in self.players:
            if p['total']:
                p['stack']+=p['total']
                self.result.append(dict(name=p['name'],amount=p['total'],refund=p['total'],hand='Voided hand refunded',cards=[]))
        self.phase='done';self.turn=None;self.deadline=0;self.turn_since=0;self.paused_at=0;self.voided=True;self.reset_vote=None
        self.history=(self.history+[dict(hand=self.handnum,board=self.board[:],result=self.result[:],pot=self.finalpot,voided=True)])[-50:]
        self.say('Hand voided: '+reason+'; all bets returned.');self.touch();self.finish_departures()

    def tick(self,now=None):
        now=time.time() if now is None else now
        if self.reset_vote and now>=self.reset_vote['expires']:
            self.reset_vote=None;self.say('Reset vote expired; play continues.');self.touch()
        if self.turn is None:return
        if self.should_pause(now):
            if not self.paused_at:self.paused_at=now;self.say('Hand paused: waiting for players to reconnect.');self.touch()
            elif now-self.paused_at>=VOID_AFTER:self.void_hand()
            return
        if self.paused_at:
            if self.deadline:self.deadline+=max(0,now-self.paused_at)
            self.paused_at=0;self.turn_since=now;self.say('Players reconnected. Hand resumed.');self.touch()
            return
        i=self.turn;p=self.players[i]
        if p.get('leaving'):
            self.act(i,'fold');return
        away=now-max(SEEN.get(p['token'],0),self.turn_since)>=AWAY_GRACE
        expired=bool(self.deadline and now>=self.deadline)
        if away or expired:
            self.say(p['name']+(' disconnected' if away else ' timed out')+'; automatic action')
            self.act(i,'check' if p['bet']>=self.target(i) else 'fold')

    def idx(self,token):
        for i,p in enumerate(self.players):
            if p['token']==token:return i
        raise ValueError('Session not found. Join the table again.')

    def cycle(self,after,allowed):
        return next(((after+i)%len(self.players) for i in range(1,len(self.players)+1) if (after+i)%len(self.players) in allowed),None)
    def live(self): return [i for i,p in enumerate(self.players) if p['cards'] and not p['folded']]
    def canact(self):return [i for i in self.live() if self.players[i]['stack']>0]
    def pay(self,p,amt):
        amt=min(amt,p['stack']);p['stack']-=amt;p['bet']+=amt;p['total']+=amt
    def start(self,token):
        if token!=self.host:raise ValueError('Only the host can start a hand.')
        if self.phase not in ('lobby','done'):raise ValueError('The hand is in progress.')
        eligible=[i for i,p in enumerate(self.players) if p['stack']>0 and not p.get('sitting')]
        if len(eligible)<2:raise ValueError('Need at least two players with chips.')
        if any(self.players[i].get('ack',0)<self.balance_epoch for i in eligible):raise ValueError('All participating players must acknowledge the updated chip balances.')
        self.handnum+=1;self.action_events=[];self.phase='preflop';self.board=[];self.result=[];self.finalpot=0;self.deadline=0;self.paused_at=0;self.voided=False;self.reset_vote=None
        power=(self.handnum-1)//self.settings['increase'] if self.settings['increase'] else 0
        self.sb=self.settings['sb']*(2**min(power,12));self.bb=self.settings['bb']*(2**min(power,12))
        self.deck=[r+s for r in RANKS for s in SUITS];random.SystemRandom().shuffle(self.deck)
        for p in self.players:
            if p.get('sitting') and p['stack']>0:p['missed']=True
            p.update(cards=[],folded=False,bet=0,total=0,acted=False,at=0,action='')
        if self.handnum==1:self.dealer=secrets.choice(eligible)
        elif len(eligible)==2 and any(self.players[i]['token']==self.bb_token for i in eligible):self.dealer=next(i for i in eligible if self.players[i]['token']==self.bb_token)
        else:self.dealer=self.cycle(self.dealer,eligible)
        order=[(self.dealer+j)%len(self.players) for j in range(1,len(self.players)+1) if (self.dealer+j)%len(self.players) in eligible]
        for _ in range(2):
            for i in order:self.players[i]['cards'].append(self.deck.pop())
        small=self.dealer if len(eligible)==2 else self.cycle(self.dealer,eligible)
        big=self.cycle(small,eligible)
        self.pay(self.players[small],self.sb);self.players[small]['action']='Small blind'
        self.pay(self.players[big],self.bb);self.players[big]['action']='Big blind'
        self.bb_token=self.players[big]['token']
        for i in eligible:
            p=self.players[i]
            if p.get('missed'):
                add=max(0,self.bb-p['bet'])
                if add:self.pay(p,add);p['action']='Returning blind'
                p['missed']=False
                self.say(p['name']+' returns (posted live big blind)')
        self.current=self.bb;self.minraise=1 if self.settings.get('mode')=='casual' else self.bb
        self.say('Hand '+str(self.handnum)+' • '+self.players[self.dealer]['name']+' is dealer')
        self.advance(big);self.touch()

    def needs(self):
        able=self.canact()
        if len(able)==1:
            i=able[0];p=self.players[i]
            actual=max((self.players[j]['bet'] for j in self.live() if j!=i),default=0)
            return [i] if p['bet']<actual else []
        return [i for i in able if not self.players[i]['acted'] or self.players[i]['bet']<self.current]

    def target(self,i):
        if len(self.canact())==1:return max((self.players[j]['bet'] for j in self.live() if j!=i),default=0)
        return self.current
    def raise_allowed(self,i):
        p=self.players[i]
        return len(self.canact())>1 and p['bet']+p['stack']>self.current and (not p['acted'] or self.current-p['at']>=self.minimum_increment())

    def act(self,i,kind,amount=0):
        if self.turn!=i or self.phase in ('lobby','done'):raise ValueError('It is not your turn.')
        if self.paused_at:raise ValueError('The hand is paused for reconnecting players.')
        p=self.players[i];due=max(0,self.target(i)-p['bet']);before=p['stack']
        if kind=='fold':p['folded']=True;p['action']='Fold'
        elif kind in ('check','call'):
            if kind=='check' and due:raise ValueError('You must call or fold.')
            paid=min(p['stack'],due);self.pay(p,paid);p['action']='Check' if not paid else 'Call '+str(paid)
        elif kind in ('raise','allin'):
            target=p['bet']+p['stack'] if kind=='allin' else amount
            if not isinstance(target,int) or isinstance(target,bool) or target<=p['bet'] or target>p['bet']+p['stack']:raise ValueError('Invalid bet amount.')
            if target<=self.current:
                if kind!='allin' or target>self.target(i):raise ValueError('Use Call instead.')
                self.pay(p,target-p['bet']);p['action']='All in'
            else:
                if not self.raise_allowed(i):raise ValueError('Raising is not available.')
                increase=target-self.current
                minimum=self.minimum_increment()
                if increase<minimum and target!=p['bet']+p['stack']:raise ValueError(f'Minimum raise to {self.current+minimum}.')
                self.pay(p,target-p['bet'])
                if increase>=minimum:
                    self.minraise=1 if self.settings.get('mode')=='casual' else increase
                    for j in self.live():
                        if j!=i:self.players[j]['acted']=False
                self.current=target;p['action']='All in' if not p['stack'] else 'Raise to '+str(target)
        else:raise ValueError('Unknown action.')
        if not p['stack'] and not p['folded']:p['action']='All in'
        p['acted']=True;p['at']=self.current
        self.say(p['name']+': '+p['action']);self.record_action(p,before-p['stack']);self.turn=None;self.advance(i);self.touch()

    def advance(self,after):
        while True:
            live=self.live()
            if len(live)==1:self.settle(live);return
            needs=self.needs()
            if needs:
                self.turn=self.cycle(after,needs);self.turn_since=time.time();self.deadline=self.turn_since+self.settings['timer'] if self.settings['timer'] else 0;return
            if self.phase=='river':self.settle(live);return
            self.deck.pop() # burn
            if self.phase=='preflop':self.phase='flop';self.board.extend(self.deck.pop() for _ in range(3))
            elif self.phase=='flop':self.phase='turn';self.board.append(self.deck.pop())
            else:self.phase='river';self.board.append(self.deck.pop())
            for p in self.players:p.update(bet=0,acted=False,at=0,action='')
            self.current=0;self.minraise=1 if self.settings.get('mode')=='casual' else self.bb;after=self.dealer
            self.say(self.phase.capitalize()+': '+ ' '.join(self.board))

    def settle(self,live):
        self.finalpot=sum(p['total'] for p in self.players)
        payouts=collections.Counter();refunds=collections.Counter();myranks={i:rank(self.players[i]['cards']+self.board) for i in live} if len(live)>1 else {}
        if len(live)==1:
            winner=live[0];payouts[winner]=self.finalpot
            refunds[winner]=max(0,self.players[winner]['total']-max((p['total'] for i,p in enumerate(self.players) if i!=winner),default=0))
        else:
            levels=sorted({p['total'] for p in self.players if p['total']>0});last=0
            for level in levels:
                contributors=[i for i,p in enumerate(self.players) if p['total']>=level]
                pool=(level-last)*len(contributors);last=level
                if len(contributors)==1:payouts[contributors[0]]+=pool;refunds[contributors[0]]+=pool;continue
                contenders=[i for i in contributors if i in live]
                if not contenders: # defensive refund for a layer with no eligible winner
                    for i in contributors:payouts[i]+=pool//len(contributors)
                    continue
                best=max(myranks[i] for i in contenders);winners=[i for i in contenders if myranks[i]==best]
                order=sorted(winners,key=lambda i: ((i-self.dealer-1)%len(self.players)))
                for pos,i in enumerate(order):payouts[i]+=pool//len(order)+(pos<pool%len(order))
        self.result=[]
        for i,amt in payouts.items():
            self.players[i]['stack']+=amt
            self.result.append(dict(name=self.players[i]['name'],amount=amt,refund=refunds[i],hand=HAND_NAMES[myranks[i][0]] if i in myranks else 'Uncontested',cards=best_cards(self.players[i]['cards']+self.board) if i in myranks and amt>refunds[i] else []))
        self.result.sort(key=lambda x:-x['amount'])
        self.say('Payout: '+', '.join(x['name']+' +'+str(x['amount']) for x in self.result))
        self.phase='done';self.turn=None;self.deadline=0;self.turn_since=0;self.paused_at=0;self.reset_vote=None
        self.history=(self.history+[dict(hand=self.handnum,board=self.board[:],result=self.result[:],pot=self.finalpot)])[-50:]
        self.finish_departures()

    def snapshot(self,token):
        try:me=self.idx(token)
        except ValueError:me=None
        public=[]
        for i,p in enumerate(self.players):
            reveal=self.phase=='done' and not self.voided and len(self.live())>1 and not p['folded']
            public.append(dict(name=p['name'],stack=p['stack'],bet=p['bet'],folded=p['folded'],inhand=bool(p['cards']),action=p['action'],cards=p['cards'] if i==me or reveal else ['XX']*len(p['cards']),dealer=i==self.dealer,host=p['token']==self.host,turn=i==self.turn,online=time.time()-SEEN.get(p['token'],0)<ONLINE_WINDOW,away=time.time()-SEEN.get(p['token'],0)>=AWAY_GRACE,sitting=p.get('sitting',False),missed=p.get('missed',False),leaving=p.get('leaving',False),bought=p.get('bought'),admin_delta=p.get('admin_delta',0),ack=p.get('ack',0)>=self.balance_epoch))
        legal=None
        if me is not None and self.turn==me and not self.paused_at:
            p=self.players[me];due=max(0,self.target(me)-p['bet']);mx=p['bet']+p['stack'];allowed=self.raise_allowed(me)
            legal=dict(due=min(due,p['stack']),raiseAllowed=allowed,minRaise=min(self.current+self.minimum_increment(),mx),fullMin=self.current+self.minimum_increment(),maxRaise=mx,allin=(mx<=self.target(me) or allowed))
        return dict(actionEvents=self.action_events if me is not None else [],players=public,me=me,host=token==self.host and bool(token),code=self.code if me is not None else '',recovery=self.players[me].get('recovery','') if me is not None else '',phase=self.phase,hand=self.handnum,board=self.board,turn=self.turn,pot=self.finalpot if self.phase=='done' else sum(p['total'] for p in self.players),result=self.result,logs=self.logs,history=self.history if me is not None else [],legal=legal,revision=self.dirty,settings=self.settings,sb=self.sb,bb=self.bb,deadline=self.deadline,now=time.time(),session=self.session,paused=bool(self.paused_at),voided=self.voided,previous=self.previous if me is not None else [],retired=self.retired+[self.score_row(p) for p in self.departed] if me is not None else [],departed=[dict(name=p['name'],stack=p['stack'],kicked=p.get('kicked',False)) for p in self.departed] if me is not None else [],departedStatus=next(('kicked' if p.get('kicked') else 'left' for p in self.departed if p['token']==token),''),adjustments=self.adjustments if me is not None else [],balanceEpoch=self.balance_epoch,pending=sum(p['stack']>0 and not p.get('sitting') and p.get('ack',0)<self.balance_epoch for p in self.players),hostAway=time.time()-SEEN.get(self.host,0)>=AWAY_GRACE,resetVote=dict(yes=len(self.reset_vote['yes']),total=len(self.players),mine=token in self.reset_vote['yes'],expires=self.reset_vote['expires']) if me is not None and self.reset_vote else None)

    def table_snapshot(self):
        # Read-only public board. Deliberately never includes hole cards
        # before the engine makes them public at a contested showdown.
        shown=self.snapshot('')
        players=[]
        for i,p in enumerate(shown['players']):
            role=''
            if self.phase not in ('lobby','done'):
                if p['action']=='Small blind':role='SB'
                elif p['action']=='Big blind':role='BB'
                elif self.players[i]['token']==self.bb_token:role='BB'
            # The small blind can be derived from the dealt seats and dealer,
            # even after the displayed betting action has changed.
            if self.phase not in ('lobby','done') and self.dealer>=0:
                dealt=[j for j,q in enumerate(self.players) if q['cards']]
                small=self.dealer if len(dealt)==2 else self.cycle(self.dealer,dealt)
                if i==small:role='SB'
            players.append(dict(name=p['name'],stack=p['stack'],bet=p['bet'],folded=p['folded'],inhand=p['inhand'],
                                action=p['action'],dealer=p['dealer'],online=p['online'],sitting=p['sitting'],blind=role,
                                shownCards=[c for c in p['cards'] if c!='XX'] if self.phase=='done' and not self.voided else []))
        result=[dict(name=x['name'],amount=x['amount'],refund=x.get('refund',0),hand=x['hand']) for x in self.result] if self.phase=='done' else []
        events=[dict(id=e['id'],session=e['session'],hand=e['hand'],name=e['name'],action=e['action'],paid=e['paid'],allIn=e.get('allIn',e['action']=='All in')) for e in self.action_events]
        return dict(players=players,board=self.board[:],phase=self.phase,turn=self.turn,pot=shown['pot'],
                    result=result,actionEvents=events,session=self.session,hand=self.handnum,paused=bool(self.paused_at),
                    voided=self.voided,sb=self.sb,bb=self.bb,mode=self.settings.get('mode','standard'),sharedTable=self.settings.get('sharedTable',False),revision=self.dirty)

HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#101b17"><title>Train Poker</title>
<style>
:root{color-scheme:dark;--bg:#131d1a;--panel:#20312b;--felt:#126044;--edge:#4b6e5b;--green:#b6eb9a;--gold:#ffcb69;--dim:#b4c4bc;--text:#f5f9f4}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}button,input{font:inherit}main{max-width:740px;margin:auto;padding:15px 12px max(20px,env(safe-area-inset-bottom))}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}h1{font-size:21px;letter-spacing:1px; margin:0}header small{font-size:11px;color:var(--dim);letter-spacing:1.7px}h2{margin:0 0 8px;font-size:19px}h3{margin:5px 0;font-size:14px}.badge{padding:6px 9px;border-radius:20px;background:#293e32;color:var(--green);font-size:12px;font-weight:700}.badge.off{color:var(--gold);background:#423a27}.panel{background:var(--panel);border:1px solid #35473e;border-radius:18px;padding:16px;margin:10px 0}.dim{color:var(--dim)}.small{font-size:13px}.row{display:flex;gap:8px;align-items:center}.between{justify-content:space-between}.wrap{flex-wrap:wrap}input{background:#121e18;border:1px solid #52655b;color:white;border-radius:9px;padding:12px;width:100%;min-width:0}input:focus{outline:2px solid var(--green)}label{font-size:13px;color:var(--dim);display:block;margin:10px 0 4px}button{border:0;border-radius:11px;padding:12px 13px;cursor:pointer;background:#364c3e;color:#f5f9f4;font-weight:750;min-height:44px}button.primary{background:var(--green);color:#172615}button.warn{background:#6a393c;color:#ffe9e9}button.gold{background:var(--gold);color:#342808}button:disabled{opacity:.35;cursor:default}button.full{width:100%}.table{border:5px solid #344a40;border-radius:26px;background:radial-gradient(ellipse at 50% 25%,#1d8158,#0e5038 75%);box-shadow:inset 0 0 0 2px #327d5d,inset 0 -6px 18px #092b23bb;padding:12px 8px}.seats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}.seat{min-width:0;min-height:97px;border:1px solid #65917c;background:#133c2ee6;border-radius:11px;padding:8px 6px;position:relative;overflow:hidden}.seat.active{border:2px solid var(--gold);box-shadow:0 0 10px #ffcb6944;padding:7px 5px}.seat.you{background:#234b35}.seat.folded{opacity:.55}.seat.empty{background:#11523899;border-style:dashed;color:#b5d8c5;display:grid;place-content:center;font-size:12px}.seat-name{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:700}.stack{font-size:13px;font-variant-numeric:tabular-nums;color:#fbe9a9}.tag{font-size:10px;color:#c3e3c6;margin-left:3px}.action{font-size:11px;color:#cfe0d6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.cards{display:flex;gap:5px;align-items:center;justify-content:center}.card{background:#f9f8f1;color:#1e2924;width:clamp(39px,12.5vw,64px);height:clamp(57px,17vw,86px);border-radius:7px;border:1px solid #fff8;box-shadow:0 2px 3px #0005;display:flex;flex-direction:column;align-items:center;justify-content:center;font-weight:800;font-size:23px;line-height:1.04}.card.red{color:#c53f3c}.card span{font-size:20px}.card.back{background:repeating-linear-gradient(45deg,#284b61 0,#284b61 4px,#3f687b 4px,#3f687b 7px);color:#d4e3e2;border:2px solid #d4e3e2}.card.empty{background:#0e412d74;color:#93c2a7;box-shadow:none;border:1px dashed #6a9e80}.cards.mini{justify-content:flex-start;gap:3px;margin:5px 0}.mini .card{width:24px;height:31px;border-radius:4px;font-size:12px}.mini .card span{font-size:11px}.table-center{text-align:center;padding:15px 1px 18px}.pot{font-size:28px;font-weight:850;color:var(--gold);font-variant-numeric:tabular-nums;margin:3px 0 12px}.phase{font-size:12px;color:#d7ede0;text-transform:uppercase;letter-spacing:1.3px}.own{display:flex;gap:12px;align-items:center;justify-content:center;padding:8px 0}.own .card{width:56px;height:76px}.controls{display:flex;gap:7px;margin-top:10px}.controls button{flex:1;padding:12px 6px}.raise{display:flex;gap:7px;margin-top:8px}.raise input{flex:1} .result{color:var(--green);font-weight:700}.log{font-size:12px;color:var(--dim);line-height:1.5;max-height:100px;overflow:auto}.err{color:#ffd1be;background:#593b30;padding:10px;border-radius:8px;font-size:13px;margin:8px 0}.info{font-size:14px;color:var(--dim);line-height:1.5}.code{font-size:25px;font-weight:900;letter-spacing:5px;color:var(--gold)}.url{word-break:break-all;font-size:13px;color:#b9f0c6}details summary{cursor:pointer;color:#cae5d1;font-size:13px}#join{max-width:480px;margin:12vh auto 0}.hero{font-size:37px;line-height:1.05;margin:0 0 15px;color:var(--green);font-weight:850;letter-spacing:-1px}.hide{display:none!important}
@media(max-width:360px){main{padding:10px 7px}.seat{padding:6px 4px}.seat.active{padding:5px 3px}.seat-name,.stack{font-size:12px}.cards{gap:3px}.controls button{font-size:13px}}
.seat.winner{border:2px solid var(--gold);padding:7px 5px;background:#285333}.bet{color:#d1e3d5;font-size:11px}.payout{padding:8px 0;border-bottom:1px solid #405b4a}.payout:last-child{border:0}.winner-cards .card{border:2px solid var(--gold);width:28px;height:37px}.quick{flex:1;font-size:13px;min-height:35px;padding:6px}.subtle{background:#2a3930;color:#b9d1be}.historyhand{padding:8px 0;border-bottom:1px solid #405b4a}.historyhand:last-child{border:0}.settingsgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.settingsgrid select{width:100%;padding:12px;background:#121e18;color:white;border:1px solid #52655b;border-radius:9px;font:inherit}.settingsgrid label{margin:0 0 4px}.disconnected #actionpanel{opacity:.65}.sending #actionpanel button{opacity:.65;pointer-events:none}.recovery{border-top:1px solid #48614f;padding-top:10px;margin-top:12px}.recovery strong{font-family:monospace;letter-spacing:2px;color:var(--gold);font-size:17px}.statuslabel{font-size:12px;color:var(--dim)}

/* V4: compact table and a stable, high-contrast status display. */
main{padding-top:10px}header{margin-bottom:8px}header small{letter-spacing:1px}
.turnbar{position:sticky;top:0;z-index:5;background:#192820;border:1px solid #55715e;border-radius:13px;padding:9px 12px;margin:0 0 8px;box-shadow:0 4px 10px #07150e60}
.turnbar.mine{background:#3d3420;border:2px solid var(--gold);padding:8px 11px}
.turnbar.wait{border-color:#876f4d}.turnbar.win{border-color:var(--green)}
.turntitle{font-size:17px;line-height:1.2;font-weight:850;color:#e8f4e8;overflow-wrap:anywhere}.mine .turntitle{color:var(--gold)}.win .turntitle{color:var(--green)}
.eventline{font-size:13px;color:#d1e2d4;min-height:18px;margin-top:3px;overflow-wrap:anywhere}
.event-in{animation:action-in .65s ease-out}.seat.lastactor:not(.active){border-color:#d0ac64}.seat.recent{animation:seat-action .6s ease-out}@keyframes seat-action{from{box-shadow:inset 0 0 0 2px #ffcb69bb}to{box-shadow:inset 0 0 0 0 transparent}}.event-line-strong{color:var(--gold);font-weight:800}
@keyframes action-in{0%{background:#ffcb6939;transform:translateY(2px)}100%{background:transparent;transform:none}}
@keyframes card-deal{from{opacity:.3;transform:translateY(-8px) scale(.96)}to{opacity:1;transform:none}}
.pot-bump{display:inline-block;animation:pot-bump .27s ease-out}@keyframes pot-bump{from{transform:scale(.96);opacity:.75}to{transform:none;opacity:1}}.dealt{animation:card-deal .23s ease-out both}.dealt:nth-child(2){animation-delay:40ms}.dealt:nth-child(3){animation-delay:80ms}
.table{padding:8px 6px;border-width:4px;border-radius:21px}.seats{gap:5px}.seat{min-height:86px;padding:5px 5px}.seat.active,.seat.winner{padding:4px}.seat.active{background:#285b3a;box-shadow:inset 0 0 0 1px #ffcb6955}.seat.active .seat-name{color:var(--gold)}
.seat.folded{opacity:.7}.seat-name{line-height:1.2}.seat .cards.mini{margin:4px 0}.seat .mini .card{width:23px;height:28px}.seat .mini .card span{font-size:11px}.seat .action{font-size:11px;line-height:1.2}
.turntag{display:inline-block;background:var(--gold);color:#33250b;font-size:9px;line-height:1.1;font-weight:900;padding:2px 4px;border-radius:4px;margin-right:3px}.turntag.paused{background:#37483c;color:#f1f2d4}
.table-center{padding:9px 1px 11px}.pot{font-size:26px;margin:2px 0 7px}.table-center .card{width:clamp(36px,12vw,57px);height:clamp(50px,15.8vw,77px)}
.privatehand{padding:9px 11px;margin:8px 0;display:flex;align-items:center;gap:9px;justify-content:space-between}.privatehand .cards{justify-content:flex-start;flex-shrink:0}.privatehand .card{width:clamp(35px,11vw,52px);height:clamp(49px,14vw,70px);font-size:21px}.privatehand .card span{font-size:17px}.privatehand .privinfo{min-width:0;flex:1}.privatehand .privstack{font-weight:850;font-size:18px;color:#edf7eb}.privatehand button{flex-shrink:0;min-width:82px;font-size:13px;padding:10px 9px}.privatehand .small{font-size:12px}
#actionpanel{padding:10px 12px;margin-top:8px}#actionpanel .controls{margin-top:5px}#actionpanel .controls button{min-height:48px}#actionpanel .raise input{font-size:16px}#actionpanel .quick{min-height:44px}
.soundbutton{min-height:44px}.refundnote{color:var(--dim);font-weight:500}
@media(max-width:360px){.turntitle{font-size:15px}.turnbar{padding:8px}.turnbar.mine{padding:7px}.seat-name,.stack{font-size:11px}.tag{font-size:9px}.seat .action{font-size:10px}.privatehand{gap:6px;padding:7px}.privatehand button{min-width:72px;padding:8px}}
@media(prefers-reduced-motion:reduce){.event-in,.dealt,.seat.recent,.pot-bump{animation:none!important}}

.view-switch{display:flex;justify-content:space-between;align-items:center;gap:6px;margin:0 0 8px}.view-switch a{color:#b9dfbd;text-decoration:none;font-size:12px;padding:10px 3px}.view-switch button{min-height:36px;padding:6px 9px;font-size:12px}.handheld .table .seats{display:none}.handheld .table{border-width:3px;padding:3px 7px;border-radius:17px}.handheld .table-center{padding:6px 0 7px}.handheld .table-center .card{height:clamp(40px,11vw,54px);width:clamp(29px,8.4vw,40px);font-size:18px}.handheld .table-center .card span{font-size:14px}.handheld .pot{font-size:22px;margin:2px 0 5px}.handheld #privatehand{padding:13px 10px}.handheld #privatehand .card{width:clamp(48px,16vw,71px);height:clamp(67px,21vw,96px);font-size:clamp(23px,7vw,32px)}.handheld #privatehand .card span{font-size:22px}.handheld .privatehand button{min-height:48px}.handheld .phase{letter-spacing:.7px}.shared-link{color:#c5e6ce;display:inline-block;margin-top:7px}.handheld .view-switch button{color:var(--green)}
/* V6: private hand when a shared screen is in use. */
.shared-mode .table,.shared-mode #viewtoggle,.shared-mode #tablelink{display:none!important}
#sharednote{display:none}.shared-mode #sharednote{display:block}
.shared-mode .privatehand{padding:18px 14px;flex-wrap:wrap;gap:12px}
.shared-mode .privatehand .cards{justify-content:center;flex:1 1 50%}
.shared-mode .privatehand .card{width:clamp(66px,22vw,98px);height:clamp(90px,29vw,132px);font-size:35px}
.shared-mode .privatehand .card span{font-size:28px}
.shared-mode .privatehand .privinfo{min-width:110px}.shared-mode .privstack{font-size:24px}
.shared-mode .privatehand button{flex:1 1 42%;min-height:48px}
#peekbutton{touch-action:none;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
#peekbutton:active{background:#4d6c51}
.privatehand{flex-wrap:wrap}.privatehand #peekbutton{flex:1 1 100%}
.shared-mode .privatehand #peekbutton{flex:1 1 42%}
#allinflash{pointer-events:none;display:none;position:fixed;z-index:20;top:17%;left:50%;transform:translateX(-50%);text-align:center;width:min(90vw,440px);padding:13px;border:1px solid #f6cd7d;border-radius:14px;background:#342a17f5;color:#ffdc91;font-size:24px;font-weight:900;box-shadow:0 8px 30px #0008}
#allinflash.flash{display:block;animation:allin-pop 1.3s ease both}#allinflash small{display:block;font-size:13px;color:#f0e1bb}
@keyframes allin-pop{0%{opacity:0;transform:translate(-50%,-8px) scale(.94)}12%,76%{opacity:1;transform:translate(-50%,0) scale(1)}100%{opacity:0;transform:translate(-50%,-6px)}}
.table{position:relative}#chipflight{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.flying-chip{position:absolute;left:var(--x,50%);top:var(--y,30%);font-size:23px;color:#ffcf71;filter:drop-shadow(0 2px 2px #0008);animation:chip-to-pot .55s ease-out both}
@keyframes chip-to-pot{0%{opacity:0;transform:scale(.8)}15%{opacity:1}85%{opacity:1}100%{opacity:0;left:50%;top:48%;transform:scale(.65)}}
.seat.recent .cards{transition:opacity .2s}.seat.folded.recent .cards{animation:fold-away .35s ease both}@keyframes fold-away{from{opacity:1;transform:translateY(0)}to{opacity:.4;transform:translateY(6px)}}
@media(prefers-reduced-motion:reduce){#allinflash.flash{display:none}.flying-chip,.seat.folded.recent .cards{animation:none!important}}
</style></head><body><main>
<header><div><small>LOCAL MULTIPLAYER</small><h1>TRAIN POKER</h1></div><div id="connection" class="badge off">Connecting…</div></header>
<div id="error" class="err hide" role="alert"></div><div id="allinflash" aria-hidden="true"></div>
<section id="join" class="panel"><div class="hero">Your train.<br>Your table.</div><p class="info">Six-seat Texas Hold'em. Play on the same Wi-Fi or hotspot, with no mobile data.</p><form id="joinform"><label for="name">Your name</label><input id="name" maxlength="20" required autocomplete="nickname" placeholder="Name at the table"><label for="code">Table code (leave empty if hosting first)</label><input id="code" maxlength="4" autocomplete="off" autocapitalize="characters" placeholder="ABCD"><button class="primary full" style="margin-top:14px" type="submit">Join table</button></form><details style="margin-top:16px"><summary>Recover an existing seat</summary><form id="recoverform"><label for="recovercode">Table code</label><input id="recovercode" maxlength="4" required><label for="recoverkey">Your saved recovery key</label><input id="recoverkey" maxlength="10" required><button class="full" style="margin-top:8px" type="submit">Recover seat</button></form></details><p class="small dim">Virtual chips only. No real-money payments.</p><a class="shared-link" href="/table">Open read-only shared table</a></section>
<section id="game" class="hide">
<div class="row between small" style="margin-bottom:8px"><span id="handlabel">Lobby</span><span class="dim" id="blindlabel">Blinds 10 / 20 · 6 seats</span></div>
<div class="view-switch"><a id="tablelink" href="/table" target="_blank" rel="noopener noreferrer">Open shared table ↗</a><span id="sharednote" class="small dim">Shared table · look at the center screen</span><button id="viewtoggle" class="subtle" type="button" aria-pressed="false">Handheld view</button></div>
<div id="turnbar" class="turnbar"><div id="turntitle" class="turntitle" role="status" aria-live="polite"></div><div id="eventline" class="eventline" aria-live="polite"></div></div>
<div class="table"><div id="top" class="seats"></div><div class="table-center"><div id="phase" class="phase">Waiting for players</div><div id="pot" class="pot">0</div><div id="board" class="cards"></div></div><div id="bottom" class="seats"></div><div id="chipflight" aria-hidden="true"></div></div>
<section id="privatehand" class="panel privatehand hide"><div id="privatecards" class="cards"></div><div class="privinfo"><div class="small dim">Your hand</div><div id="privstack" class="privstack"></div><div id="privstatus" class="small dim"></div></div><button id="cardtoggle" class="subtle" type="button" aria-pressed="false">Show cards</button><button id="peekbutton" class="subtle" type="button" aria-label="Hold to peek at your cards">Hold to peek</button></section>
<section id="actionpanel" class="panel"></section><section id="displaypanel" class="panel hide"><h3>Table display</h3><p id="displayinfo" class="small dim"></p><button id="displaytoggle" class="full subtle" type="button"></button><p class="small dim">Shared mode shows the board on an iPad or other browser at <strong>/table</strong>; phones show private hands only. It enables a LAN join-code QR on the public display. Switch back if the shared screen disconnects.</p></section>
<section class="panel hide" id="settingspanel"><details><summary>Table settings</summary><form id="settingsform" style="margin-top:14px"><div class="settingsgrid"><div style="grid-column:1/-1"><label for="mode">Poker mode</label><select id="mode"><option value="standard">Standard · official minimum raise</option><option value="casual">Casual · any positive raise (1+ chip)</option></select><p class="small dim">Mode is locked after the first hand. Casual raises reopen betting even at one chip.</p></div><div><label for="starting">Starting chips</label><input type="number" id="starting" min="100" max="100000" required></div><div><label for="smallblind">Small blind</label><input id="smallblind" type="number" min="1" required></div><div><label for="bigblind">Big blind</label><input id="bigblind" type="number" min="2" required></div><div><label for="increase">Double blinds every</label><select id="increase"><option value="0">Never</option><option value="10">10 hands</option><option value="20">20 hands</option></select></div><div><label for="timer">Turn timer</label><select id="timer"><option value="0">Off</option><option value="30">30 sec</option><option value="60">60 sec</option><option value="120">120 sec</option></select></div><div class="row"><input type="checkbox" id="rebuy" style="width:20px;min-width:20px"><label for="rebuy">Allow rebuys</label></div><div class="row"><input type="checkbox" id="latejoin" style="width:20px;min-width:20px"><label for="latejoin">Allow new players between hands</label></div></div><button type="submit" class="primary full" style="margin-top:12px">Save settings</button></form></details></section>
<section class="panel"><details id="invite"><summary>Invite friends · table details</summary><p class="small dim">Join the host's Wi-Fi or hotspot. Open the host address in Safari or Chrome and enter this code.</p><div id="tablecode" class="code"></div><div id="url" class="url"></div><p class="small dim">Place an iPad on the table and open the same address with /table added. No player seat required.</p><p class="small dim">If a page disconnects, reopen it in the same browser. Your seat is remembered.</p><div class="recovery"><div class="small dim">Your private recovery key (take a screenshot or save it privately)</div><strong id="recoverykey"></strong></div></details></section>
<section class="panel"><details><summary>Personal preferences</summary><p class="small dim">A quiet alert when it's your turn. Cards are covered at the start of every hand and when you leave this screen.</p><button id="soundtoggle" class="subtle full soundbutton" type="button" aria-pressed="false">Turn sound: off</button><button id="vibrationtoggle" class="subtle full soundbutton" type="button" aria-pressed="false" style="margin-top:8px">Turn vibration: off</button></details></section>
<section class="panel"><details><summary>Recent actions</summary><div id="history" class="log"></div></details></section>
<section class="panel"><details><summary>Chip ledger and previous sessions</summary><div id="ledger" class="info"></div><div id="adjustments" class="info"></div><div id="previous" class="info"></div></details></section>
<section class="panel"><details><summary>Session history</summary><div id="sessionhistory" class="log"></div></details></section>
<section class="panel"><details><summary>Fair play rules</summary><p class="small dim">Initial dealer is random. Registration closes when the first hand starts unless late joining was enabled. Leaving and returning preserve the original chip balance; kicked seats must be allowed back by the host. Rebuys are recorded and only allowed at zero chips if enabled. A player returning after missing hands posts a live big blind (counts toward their call). Disconnected players get up to 60 seconds to reconnect (the optional turn timer can be shorter); if enough players are disconnected, the hand pauses and is refunded after a three-minute pause. No host may fold another player's hand or kick during a hand. Balance corrections and kicks are visible; participating players acknowledge corrections before dealing. Host resets between hands are allowed; a mid-hand reset requires unanimous approval and returns all bets. Prior results are archived. Standard mode uses the last full raise; Casual mode allows any increase of one or more chips.</p></details></section>
</section>
</main><script>
const $=id=>document.getElementById(id);
function storageGet(){try{return localStorage.getItem('trainPokerToken')||''}catch{return ''}}
function storageSet(t){try{t?localStorage.setItem('trainPokerToken',t):localStorage.removeItem('trainPokerToken')}catch{}}
function getJoinNonce(){
 try{const old=localStorage.getItem('trainPokerJoinNonce');if(old&&/^[0-9a-f]{32}$/.test(old))return old}catch{}
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);
 const id=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');
 try{localStorage.setItem('trainPokerJoinNonce',id)}catch{}return id;
}
const joinNonce=getJoinNonce();
let token=storageGet(), state=null, busy=false, polling=false, online=false, raiseDraft=null,lastErrorTimer,lastControl='',lastSetting='';
let cardsHidden=true,catchingUp=true,animateEvent=false,animateBoard=false,lastEventKey='',lastBoardKey='',lastBoardCards=[],lastPrivateKey='',lastPot=null,soundOn=false,audio=null;
let peek=false, vibrationOn=false, flashTimer=null;
let handheld=false;try{handheld=localStorage.getItem('trainPokerHandheld')==='1'}catch{}
function syncView(){ const shared=!!state?.settings?.sharedTable;$('game').classList.toggle('shared-mode',shared);$('game').classList.toggle('handheld',handheld&&!shared);$('viewtoggle').textContent=handheld?'Full table view':'Handheld view';$('viewtoggle').setAttribute('aria-pressed',String(handheld));}
$('viewtoggle').onclick=()=>{if(state?.settings?.sharedTable)return;handheld=!handheld;try{localStorage.setItem('trainPokerHandheld',handheld?'1':'0')}catch{}syncView()};
syncView();
$('displaytoggle').onclick=()=>{if(state?.host)send('display',{enabled:!state.settings.sharedTable})};
try{const inviteCode=new URLSearchParams(location.search||'').get('code');if(inviteCode&&/^[a-f0-9]{4}$/i.test(inviteCode)){$('code').value=inviteCode.toUpperCase();$('recovercode').value=inviteCode.toUpperCase()}}catch{}
const suit={s:'♠',h:'♥',d:'♦',c:'♣'};
function esc(s){return String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));}
function card(c,animate=false){const effect=animate?' dealt':'';if(!c)return '<div class="card empty">·</div>';if(c==='XX')return '<div class="card back'+effect+'" aria-label="Face-down card">✦</div>';return '<div class="card '+('hd'.includes(c[1])?'red':'')+effect+'">'+(c[0]==='T'?'10':c[0])+'<span>'+suit[c[1]]+'</span></div>'}
function showError(message){$('error').textContent=message;$('error').classList.remove('hide');clearTimeout(lastErrorTimer);lastErrorTimer=setTimeout(()=>$('error').classList.add('hide'),7000)}
function conn(good){if(!good)catchingUp=true;online=good;$('connection').textContent=good?'LAN connected':'Reconnecting…';$('connection').classList.toggle('off',!good);$('game').classList.toggle('disconnected',!good);if(!good&&state?.me!=null)renderTurn(state)}
async function req(path, data){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),4000);try{const options=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,token})};const r=await fetch(path,{...options,signal:controller.signal,cache:'no-store'});const j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j}finally{clearTimeout(timer)}}
function accept(s){
 if(state&&s.me!==null&&state.me!==null&&s.revision<state.revision)return;
 const old=state,changedHand=!old||old.code!==s.code||old.session!==s.session||old.hand!==s.hand||old.me===null||s.me===null;
 const previousSelf=old?.me!=null?old.players[old.me]:null,newSelf=s.me!=null?s.players[s.me]:null;
 if(changedHand||(!previousSelf?.folded&&newSelf?.folded)||old?.settings?.sharedTable!==s.settings?.sharedTable){cardsHidden=true;peek=false;}
 if(changedHand||old.turn!==s.turn||old.legal?.minRaise!==s.legal?.minRaise)raiseDraft=null;
 const latest=s.actionEvents?.[s.actionEvents.length-1],previous=old?.actionEvents?.[old.actionEvents.length-1];
 animateEvent=!!(old&&old.me!==null&&!catchingUp&&!document.hidden&&latest&&(!previous||latest.id!==previous.id));
 animateBoard=!!(old&&old.me!==null&&!catchingUp&&!document.hidden);
 const nowMyTurn=!s.paused&&s.me!==null&&s.turn===s.me;
 const wasMyTurn=old&&old.me!==null&&!old.paused&&old.turn===old.me&&!changedHand;
 if(nowMyTurn&&!wasMyTurn&&old&&old.me!==null&&!catchingUp&&!document.hidden){if(!s.settings.sharedTable)playTurnSound();if(vibrationOn&&typeof navigator!=='undefined'&&navigator.vibrate)try{navigator.vibrate(35)}catch{}}
 state=s;render();if(animateEvent)animateAction(s,latest);animateEvent=false;animateBoard=false;catchingUp=!!document.hidden;
}
function setText(id,value){const el=$(id);if(el.textContent!==value)el.textContent=value}
function setHTML(id,value){const el=$(id);if(el.innerHTML!==value)el.innerHTML=value}
function displayCards(cards,own){return own&&cardsHidden&&!peek?cards.map(()=> 'XX'):cards}
function toggleCards(){if(!state||state.me===null||state.players[state.me].folded)return;peek=false;cardsHidden=!cardsHidden;render()}
$('cardtoggle').onclick=toggleCards;
function hidePeek(){if(peek){peek=false;render()}}
function beginPeek(){if(!state||state.me===null||state.players[state.me].folded||!state.players[state.me].cards.length)return;peek=true;render()}
const peekButton=$('peekbutton');
peekButton.onpointerdown=e=>{if(e.button!==0&&e.pointerType==='mouse')return;e.preventDefault();try{peekButton.setPointerCapture(e.pointerId)}catch{}beginPeek()};
peekButton.onpointerup=hidePeek;peekButton.onpointercancel=hidePeek;peekButton.onlostpointercapture=hidePeek;
peekButton.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();if(!e.repeat)beginPeek()}};
peekButton.onkeyup=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();hidePeek()}};
peekButton.onblur=hidePeek;
function coverCards(){peek=false;cardsHidden=true;render()}
window.addEventListener('blur',coverCards);
$('vibrationtoggle').onclick=()=>{if(typeof navigator==='undefined'||typeof navigator.vibrate!=='function'){showError('Turn vibration is unavailable on this phone. Visual alerts still work.');return}vibrationOn=!vibrationOn;if(vibrationOn)try{navigator.vibrate(35)}catch{}setText('vibrationtoggle','Turn vibration: '+(vibrationOn?'on':'off'));$('vibrationtoggle').setAttribute('aria-pressed',String(vibrationOn))};
function animateAction(s,e){
 if(!e)return;
 if(e.allIn||e.action==='All in'){
  const el=$('allinflash');clearTimeout(flashTimer);el.className='';el.innerHTML='ALL IN<small>'+esc(e.name)+(e.paid?' · '+e.paid+' chips':'')+'</small>';
  // Restart only for a new confirmed event, never for a state refresh.
  void el.offsetWidth;el.className='flash';flashTimer=setTimeout(()=>{el.className='';el.innerHTML=''},1350);
 }
 if(e.paid>0&&!s.settings.sharedTable){
  const seat=s.players.findIndex(p=>p.name===e.name),x=seat<0?50:17+33*(seat%3),y=seat<0?30:seat<3?20:80;
  $('chipflight').innerHTML='<span class="flying-chip" style="--x:'+x+'%;--y:'+y+'%">●</span>';
 }
}

function playTurnSound(){
 if(!soundOn||!audio||audio.state!=='running')return;
 try{const osc=audio.createOscillator(),gain=audio.createGain(),now=audio.currentTime;osc.type='sine';osc.frequency.setValueAtTime(660,now);osc.frequency.setValueAtTime(880,now+.09);gain.gain.setValueAtTime(.0001,now);gain.gain.exponentialRampToValueAtTime(.045,now+.025);gain.gain.exponentialRampToValueAtTime(.0001,now+.20);osc.connect(gain);gain.connect(audio.destination);osc.start(now);osc.stop(now+.21)}catch{}
}
async function toggleSound(){
 if(soundOn){soundOn=false}
 else{
  try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error('unsupported');audio=audio||new AC();await audio.resume();soundOn=audio.state==='running';if(!soundOn)throw Error('unsupported');playTurnSound()}catch{soundOn=false;showError('Turn sound is unavailable in this browser. Visual turn alerts still work.')}
 }
 setText('soundtoggle','Turn sound: '+(soundOn?'on':'off'));$('soundtoggle').setAttribute('aria-pressed',String(soundOn));
}
$('soundtoggle').onclick=toggleSound;
function eventText(event){
 if(!event)return '';
 const a=event.action,n=event.name;
 if(a==='Fold')return n+' folded';
 if(a==='Check')return n+' checked';
 if(a.startsWith('Call '))return n+' called '+a.slice(5);
 if(a.startsWith('Raise to '))return n+' raised to '+a.slice(9);
 if(a==='All in')return n+' went ALL IN'+(event.paid?' · '+event.paid+' chips added':'');
 return n+' · '+a;
}
function renderTurn(s){
 const myTurn=s.me!==null&&s.turn===s.me&&!s.paused,winning=s.phase==='done'&&!s.voided?s.result.filter(r=>r.amount>(r.refund||0)):[];
 let label='',kind='';
 if(!online){label='Reconnecting to the table…';kind='wait'}
 else if(s.phase==='lobby')label='Ready to deal';
 else if(s.paused){label='Paused · waiting for players';kind='wait'}
 else if(s.voided){label='Hand cancelled · bets returned';kind='wait'}
 else if(s.phase==='done'){
   kind='win';label=winning.length?'Winner'+(winning.length>1?'s: ':': ')+winning.map(r=>r.name).join(', '):'Hand complete';
 }else if(myTurn){kind='mine';label='YOUR TURN · '+(s.legal?.due?'Call '+s.legal.due+(s.legal.raiseAllowed?' / raise / fold':' / fold'):(s.legal?.raiseAllowed?'Check / bet':'Check'))}
 else if(s.turn!==null)label=s.players[s.turn].name+"'s turn";
 else label='Dealing…';
 $('turnbar').className='turnbar'+(kind?' '+kind:'');setText('turntitle',label);
 const e=s.actionEvents?.[s.actionEvents.length-1];
 let message=eventText(e);
 if(s.phase==='done'){
   if(s.voided)message='All committed chips refunded';
   else if(winning.length)message=winning.map(r=>r.name+' +'+(r.amount-(r.refund||0))+' · '+r.hand).join(' | ')+(e?' · Last: '+eventText(e):'');
 }else if(!message&&s.phase!=='lobby')message='Cards dealt · '+(s.players.find(p=>p.dealer)?.name||'')+' is dealer';
 else if(!message)message='Waiting for the host';
 const key=[s.session,s.hand,s.phase==='done'?'done':s.phase==='lobby'?'lobby':'play',e?.id||0,message].join('|');
 if(key!==lastEventKey){
  lastEventKey=key;
  $('eventline').innerHTML='<div class="'+(animateEvent?'event-in ':'')+(e?.action==='All in'?'event-line-strong':'')+'">'+esc(message)+'</div>';
 }
}
function renderPrivate(s){
 const p=s.players[s.me];$('privatehand').classList.toggle('hide',!p.cards.length);
 const key=s.code+'|'+s.session+'|'+s.hand,deal=animateBoard&&key!==lastPrivateKey;lastPrivateKey=key;
 setHTML('privatecards',displayCards(p.cards,true).map(c=>card(c,deal)).join(''));
 setText('privstack','● '+p.stack);setText('privstatus',p.folded?'Folded':p.sitting?'Sitting out':p.stack===0?'All in':p.bet?'Bet '+p.bet:cardsHidden&&!peek?'Cards covered':'Cards visible');
 setText('cardtoggle',cardsHidden?'Show cards':'Hide cards');
 $('cardtoggle').setAttribute('aria-pressed',String(!cardsHidden));$('cardtoggle').disabled=p.folded;$('peekbutton').disabled=p.folded;
}
function renderBoard(s){
 const key=s.session+'|'+s.hand+'|'+s.board.join(',');
 if(key===lastBoardKey)return;
 const old=lastBoardCards;lastBoardKey=key;lastBoardCards=s.board.slice();
 $('board').innerHTML=[0,1,2,3,4].map(i=>card(s.board[i],animateBoard&&!!s.board[i]&&s.board[i]!==old[i])).join('');
}
async function poll(){if(polling||busy)return;polling=true;const requestedToken=token;try{const s=await req('/state?token='+encodeURIComponent(token));if(requestedToken!==token)return;conn(true);if(token&&s.me===null){token='';storageSet('');state=null;showError(s.departedStatus==='kicked'?'You were kicked. The host must allow your return.':s.departedStatus==='left'?'You left the table. Join again to recover your saved chips.':'Your saved seat was not found. Join again or recover your seat.')}accept(s)}catch(e){conn(false)}finally{polling=false}}
async function send(kind,extra={}){if(busy)return;if(!online){showError('Reconnecting to the host. Please wait.');return}busy=true;$('game').classList.add('sending');try{const s=await req('/action',{kind,revision:state.revision,...extra});conn(true);raiseDraft=null;accept(s)}catch(e){showError(e.name==='AbortError'?'Connection interrupted. Checking the table before retrying.':e.message)}finally{busy=false;$('game').classList.remove('sending');poll()}}
async function login(path,data){if(busy)return;busy=true;try{const r=await req(path,data);token=r.token;storageSet(token);state=null;lastControl='';conn(true);accept(r.state);$('invite').open=true}catch(e){showError(e.name==='AbortError'?'Could not reach the host. Check the hotspot.':e.message)}finally{busy=false}}
$('joinform').onsubmit=ev=>{ev.preventDefault();login('/join',{name:$('name').value,code:$('code').value.trim().toUpperCase(),nonce:joinNonce})};
$('recoverform').onsubmit=ev=>{ev.preventDefault();login('/recover',{code:$('recovercode').value.trim(),recovery:$('recoverkey').value.trim()})};
function seat(p,i){if(!p)return '<div class="seat empty">Open seat</div>';let latest=state.actionEvents?.[state.actionEvents.length-1],lastActor=state.phase!=='done'&&latest?.name===p.name;let marks=(p.dealer?' D':'')+(p.host?' H':'')+(i===state.me?' YOU':'');let winner=state.phase==='done'&&state.result.some(r=>r.name===p.name&&r.amount>r.refund);let status=p.leaving?'Leaving after hand':p.sitting?'Sitting out':!p.online?'Away':p.missed?'Returning · posts BB':p.action||(lastActor?latest.action:'Ready');return '<div class="seat '+(p.turn?'active ':'')+(lastActor?'lastactor ':'')+(lastActor&&animateEvent?'recent ':'')+(i===state.me?'you ':'')+(p.folded?'folded ':'')+(winner?'winner':'')+'"><div class="seat-name">'+esc(p.name)+'<span class="tag">'+marks+'</span></div><div class="stack">● '+p.stack+(p.bet&&state.phase!=='done'?'<span class="bet"> · '+p.bet+'</span>':'')+'</div><div class="cards mini">'+displayCards(p.cards,i===state.me).map(c=>card(c)).join('')+'</div><div class="action">'+(p.turn?'<span class="turntag'+(state.paused?' paused':'')+'">'+(state.paused?'PAUSED':'TURN')+'</span>':'')+esc(winner?'Winner':status)+'</div></div>'}
function adjustStack(i){
 const p=state.players[i];if(!p)return;
 const value=prompt('Set new chip balance for '+p.name,p.stack);
 if(value===null)return;
 if(!/^\d+$/.test(value.trim())){showError('Enter a whole nonnegative number of chips.');return}
 const reason=prompt('Reason for correction (visible to everyone)','Table correction');
 if(reason===null||!reason.trim())return;
 if(confirm('Set '+p.name+' from '+p.stack+' to '+value+' chips? Everyone will need to acknowledge.'))send('adjust',{seat:i,stack:Number(value),reason:reason.trim()});
}
function setRaise(value){if(!state?.legal?.raiseAllowed)return;const l=state.legal;const amount=Math.min(l.maxRaise,Math.max(l.minRaise,value));$('raiseAmount').value=String(amount);raiseDraft=String(amount)}
function stepRaise(delta){const current=Number($('raiseAmount').value);setRaise((Number.isSafeInteger(current)?current:state.legal.minRaise)+delta)}
function submitRaise(){const l=state?.legal,value=Number($('raiseAmount').value);if(!l?.raiseAllowed||!Number.isSafeInteger(value)||value<l.minRaise||value>l.maxRaise){showError('Enter a whole chip amount between '+(l?.minRaise||0)+' and '+(l?.maxRaise||0)+'.');return}send('raise',{amount:value})}
function quickRaise(factor){if(!state?.legal?.raiseAllowed)return;const l=state.legal,p=state.players[state.me];const amount=Math.max(l.minRaise,Math.min(l.maxRaise,p.bet+l.due+Math.floor((state.pot+l.due)*factor)));$('raiseAmount').value=String(amount);raiseDraft=String(amount)}
function configure(e){e.preventDefault();send('settings',{settings:{start:Number($('starting').value),sb:Number($('smallblind').value),bb:Number($('bigblind').value),increase:Number($('increase').value),timer:Number($('timer').value),rebuy:$('rebuy').checked,mode:$('mode').value,latejoin:$('latejoin').checked}})}
$('settingsform').onsubmit=configure;
function render(){
const s=state;if(!s||s.me===null){$('join').classList.remove('hide');$('game').classList.add('hide');cardsHidden=true;for(const id of ['privatecards','top','bottom','actionpanel','board','eventline'])setHTML(id,'');lastControl='';peek=false;lastEventKey='';lastBoardKey='';lastBoardCards=[];lastPrivateKey='';lastPot=null;return}
$('join').classList.add('hide');$('game').classList.remove('hide');syncView();
$('displaypanel').classList.toggle('hide',!s.host);setText('displayinfo',s.settings.sharedTable?'Shared table mode is active':'Phone-only mode is active');setText('displaytoggle',s.settings.sharedTable?'Switch to phone-only mode':'Enable shared table mode');
$('handlabel').textContent='Session '+s.session+' · '+(s.hand?'Hand '+s.hand:'Lobby');
$('blindlabel').textContent=(s.settings.mode==='casual'?'Casual':'Standard')+' · Blinds '+s.sb+' / '+s.bb;
const seconds=s.deadline?Math.max(0,Math.ceil(s.deadline-s.now)):null;
$('phase').textContent=s.paused?'Paused · reconnecting players':(s.phase==='lobby'?'Waiting for players':s.phase==='done'?(s.voided?'Hand voided · bets returned':'Hand complete'):s.phase)+(seconds!==null?' · '+seconds+'s':'');
if(s.pot!==lastPot){$('pot').innerHTML='<span class="'+(animateEvent?'pot-bump':'')+'">● '+s.pot+'</span>';lastPot=s.pot;}
renderTurn(s);renderPrivate(s);
if(s.settings.sharedTable){setHTML('top','');setHTML('bottom','');setHTML('board','');setHTML('chipflight','');lastBoardKey='';lastBoardCards=[]}
else{renderBoard(s);let seats=Array.from({length:6},(_,i)=>seat(s.players[i],i));setHTML('top',seats.slice(0,3).join(''));setHTML('bottom',seats.slice(3).join(''))}
$('tablecode').textContent=s.code;$('recoverykey').textContent=s.recovery;
$('url').textContent=location.hostname==='localhost'||location.hostname==='127.0.0.1'?'Friends: use the hotspot gateway address (Router in Wi-Fi settings) + :'+(location.port||'8765'):location.origin;
$('history').innerHTML=s.logs.filter(x=>!s.settings.sharedTable||!(/^(Flop|Turn|River):/.test(x))).slice().reverse().map(x=>'<div>'+esc(x)+'</div>').join('');
$('sessionhistory').innerHTML=(s.history||[]).slice().reverse().map(h=>'<div class="historyhand"><strong>Hand '+h.hand+' · '+h.pot+' chips</strong><div>'+h.result.map(x=>esc(x.name)+' +'+x.amount).join(' · ')+'</div></div>').join('')||'<div class="small dim">No completed hands yet.</div>';
const boundary=s.phase==='lobby'||s.phase==='done';
const ledgerRow=x=>'<div class="row between small wrap" style="margin-top:8px;overflow-wrap:anywhere"><strong>'+esc(x.name)+'</strong><span>Stack '+x.stack+' · '+(x.bought===null||x.bought===undefined?'prior buy-in untracked':'Bought '+x.bought+(boundary||x.net!==undefined?' · Poker net '+((x.net??(x.stack-x.bought-(x.admin_delta||0)))>=0?'+':'')+(x.net??(x.stack-x.bought-(x.admin_delta||0))):''))+(x.admin_delta?' · Manual '+(x.admin_delta>0?'+':'')+x.admin_delta:'')+'</span></div>';
$('ledger').innerHTML='<p><strong>Current session</strong></p>'+[...s.players,...(s.retired||[])].map(ledgerRow).join('');
$('adjustments').innerHTML=(s.adjustments||[]).slice().reverse().map(a=>'<p class="small">'+esc(a.host)+' changed '+esc(a.name)+': '+a.before+' → '+a.after+' ('+esc(a.reason)+')</p>').join('');
$('previous').innerHTML=(s.previous||[]).slice().reverse().map(x=>'<hr style="border:0;border-top:1px solid #405b4a"><p><strong>Session '+x.session+' · '+x.hands+' hands</strong></p>'+x.players.map(ledgerRow).join('')+(x.adjustments||[]).map(a=>'<p class="small">'+esc(a.host)+' changed '+esc(a.name)+': '+a.before+' → '+a.after+' ('+esc(a.reason)+')</p>').join('')).join('');
$('settingspanel').classList.toggle('hide',!s.host||s.phase!=='lobby');
if(lastSetting!==JSON.stringify(s.settings)){lastSetting=JSON.stringify(s.settings);$('starting').value=s.settings.start;$('smallblind').value=s.settings.sb;$('bigblind').value=s.settings.bb;$('increase').value=s.settings.increase;$('timer').value=s.settings.timer;$('rebuy').checked=s.settings.rebuy;$('mode').value=s.settings.mode||'standard';$('latejoin').checked=!!s.settings.latejoin;}
const p=s.players[s.me];let html='';
if(s.phase==='lobby'||s.phase==='done'){
if(s.result.length)html='<h2>Hand result</h2>'+s.result.map(x=>'<div class="payout"><div class="row between result"><span>'+esc(x.name)+' · '+esc(s.voided?'Voided hand refunded':x.amount===x.refund?'Uncalled bet returned':x.hand)+'</span><span>+'+x.amount+'</span></div>'+(x.refund&&x.amount>x.refund?'<div class="small dim">Includes '+x.refund+' returned</div>':'')+(!s.settings.sharedTable&&x.cards.length?'<div class="cards mini winner-cards">'+x.cards.map(c=>card(cardsHidden&&x.name===p.name&&p.cards.includes(c)?'XX':c)).join('')+'</div>':'')+'</div>').join('')+'<hr style="border:0;border-top:1px solid #506758;margin:12px 0">';
else html='<h2>'+s.players.length+' of 6 players joined</h2><p class="small dim">Each player starts with '+s.settings.start.toLocaleString()+' virtual chips.</p>';
if(p.stack===0&&s.settings.rebuy)html+='<button class="full" onclick="send(\'rebuy\')">Rebuy '+s.settings.start+' chips</button>';
if(s.pending||!p.ack)html+='<p class="small" style="color:var(--gold)">Balances updated · '+s.pending+' participating player(s) must acknowledge before the next hand.</p>'+(!p.ack?'<button class="gold full" onclick="send(\'ack\')">Acknowledge updated balances</button>':'');
if(s.host)html+='<button class="primary full" style="margin-top:8px" '+(s.players.filter(x=>x.stack>0&&!x.sitting).length<2||s.pending?'disabled':'')+' onclick="send(\'start\')">'+(s.phase==='done'?'Deal next hand':'Start game')+'</button>';
else html+='<p class="small dim">Waiting for the host to deal.</p>';
html+='<button class="full subtle" style="margin-top:8px" onclick="send(\'sit\')">'+(p.sitting?(p.missed?'Return · post live BB':'Return to table'):'Sit out next hand')+'</button>';
html+='<button class="warn full" style="margin-top:8px" onclick="if(confirm(\'Leave the table? Your current chips are saved.\'))send(\'leave\')">Leave table</button>';
if(s.host){
let others=s.players.map((x,i)=>({x,i})).filter(a=>a.i!==s.me);
html+='<details style="margin-top:12px"><summary>Host controls · reset or manage seats</summary><p class="small dim">Reset archives the current standings and restores equal chips without removing players.</p><button class="warn full" onclick="if(confirm(\'Reset session? All chip balances will return to the starting stack. Players stay seated; previous standings are saved.\'))send(\'reset\')">Reset session</button>';
html+='<button class="full subtle" style="margin-top:8px" onclick="adjustStack('+s.me+')">Adjust own chips</button>';
if(others.length)html+=others.map(a=>'<div class="row between small wrap" style="margin-top:8px"><span>'+esc(a.x.name)+(a.x.online?'':' · Away')+'</span>'+(a.x.online?'<button onclick="if(confirm(\'Transfer host control?\'))send(\'transfer\',{seat:'+a.i+'})">Make host</button>':'')+((a.x.away&&!a.x.sitting)?'<button onclick="send(\'sit\',{seat:'+a.i+'})">Sit out</button>':'')+'<button onclick="adjustStack('+a.i+')">Adjust chips</button><button class="warn" onclick="if(confirm(\'Kick this player? Their chip balance will be preserved.\'))send(\'kick\',{seat:'+a.i+'})">Kick</button>'+'</div>').join('');
if(s.departed?.length)html+='<p class="small dim">Departed seats</p>'+s.departed.map((a,i)=>'<div class="row between small wrap"><span>'+esc(a.name)+' · '+a.stack+' chips · '+(a.kicked?'Kicked':'Can return')+'</span>'+(a.kicked?'<button onclick="send(\'unkick\',{seat:'+i+'})">Allow return</button>':'')+'</div>').join('');
html+='</details>';
}else if(s.hostAway)html+='<button class="full subtle" style="margin-top:8px" onclick="if(confirm(\'The host has been offline for 60 seconds. Take over hosting?\'))send(\'transfer\')">Take over hosting</button>';
}else{
html='';
if(s.legal){let l=s.legal;html+='<h2 style="color:var(--gold)">Your turn</h2><div class="controls"><button class="warn" onclick="send(\'fold\')">Fold</button><button class="primary" onclick="send(\''+(l.due?'call':'check')+'\')">'+(l.due?'Call '+l.due:'Check')+'</button><button class="gold" '+(!l.allin?'disabled':'')+' onclick="if(confirm(\'Go all in?\'))send(\'allin\')">All in</button></div>';
if(l.raiseAllowed&&l.maxRaise<l.fullMin)html+='<p class="small dim">Minimum full raise to '+l.fullMin+'. Your stack allows only a short all-in.</p>';else if(l.raiseAllowed){html+='<div class="row between small dim" style="margin-top:10px"><span>Raise to (total this round)</span><span>Min '+l.minRaise+'</span></div><div class="raise"><input id="raiseAmount" aria-label="Raise to amount" type="number" inputmode="numeric" min="'+l.minRaise+'" max="'+l.maxRaise+'" value="'+(raiseDraft===null?l.minRaise:esc(raiseDraft))+'" oninput="raiseDraft=this.value"><button onclick="submitRaise()">Raise</button></div><div class="row" style="margin-top:6px"><button class="quick" onclick="quickRaise(.5)">½ Pot</button><button class="quick" onclick="quickRaise(1)">Pot</button><button class="quick" onclick="setRaise(state.legal.maxRaise)">Max</button></div><div class="row" style="margin-top:6px"><button class="quick" onclick="stepRaise(-state.bb)">− '+s.bb+'</button><button class="quick" onclick="setRaise(state.legal.minRaise)">Min</button><button class="quick" onclick="stepRaise(state.bb)">+ '+s.bb+'</button></div>'}}
else html+='<div class="small dim" style="text-align:center">'+(s.paused?'Waiting for enough players to reconnect. Timers paused; all bets are returned if the pause lasts three minutes.':s.turn!==null?'Waiting for '+esc(s.players[s.turn].name)+'…':'Dealing…')+'</div>';
if(s.resetVote){
html+='<div class="panel" style="margin:12px 0 0"><h3>Reset requested · '+s.resetVote.yes+'/'+s.resetVote.total+' approved</h3><p class="small dim">All seated players must approve within 60 seconds. Bets are returned first.</p><div class="controls">'+(s.resetVote.mine?'':'<button class="primary" onclick="send(\'vote_reset\',{approve:true})">Approve reset</button>')+'<button class="warn" onclick="send(\'vote_reset\',{approve:false})">'+(s.host?'Cancel':'Keep playing')+'</button></div></div>';
}else if(s.host)html+='<button class="subtle full" style="margin-top:10px" onclick="if(confirm(\'Request a reset? Every seated player must approve before the hand is refunded.\'))send(\'reset\')">Request reset (unanimous)</button>';
html+='<button class="subtle full" style="margin-top:8px" onclick="if(state.players[state.me].leaving||confirm(\'Fold at your next turn and leave after the hand? An all-in hand will stay in play.\'))send(\'leave\')">'+(p.leaving?'Cancel leaving':'Leave after hand')+'</button>';
}
const box=$('actionpanel');if(html!==lastControl){if(document.activeElement?.id==='raiseAmount'&&s.legal?.raiseAllowed){return}const opened=box.querySelector('details')?.open;box.innerHTML=html;if(opened&&box.querySelector('details'))box.querySelector('details').open=true;lastControl=html;}
}
poll();setInterval(poll,700);
document.addEventListener('visibilitychange',()=>{if(document.hidden){catchingUp=true;coverCards()}else poll()});
window.addEventListener('pagehide',()=>{catchingUp=true;coverCards()});
</script></body></html>"""

TABLE_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#14241d"><title>Train Poker · Shared table</title>
<style>
:root{color-scheme:dark;--bg:#121e19;--green:#c4edb0;--gold:#f5d183;--ink:#f0f5eb;--dim:#a4bbac;--edge:#5d866b}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--bg);font:400 16px system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}main{max-width:1200px;margin:auto;min-height:100vh;min-height:100dvh;padding:clamp(7px,1.3vw,20px);display:flex;flex-direction:column;gap:9px}header{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}h1{font-size:clamp(16px,2.4vw,25px);letter-spacing:1px;margin:0;line-height:1.15}small{font-size:clamp(10px,1.4vw,14px);color:var(--dim)}.badge{font-weight:700;border-radius:99px;padding:5px 11px;background:#2e4232;color:var(--green);font-size:clamp(11px,1.4vw,14px)}.badge.off{color:var(--gold);background:#4a3b26}.header-right{display:flex;gap:8px;align-items:center}a{color:var(--dim);font-size:13px;text-decoration:none;padding:8px 5px}
.felt{flex:1;min-height:min(75vh,540px);border:5px solid #344b3e;border-radius:35px;box-shadow:inset 0 0 0 2px #679d78,inset 0 -14px 40px #092f21cc;background:radial-gradient(ellipse at 50% 30%,#23794f,#0b4a33 80%);display:flex;flex-direction:column;justify-content:space-between;gap:clamp(8px,1.8vh,18px);padding:clamp(10px,1.7vw,21px)}
.seats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(5px,1.2vw,14px)}.seat{border:1px solid #66957b;border-radius:14px;text-align:center;background:#123e2ee8;min-height:clamp(70px,13vh,126px);padding:clamp(6px,1.1vw,12px);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;position:relative;min-width:0;overflow:hidden}.seat.active{border:2px solid var(--gold);box-shadow:inset 0 0 0 2px #e1bb6940;background:#325a37}.seat.winner{border:2px solid #c3ed9e;background:#2d5834}.seat.folded{opacity:.65}.seat.empty{border-style:dashed;color:#95b7a3;background:#0e4e3755;box-shadow:none}.seat-name{width:100%;font-size:clamp(13px,2.4vw,23px);font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.seat.active .seat-name{color:var(--gold)}.stack{font-size:clamp(15px,2.4vw,26px);color:#f7dfa2;font-weight:800;font-variant-numeric:tabular-nums}.bet{font-size:.65em;color:#ccddd0;font-weight:600;white-space:nowrap}.seat-status{font-size:clamp(10px,1.4vw,14px);font-weight:700;color:#d3e8da;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;width:100%}.roles{display:flex;justify-content:center;gap:4px;flex-wrap:wrap}.role{font-size:clamp(9px,1.1vw,12px);color:#ccdfc9;border:1px solid #7f9f83;border-radius:5px;padding:1px 4px;font-weight:700}.role.turn{background:var(--gold);color:#30240d;border-color:var(--gold)}.role.win{color:var(--green);border-color:#c5eda1}.role.pause{color:#f5d183;border-color:#d9c07b}
.center{display:flex;flex-direction:column;align-items:center;justify-content:center;flex:1;gap:clamp(5px,1.2vh,12px);min-width:0;text-align:center}.phase{font-weight:700;letter-spacing:2px;text-transform:uppercase;color:#bce1c8;font-size:clamp(10px,1.7vw,16px)}.pot{color:var(--gold);font-size:clamp(29px,5.5vw,60px);line-height:1;letter-spacing:-1.5px;font-weight:900;font-variant-numeric:tabular-nums}.pot-label{font-size:clamp(10px,1.3vw,13px);color:#c5ddcc;letter-spacing:2px;font-weight:750}.cards{display:flex;justify-content:center;align-items:center;gap:clamp(4px,.8vw,10px);max-width:100%}.playing-card{border-radius:10px;background:#faf5e7;border:1px solid #fffbef;color:#1e2821;width:clamp(38px,min(11vw,15vh),112px);height:clamp(53px,min(15vw,21vh),152px);box-shadow:0 4px 8px #061c124c;display:flex;flex-direction:column;justify-content:center;align-items:center;font-size:clamp(22px,min(4.5vw,6vh),48px);font-weight:850;line-height:1.05;flex-shrink:0}.playing-card.red{color:#bf3939}.playing-card span{font-size:.8em}.playing-card.empty{background:#0c3d2c72;color:#aad3b6;border:1.5px dashed #81ab8b;box-shadow:none}.playing-card.dealt{animation:deal .28s ease-out both}.playing-card.dealt:nth-child(2){animation-delay:40ms}.playing-card.dealt:nth-child(3){animation-delay:80ms}.playing-card.dealt:nth-child(4){animation-delay:120ms}.playing-card.dealt:nth-child(5){animation-delay:160ms}
.showcards{gap:4px;margin-top:3px}.showcards .playing-card{width:clamp(20px,4vw,38px);height:clamp(28px,5.4vw,52px);font-size:clamp(12px,1.9vw,22px);border-radius:5px}
.banner{min-width:min(82%,430px);max-width:95%;padding:8px 12px;background:#132d22e8;border-radius:11px;border:1px solid #7da789;text-align:center}.turn-title{font-size:clamp(16px,2.7vw,29px);font-weight:900;line-height:1.15;overflow-wrap:anywhere}.turn-title.active{color:var(--gold)}.turn-title.win{color:var(--green)}.turn-title.paused{color:#f1d49b}.event{min-height:1.4em;color:#cee5d4;font-size:clamp(12px,1.8vw,18px);margin-top:4px;overflow-wrap:anywhere}.new-action{animation:action .65s ease-out}.recent{animation:seatflash .6s ease-out}.fade .felt{opacity:.65}.fade #turn-title{color:var(--gold)}
.payouts{display:flex;flex-wrap:wrap;justify-content:center;gap:4px 12px;color:#dcf4d3;font-size:clamp(11px,1.6vw,16px);font-weight:650}.payouts div{overflow-wrap:anywhere}.refund{color:#c0d5c7;font-weight:400}.footer{display:flex;justify-content:space-between;align-items:center;gap:8px;color:#8eac9a;font-size:clamp(10px,1.3vw,13px)}
@keyframes deal{from{opacity:.25;transform:translateY(-9px) scale(.95)}to{opacity:1;transform:none}}@keyframes action{from{background:#f2d1854a;transform:translateY(2px)}to{background:transparent;transform:none}}@keyframes seatflash{from{box-shadow:inset 0 0 0 3px #f7de9f}to{box-shadow:inset 0 0 0 0 transparent}}
@media(max-width:520px){.felt{border-radius:23px;padding:8px;gap:10px}.seat{border-radius:9px;padding:5px 3px}.footer{flex-direction:column;align-items:flex-start}.seat-name{font-size:13px}.bet{display:block}.pot-label{letter-spacing:1.4px}}@media(prefers-reduced-motion:reduce){.playing-card.dealt,.new-action,.recent{animation:none!important}}
/* The shared display intentionally stays focused on the public state. Motion
   decorates already-confirmed events and never gates an engine action. */
.header-right{flex-wrap:wrap;justify-content:flex-end}.table-btn{font:inherit;font-size:clamp(12px,1.3vw,15px);line-height:1.2;background:#263d31;color:#e6f1df;border:1px solid #6b8f74;border-radius:8px;padding:8px 12px;min-height:38px;cursor:pointer}.table-btn:focus-visible{outline:2px solid var(--gold);outline-offset:2px}.table-btn[aria-pressed=true]{background:var(--green);color:#203426;border-color:var(--green)}
.felt{position:relative}.seat.active{outline:1px solid #f5d18366;outline-offset:2px}.seat.allin{border-color:#eaae61}.seat.allin .seat-status{color:#ffc47c}.seat .backs{display:flex;gap:4px;margin-top:2px}.back{width:clamp(19px,3.3vw,32px);height:clamp(26px,4.45vw,44px);border:1.5px solid #b7d2c8;border-radius:5px;background:repeating-linear-gradient(44deg,#193944 0 6px,#365d64 6px 10px);box-shadow:0 2px 3px #0005}.seat.folded .back{opacity:.6;transform:rotate(-8deg)}.seat.folded .back:nth-child(2){transform:rotate(7deg)}.seat.recent{animation:seatflash .65s ease-out}.seat.checked .seat-status{animation:checkPulse .5s ease-out}.seat.folding .backs{animation:foldMove .3s ease-out both}.seat.dealing .backs{animation:deal .32s ease-out both}.seat.reveal .showcards .playing-card{animation:showdownReveal .38s ease-out both;animation-delay:var(--reveal-delay,0ms)}.seat.reveal .showcards .playing-card:nth-child(2){animation-delay:calc(var(--reveal-delay,0ms) + 80ms)}
.chip-flight{position:fixed;z-index:5;pointer-events:none;display:block;left:var(--x);top:var(--y);width:22px;height:22px;border-radius:50%;background:#e4b653;border:3px dashed #fff3ca;box-shadow:0 2px 4px #0007;transform:translate(-50%,-50%);animation:chipFly .45s cubic-bezier(.18,.72,.22,1) both;animation-delay:var(--chip-delay,0ms)}.chip-flight::after{content:'';display:block;border:1px solid #a06b22;border-radius:50%;width:100%;height:100%}
.allin-splash{pointer-events:none;position:absolute;z-index:3;top:35%;left:50%;width:max-content;max-width:90%;transform:translate(-50%,-50%);text-align:center;opacity:0;visibility:hidden}.allin-splash.show{animation:allInSplash 1.05s ease-out both;visibility:visible}.allin-splash strong{display:block;color:#251c12;background:#f5d183;border:2px solid #ffe5a1;border-radius:10px;box-shadow:0 8px 20px #0928179c;font-weight:950;letter-spacing:.16em;font-size:clamp(24px,4vw,48px);padding:.2em .55em}.allin-splash span{display:inline-block;color:#ffe2a1;background:#153c28;border:1px solid #c99f5f;border-radius:6px;padding:3px 10px;font-weight:800;font-size:clamp(12px,1.8vw,18px)}
.pot.fresh-pot{animation:potPulse .38s ease-out}.payouts.paid{animation:deal .4s ease-out}.payouts .gain{color:#d8f9bd;font-size:1.1em;font-weight:900}.payouts .result-hand{font-weight:500}
.invite-panel[hidden]{display:none}.invite-panel{position:fixed;inset:0;z-index:10;display:flex;align-items:center;justify-content:center;padding:16px;background:#0b1b17ba}.invite-card{max-width:min(100%,400px);width:100%;background:#1d3528;border-radius:18px;border:1px solid #739880;padding:20px;box-shadow:0 15px 80px #0008;text-align:center}.invite-card h2{margin:0 0 5px;font-size:23px}.invite-card p{color:#d2e3d5;font-size:15px;margin:9px 0}.invite-card img{display:block;width:min(240px,65vw);height:auto;margin:12px auto;border-radius:4px;background:white}.invite-card img[hidden]{display:none}.join-url{overflow-wrap:anywhere;font:600 13px system-ui;user-select:text;color:#e6edda}.invite-card .table-btn{width:100%;margin-top:12px}
@keyframes chipFly{0%{opacity:0;transform:translate(-50%,-50%) scale(.7)}16%{opacity:1}80%{opacity:1}100%{opacity:0;transform:translate(calc(-50% + var(--dx)),calc(-50% + var(--dy))) scale(.65)}}@keyframes allInSplash{0%{opacity:0;transform:translate(-50%,-43%) scale(.93)}12%,75%{opacity:1;transform:translate(-50%,-50%) scale(1)}100%{opacity:0;transform:translate(-50%,-57%) scale(.98)}}@keyframes checkPulse{0%{color:#fff;transform:scale(1.07)}100%{color:inherit;transform:none}}@keyframes foldMove{from{opacity:1;transform:none}to{opacity:.5;transform:translateY(4px)}}@keyframes showdownReveal{from{opacity:0;transform:scaleX(.12)}to{opacity:1;transform:scaleX(1)}}@keyframes potPulse{from{transform:scale(1.06);color:#fff0c6}to{transform:none;color:var(--gold)}}
@media (orientation:landscape) and (max-height:680px){main{gap:5px}.felt{min-height:0;gap:5px;padding:9px}.seat{min-height:0;padding:4px 6px;gap:1px}.seat-name{font-size:clamp(14px,2vw,20px)}.stack{font-size:clamp(15px,2.1vw,22px)}.seat-status{font-size:11px}.back{width:18px;height:24px}.showcards .playing-card{width:22px;height:30px;font-size:13px}.center{gap:4px}.pot{font-size:clamp(28px,4vw,43px)}.banner{padding:4px 9px}.turn-title{font-size:clamp(16px,2.4vw,26px)}.event{margin-top:2px}.playing-card{height:clamp(52px,15vh,90px);width:clamp(38px,11vh,65px);font-size:clamp(22px,5.6vh,38px)}}
@media(prefers-reduced-motion:reduce){*,*::after{animation-duration:0.001ms!important;animation-delay:0ms!important;scroll-behavior:auto!important}.chip-flight,.allin-splash{display:none!important}}
</style></head><body><main id="main">
<header><div><h1>TRAIN POKER · TABLE</h1><small id="hand">Connecting to the game</small></div><div class="header-right"><span id="connection" class="badge off">Connecting…</span><button id="soundtoggle" class="table-btn" type="button" aria-pressed="false">Sound off</button><button id="invitetoggle" class="table-btn" type="button" aria-expanded="false" aria-controls="invitepanel">Show invite</button><a href="/">Player view</a></div></header>
<div class="felt"><div id="allinsplash" class="allin-splash" aria-hidden="true"><strong>ALL IN</strong><span id="allinplayer"></span></div><div class="seats" id="top"></div>
<div class="center">
<div id="phase" class="phase">Waiting for players</div>
<div class="pot-label">TOTAL POT</div><div id="pot" class="pot">● 0</div>
<div id="board" class="cards" aria-label="Community cards"></div>
<div class="banner"><div id="turn-title" role="status" aria-live="polite" class="turn-title">Connecting…</div><div id="event" class="event" aria-live="polite"></div></div>
<div id="payouts" class="payouts"></div>
</div><div class="seats" id="bottom"></div></div>
<div class="footer"><span>Shared table · read-only · no player seat</span><span>Bet and view private cards on your phone</span></div>
</main>
<section id="invitepanel" class="invite-panel" role="dialog" aria-modal="true" aria-labelledby="invitetitle" hidden>
 <div class="invite-card"><h2 id="invitetitle">Join this table</h2><p id="invitehint">Connect to the host's Wi-Fi hotspot, then scan this code.</p><img id="inviteqr" alt="Scan to join the local poker table" hidden><div id="inviteurl" class="join-url"></div><button id="inviteclose" class="table-btn" type="button">Close</button></div>
</section>
<script>
const $=id=>document.getElementById(id),last=a=>a?.[a.length-1],suits={s:'♠',h:'♥',d:'♦',c:'♣'};
let snapshot=null,busy=false,connected=false,caughtUp=false,lastBoard='',lastEvent='',lastSeatMarkup='',lastPayouts='',lastMotionId=0,soundOn=false,audio=null,inviteRequest=0,inviteOpen=false,inviteTimer=null;
const realDOM=typeof document.createElement==='function',hasWindow=typeof window!=='undefined';
const reduced=()=>hasWindow&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const allIn=e=>!!(e&&(e.allIn||e.action==='All in'));
function animateClass(el,cl,duration){if(!realDOM||reduced()||!el)return;el.classList.remove(cl);void el.offsetWidth;el.classList.add(cl);setTimeout(()=>el.classList.remove(cl),duration)}
function seatNode(i){return $('table-seat-'+i)}
function stillHand(session,hand){return connected&&!document.hidden&&snapshot&&snapshot.session===session&&snapshot.hand===hand}
function chipFlight(from,to,delay=0,s= snapshot){if(!realDOM||reduced()||!from||!to||!s)return;const a=from.getBoundingClientRect(),b=to.getBoundingClientRect(),x=a.left+a.width/2,y=a.top+a.height/2,dx=b.left+b.width/2-x,dy=b.top+b.height/2-y;
 const chip=document.createElement('i');chip.className='chip-flight';chip.setAttribute('aria-hidden','true');for(const [k,v] of Object.entries({x:x+'px',y:y+'px',dx:dx+'px',dy:dy+'px','chip-delay':delay+'ms'}))chip.style.setProperty('--'+k,v);document.body.appendChild(chip);setTimeout(()=>chip.remove(),delay+480)}
function playSound(type){if(!soundOn||!audio||audio.state!=='running'||document.hidden)return;try{const notes=type==='win'?[392,523,659]:type==='allin'?[294,392]:type==='chip'?[620,250]:type==='card'?[490]:[375];const t=audio.currentTime;notes.forEach((hz,i)=>{const o=audio.createOscillator(),g=audio.createGain(),start=t+i*.065;o.type='sine';o.frequency.value=hz;g.gain.setValueAtTime(.0001,start);g.gain.exponentialRampToValueAtTime(.065,start+.012);g.gain.exponentialRampToValueAtTime(.0001,start+.095);o.connect(g);g.connect(audio.destination);o.start(start);o.stop(start+.1)})}catch{}}
async function toggleSound(){if(soundOn){soundOn=false;try{await audio?.suspend()}catch{}}else{try{const AC=hasWindow&&(window.AudioContext||window.webkitAudioContext);if(!AC)throw Error();audio=audio||new AC();await audio.resume();soundOn=audio.state==='running';if(soundOn)playSound('card')}catch{soundOn=false}}
 text('soundtoggle',soundOn?'Sound on':'Sound off');if(realDOM)$('soundtoggle').setAttribute('aria-pressed',String(soundOn))}
function closeInvite(){inviteRequest++;inviteOpen=false;clearTimeout(inviteTimer);$('invitepanel').hidden=true;$('inviteqr').hidden=true;$('inviteqr').removeAttribute?.('src');text('invitetoggle','Show invite');$('invitetoggle').setAttribute?.('aria-expanded','false');$('invitetoggle').focus?.()}
async function showInvite(){if(inviteOpen){closeInvite();return}inviteOpen=true;const req=++inviteRequest;$('invitepanel').hidden=false;$('inviteqr').hidden=true;text('inviteurl','');text('invitehint','Loading local invite…');text('invitetoggle','Hide invite');$('invitetoggle').setAttribute?.('aria-expanded','true');$('inviteclose').focus?.();
 if(snapshot&&snapshot.sharedTable===false){text('invitehint','Ask the host to enable Shared table mode, then try again.');return}
 const ac=new AbortController();inviteTimer=setTimeout(()=>ac.abort(),3500);
 try{const r=await fetch('/invite',{cache:'no-store',credentials:'omit',signal:ac.signal});const data=await r.json();if(req!==inviteRequest)return;if(!r.ok||!data.joinUrl)throw Error(data.error||'Invite unavailable. Ask the host to enable Shared table mode.');text('invitehint',"Connect to the host's hotspot, then scan with your phone camera.");text('inviteurl',data.joinUrl);const qr=$('inviteqr');qr.onload=()=>{if(req===inviteRequest)qr.hidden=false};qr.onerror=()=>{if(req===inviteRequest)text('invitehint','QR unavailable. Open the local address below in your phone browser.')};qr.src='/invite.svg?rev='+encodeURIComponent(snapshot?.revision||0)}
 catch(e){if(req===inviteRequest)text('invitehint',e.name==='AbortError'?'Connection lost. Reopen the invite to try again.':e.message||'Invite unavailable. Ask the host to enable Shared table mode.')}finally{if(req===inviteRequest)clearTimeout(inviteTimer)}
}
$('soundtoggle').onclick=toggleSound;$('invitetoggle').onclick=showInvite;$('inviteclose').onclick=closeInvite;
if(realDOM){$('invitepanel').onclick=e=>{if(e.target===$('invitepanel'))closeInvite()};document.addEventListener('keydown',e=>{if(e.key==='Escape'&&inviteOpen)closeInvite()})}

function esc(s){return String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));}
function card(c,animate=false){if(!c)return '<div class="playing-card empty" aria-label="Undealt card">·</div>';if(!/^[2-9TJQKA][shdc]$/.test(c))return '<div class="playing-card empty">·</div>';return '<div class="playing-card '+('hd'.includes(c[1])?'red ':'')+(animate?'dealt':'')+'">'+(c[0]==='T'?'10':c[0])+'<span>'+suits[c[1]]+'</span></div>'}
function eventText(e){if(!e)return '';const a=e.action,n=e.name;if(allIn(e))return n+' went ALL IN'+(e.paid?' · '+e.paid+' chips added':'');if(a==='Fold')return n+' folded';if(a==='Check')return n+' checked';if(a.startsWith('Call '))return n+' called '+a.slice(5);if(a.startsWith('Raise to '))return n+' raised to '+a.slice(9);return n+' · '+a}
function text(id,v){if($(id).textContent!==String(v))$(id).textContent=String(v)}
function seat(p,i,s){if(!p)return '<div id="table-seat-'+i+'" class="seat empty">Open seat</div>';const winner=s.phase==='done'&&!s.voided&&s.result.some(r=>r.name===p.name&&r.amount>r.refund),latest=last(s.actionEvents),isActor=latest&&latest.name===p.name,active=s.turn===i&&!s.paused,roles=(p.dealer?'<span class="role">D</span>':'')+(p.blind?'<span class="role">'+esc(p.blind)+'</span>':'')+(s.turn===i?(s.paused?'<span class="role pause">PAUSED</span>':'<span class="role turn">TURN</span>'):'')+(winner?'<span class="role win">WINNER</span>':'');
 const isAllin=p.inhand&&!p.folded&&p.stack===0&&s.phase!=='done';const status=p.folded?'FOLDED':p.sitting?'SITTING OUT':isAllin?'ALL IN':!p.online?'AWAY':winner?'Won':p.action||(isActor?latest.action:'Ready');
 return '<div id="table-seat-'+i+'" class="seat '+(active?'active ':'')+(winner?'winner ':'')+(p.folded?'folded ':'')+(isAllin?'allin':'')+'"><div class="seat-name">'+esc(p.name)+'</div><div class="stack">● '+p.stack+(p.bet&&s.phase!=='done'?'<span class="bet"> · Bet '+p.bet+'</span>':'')+'</div><div class="roles">'+roles+'</div><div class="seat-status">'+esc(status)+'</div>'+(p.shownCards.length?'<div class="cards showcards">'+p.shownCards.map(c=>card(c)).join('')+'</div>':p.inhand&&s.phase!=='done'&&s.phase!=='lobby'?'<div class="backs" aria-label="Two face-down cards"><i class="back"></i><i class="back"></i></div>':'')+'</div>'}
function render(s,fresh){const old=snapshot,latest=last(s.actionEvents),newHand=!!(old&&(old.session!==s.session||old.hand!==s.hand)),sameSession=!!(old&&old.session===s.session);
 if(!sameSession)lastMotionId=0;const animate=!!(fresh&&latest&&latest.id>lastMotionId&&latest.hand===s.hand&&latest.session===s.session);if(latest)lastMotionId=Math.max(lastMotionId,latest.id);const winners=s.result.filter(r=>r.amount>r.refund),settled=!!(fresh&&old&&!newHand&&old.phase!=='done'&&s.phase==='done'&&!s.voided),boardChanged=!!(fresh&&s.board.length>0&&(newHand||s.board.length>(old?.board.length||0)));
 text('hand','Session '+s.session+' · '+(s.hand?'Hand '+s.hand:'Lobby')+' · '+(s.mode==='casual'?'Casual':'Standard')+' · Blinds '+s.sb+' / '+s.bb);
 text('phase',s.phase==='lobby'?'Waiting for players':s.voided?'Hand voided':s.paused?'Paused · Reconnecting':s.phase==='done'?(s.players.some(p=>p.shownCards.length)?'Showdown':'Hand complete'):s.phase==='preflop'?'Pre-flop':s.phase);text('pot','● '+s.pot);
 let title='Ready to deal',kind='';
 if(s.paused){title='Paused · waiting for players';kind='paused'}else if(s.voided){title='Hand cancelled · bets returned';kind='paused'}else if(s.phase==='done'){title=winners.length?'Winner'+(winners.length>1?'s: ':': ')+winners.map(r=>r.name).join(', '):'Hand complete';kind='win'}else if(s.turn!==null){title=s.players[s.turn].name+"'s turn";kind='active'}else if(s.phase!=='lobby'){title='Dealing…'}
 text('turn-title',title);$('turn-title').className='turn-title '+kind;
 const msg=latest?eventText(latest):s.phase==='lobby'?'Waiting for the host':(s.players.find(p=>p.dealer)?.name||'Host')+' is dealer';
 const ek=[s.session,s.hand,latest?.id||0,msg].join('|');if(ek!==lastEvent){lastEvent=ek;$('event').innerHTML='<div class="'+(animate?'new-action':'')+'">'+esc(msg)+'</div>'}
 const bk=[s.session,s.hand,...s.board].join('|');if(bk!==lastBoard){lastBoard=bk;$('board').innerHTML=Array.from({length:5},(_,i)=>card(s.board[i],fresh&&s.board[i]&&s.board[i]!==old?.board[i])).join('')}
 const seats=Array.from({length:6},(_,i)=>seat(s.players[i],i,s)),mk=seats.join('');if(mk!==lastSeatMarkup){lastSeatMarkup=mk;$('top').innerHTML=seats.slice(0,3).join('');$('bottom').innerHTML=seats.slice(3).join('')}
 const payouts=s.phase==='done'?s.result.map(r=>'<div>'+esc(r.name)+' · '+(r.amount>r.refund?'<span class="gain">+'+(r.amount-r.refund)+'</span> <span class="result-hand">· '+esc(r.hand)+'</span>':'')+(r.refund?' <span class="refund">'+r.refund+' returned</span>':'')+'</div>').join(''):'';
 if(lastPayouts!==payouts){lastPayouts=payouts;$('payouts').innerHTML=payouts}
 snapshot=s;
 if(inviteOpen&&s.sharedTable===false){$('inviteqr').hidden=true;text('inviteurl','');text('invitehint','Ask the host to enable Shared table mode, then try again.');inviteRequest++}
 if(fresh&&newHand&&s.phase!=='lobby')s.players.forEach((p,i)=>{if(p.inhand)animateClass(seatNode(i),'dealing',400)});
 if(animate){const i=s.players.findIndex(p=>p.name===latest.name),el=i>=0?seatNode(i):null;animateClass(el,'recent',660);if(latest.action==='Check')animateClass(el,'checked',510);if(latest.action==='Fold')animateClass(el,'folding',310);
  if(latest.paid>0){chipFlight(el,$('pot'),0,s);chipFlight(el,$('pot'),65,s);animateClass($('pot'),'fresh-pot',400)}
  if(allIn(latest)){text('allinplayer',latest.name);animateClass($('allinsplash'),'show',1090)}
  if(!settled)playSound(allIn(latest)?'allin':latest.paid>0?'chip':boardChanged?'card':'check')
 }else if(boardChanged&&!settled)playSound('card');
 if(settled){let n=0;s.players.forEach((p,i)=>{if(p.shownCards.length&&realDOM&&!reduced()){const el=seatNode(i);el.style.setProperty('--reveal-delay',(n++*110)+'ms');animateClass(el,'reveal',n*110+550)}});
  const session=s.session,hand=s.hand,wait=n?Math.min(1000,430+n*110):180;setTimeout(()=>{if(!stillHand(session,hand))return;for(const w of winners){const i=snapshot.players.findIndex(p=>p.name===w.name);if(i>=0){chipFlight($('pot'),seatNode(i),0,snapshot);chipFlight($('pot'),seatNode(i),65,snapshot)}}animateClass($('payouts'),'paid',420);playSound('win')},wait);
 }

}
async function poll(){if(busy)return;busy=true;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),3000);try{const r=await fetch('/table/state',{signal:controller.signal,cache:'no-store',credentials:'omit'});if(!r.ok)throw Error('unavailable');const s=await r.json();const fresh=!!(connected&&caughtUp&&!document.hidden&&snapshot&&snapshot.session===s.session);connected=true;caughtUp=!document.hidden;text('connection','LAN connected');$('connection').className='badge';$('main').classList.remove('fade');render(s,fresh)}catch{connected=false;caughtUp=false;text('connection','Reconnecting…');$('connection').className='badge off';$('main').classList.add('fade');text('turn-title','Connection lost · awaiting live state')}finally{clearTimeout(timeout);busy=false}}
document.addEventListener('visibilitychange',()=>{caughtUp=false;if(document.hidden){if(inviteOpen)closeInvite()}else poll()});poll();setInterval(poll,500);
</script></body></html>
"""

TABLE=Table()
STATEFILE=None
def save():
    if STATEFILE:
        tmp=STATEFILE.with_suffix('.tmp')
        payload=json.dumps(TABLE.__dict__,separators=(',',':'))
        with open(tmp,'w',encoding='utf-8') as f:
            f.write(payload);f.flush();os.fsync(f.fileno())
        try:os.chmod(tmp,0o600)
        except OSError:pass
        tmp.replace(STATEFILE)

def jsonbody(data):
    return json.dumps(data,ensure_ascii=True,separators=(',',':')).encode('utf-8')

class LANServer(ThreadingHTTPServer):
    request_queue_size=32
    daemon_threads=True

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()
    def log_message(self,*args):pass
    def sendbody(self,status,body,mime):
        try:
            self.send_response(status)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.end_headers()
            self.wfile.write(body)
        except OSError:pass
    def js(self,data,status=200):
        self.sendbody(status,jsonbody(data),'application/json; charset=utf-8')
    def do_GET(self):
        path=urlparse(self.path)
        if path.path=='/':self.sendbody(200,HTML.encode(),'text/html; charset=utf-8')
        elif path.path=='/table':self.sendbody(200,TABLE_HTML.encode(),'text/html; charset=utf-8')
        elif path.path=='/table/state':
            with LOCK:body=jsonbody(TABLE.table_snapshot())
            self.sendbody(200,body,'application/json; charset=utf-8')
        elif path.path in ('/invite','/invite.svg'):
            with LOCK:
                if not TABLE.settings.get('sharedTable',False) or not TABLE.players:
                    self.js({'error':'Ask the host to enable shared table mode after joining.'},403);return
                code=TABLE.code
            try:
                url=join_url_from_host(self.headers.get('Host',''),code)
                if (urlparse(url).port or 80)!=self.server.server_port:raise ValueError('Use the host IPv4 address and correct game port.')
                if path.path=='/invite':self.js(dict(joinUrl=url,qrUrl='/invite.svg'))
                else:self.sendbody(200,qr_svg(url).encode(),'image/svg+xml; charset=utf-8')
            except ValueError as e:self.js({'error':str(e)},400)
        elif path.path=='/state':
            token=parse_qs(path.query).get('token',[''])[0]
            with LOCK:
                if token and any(p['token']==token for p in TABLE.players):SEEN[token]=time.time()
                body=jsonbody(TABLE.snapshot(token))
            self.sendbody(200,body,'application/json; charset=utf-8')
        else:self.sendbody(404,b'Not found','text/plain')
    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<=0 or size>4096:raise ValueError('Invalid request.')
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):raise ValueError('Invalid request.')
            with LOCK:
                old=copy.deepcopy(TABLE.__dict__)
                try:
                    response=self.perform(data)
                    if TABLE.dirty!=old['dirty']:save()
                    body=jsonbody(response)
                except Exception:
                    TABLE.__dict__.clear();TABLE.__dict__.update(old)
                    raise
            self.sendbody(200,body,'application/json; charset=utf-8')
        except (ValueError,TypeError,KeyError,AttributeError) as e:self.js({'error':str(e)},400)
        except OSError as e:
            print('I/O error:',repr(e),flush=True);self.js({'error':'Host storage or connection error. Check Termux and reconnect.'},500)
        except Exception as e:
            print('Server error:',repr(e),flush=True);self.js({'error':'Host encountered a server error.'},500)

    def perform(self,data):
        if self.path=='/join':
            token=TABLE.join(str(data.get('name','')),str(data.get('code','')),str(data.get('nonce','')))
            SEEN[token]=time.time()
            return dict(token=token,state=TABLE.snapshot(token))
        if self.path=='/recover':
            code=str(data.get('code','')).strip().upper()
            recovery=str(data.get('recovery','')).strip().upper()
            if code!=TABLE.code:raise ValueError('Incorrect table code.')
            if len(recovery)!=10 or not recovery.isascii():raise ValueError('Incorrect recovery key.')
            player=next((p for p in TABLE.players+TABLE.departed if p.get('recovery') and secrets.compare_digest(p['recovery'],recovery)),None)
            if not player:raise ValueError('Incorrect recovery key.')
            token=player['token']
            if player in TABLE.departed:TABLE.return_seat(token)
            SEEN[token]=time.time()
            return dict(token=token,state=TABLE.snapshot(token))
        if self.path!='/action':raise ValueError('Unknown endpoint.')
        token=str(data.get('token',''));i=TABLE.idx(token);kind=data.get('kind');SEEN[token]=time.time()
        if type(data.get('revision')) is not int or data['revision']!=TABLE.dirty:raise ValueError('Table updated. Wait for the latest game state and try again.')
        if kind=='start':TABLE.prepare_start(token)
        elif kind=='reset':TABLE.request_reset(token)
        elif kind=='vote_reset':TABLE.vote_reset(token,data.get('approve'))
        elif kind=='transfer':TABLE.transfer_host(token,data.get('seat'))
        elif kind=='skip':raise ValueError('Hosts cannot fold other players. Disconnected players are handled automatically.')
        elif kind=='settings':TABLE.configure(token,data.get('settings',{}))
        elif kind=='display':TABLE.set_display(token,data.get('enabled'))
        elif kind in ('remove','kick'):TABLE.remove(token,data.get('seat'))
        elif kind=='leave':TABLE.leave(token)
        elif kind=='unkick':TABLE.unkick(token,data.get('seat'))
        elif kind=='adjust':TABLE.adjust_stack(token,data.get('seat'),data.get('stack'),data.get('reason'))
        elif kind=='ack':TABLE.ack_balance(token)
        elif kind=='sit':
            if TABLE.phase not in ('lobby','done'):raise ValueError('Sit out between hands.')
            target=data.get('seat',i)
            if type(target) is not int or not 0<=target<len(TABLE.players) or (target!=i and token!=TABLE.host):raise ValueError('Invalid seat.')
            player=TABLE.players[target]
            if target!=i:
                if player.get('sitting') or time.time()-SEEN.get(player['token'],0)<AWAY_GRACE:raise ValueError('Only a disconnected player can be sat out by the host.')
                player['sitting']=True
            else:player['sitting']=not player.get('sitting',False)
            TABLE.say(player['name']+(' is sitting out' if player['sitting'] else ' is ready'));TABLE.touch()
        elif kind=='rebuy':
            if not TABLE.settings['rebuy'] or TABLE.phase not in ('lobby','done') or TABLE.players[i]['stack']!=0:raise ValueError('Rebuy is disabled or not available.')
            player=TABLE.players[i];player['stack']=TABLE.settings['start']
            if player.get('bought') is not None:player['bought']+=TABLE.settings['start']
            TABLE.say(player['name']+' rebought '+str(TABLE.settings['start'])+' chips');TABLE.touch()
        else:
            if TABLE.should_pause(time.time()):raise ValueError('Waiting for more players to reconnect.')
            TABLE.act(i,kind,data.get('amount',0))
        return TABLE.snapshot(token)

def main():
    global TABLE,STATEFILE
    parser=argparse.ArgumentParser(description='Offline LAN Texas Hold’em');parser.add_argument('--port',type=int,default=8765);parser.add_argument('--fresh',action='store_true',help='Discard the previous table');args=parser.parse_args()
    if not 1024<=args.port<=65535:parser.error('Port must be between 1024 and 65535.')
    try:server=LANServer(('0.0.0.0',args.port),Handler)
    except OSError as e:parser.exit(1,f'Could not start server on port {args.port}: {e}. Stop the previous instance first.\n')
    state_name='train_poker_state.json' if args.port==8765 else f'train_poker_state_{args.port}.json'
    STATEFILE=pathlib.Path(__file__).resolve().with_name(state_name)
    if STATEFILE.exists() and not args.fresh:
        try:TABLE.__dict__.update(json.loads(STATEFILE.read_text()))
        except Exception as e:
            server.server_close();parser.exit(1,f'Could not restore saved table: {e}. Back up the state file or use --fresh to start over.\n')
    for p in TABLE.players:
        p.setdefault('recovery',secrets.token_hex(5).upper());p.setdefault('sitting',False);p.setdefault('missed',False);p.setdefault('leaving',False);p.setdefault('admin_delta',0);p.setdefault('ack',0)
        p.setdefault('bought',TABLE.settings['start'] if TABLE.handnum==0 else None)
        SEEN[p['token']]=time.time()-ONLINE_WINDOW
    TABLE.settings={**DEFAULTS,**TABLE.settings}
    TABLE.paused_at=0;TABLE.reset_vote=None
    if TABLE.turn is not None:TABLE.turn_since=time.time()
    if TABLE.turn is not None and TABLE.settings['timer']:
        TABLE.deadline=time.time()+TABLE.settings['timer']
    try:save()
    except OSError as e:
        server.server_close();parser.exit(1,f'Cannot save table in this folder: {e}. Copy the game into your Termux home folder.\n')
    def tick():
        while True:
            time.sleep(0.5)
            with LOCK:
                if TABLE.turn is not None:
                    old=copy.deepcopy(TABLE.__dict__)
                    try:
                        TABLE.tick()
                        if TABLE.dirty!=old['dirty']:save()
                    except Exception as e:
                        TABLE.__dict__.clear();TABLE.__dict__.update(old)
                        print('Timer/save error:',repr(e),flush=True)
    threading.Thread(target=tick,daemon=True).start()
    print('\nTRAIN POKER • v6 • Offline LAN • Virtual chips only')
    print(f'Host browser: http://127.0.0.1:{args.port}')
    print('Optional shared display: add /table to the hotspot game address.')
    print(f'Friends on your hotspot: use the Router/Gateway IP in their Wi-Fi settings + :{args.port}.')
    print(f'If using a separate Wi-Fi router, use THIS host phone’s Wi-Fi IP + :{args.port}.')
    print('Table code:',TABLE.code,'(first person to join is host; friends need this code)')
    print('Leave this process running; Ctrl+C to stop. Use --fresh for a new table.\n',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
