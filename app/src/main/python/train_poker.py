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
        self.action_events=(self.action_events+[dict(id=self.event_seq,hand=self.handnum,session=self.session,street=self.phase,name=p['name'],action=p['action'],paid=paid,allIn=not p['stack'] and not p['folded'])])[-12:]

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

    def reorder(self,token,order):
        # Host-only seating order, between hands. The dealer button stays with the same player,
        # so the next hand moves it clockwise in the new order.
        if token!=self.host or self.phase not in ('lobby','done'):raise ValueError('Only the host can change seats between hands.')
        if not isinstance(order,list) or any(type(x) is not int for x in order) or sorted(order)!=list(range(len(self.players))):raise ValueError('Invalid seat order.')
        if order==list(range(len(self.players))):return
        dealer=self.players[self.dealer]['token'] if 0<=self.dealer<len(self.players) else None
        self.players=[self.players[i] for i in order]
        if dealer:self.dealer=next(i for i,p in enumerate(self.players) if p['token']==dealer)
        self.say('Host changed the seating order: '+', '.join(p['name'] for p in self.players));self.touch()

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

    def eligible(self):
        return [i for i,p in enumerate(self.players) if p['stack']>0 and not p.get('sitting')]
    def upcoming_dealer(self,eligible=None):
        # Who gets the button if a hand starts now; None for the first hand (drawn at random).
        eligible=self.eligible() if eligible is None else eligible
        if self.handnum==0 or len(eligible)<2:return None
        if len(eligible)==2 and any(self.players[i]['token']==self.bb_token for i in eligible):return next(i for i in eligible if self.players[i]['token']==self.bb_token)
        return self.cycle(self.dealer,eligible)
    def may_deal(self,token):
        # The host can always deal; after the first hand the player who will hold the button may deal too.
        if token==self.host:return True
        nxt=self.upcoming_dealer()
        return nxt is not None and self.players[nxt]['token']==token
    def prepare_start(self,token,now=None):
        if self.phase not in ('lobby','done') or not self.may_deal(token):raise ValueError('Only the host or the next dealer can deal between hands.')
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
        if not self.may_deal(token):raise ValueError('Only the host or the next dealer can start a hand.')
        if self.phase not in ('lobby','done'):raise ValueError('The hand is in progress.')
        eligible=self.eligible();upcoming=self.upcoming_dealer(eligible)
        if len(eligible)<2:raise ValueError('Need at least two players with chips.')
        if any(self.players[i].get('ack',0)<self.balance_epoch for i in eligible):raise ValueError('All participating players must acknowledge the updated chip balances.')
        self.handnum+=1;self.action_events=[];self.phase='preflop';self.board=[];self.result=[];self.finalpot=0;self.deadline=0;self.paused_at=0;self.voided=False;self.reset_vote=None
        power=(self.handnum-1)//self.settings['increase'] if self.settings['increase'] else 0
        self.sb=self.settings['sb']*(2**min(power,12));self.bb=self.settings['bb']*(2**min(power,12))
        self.deck=[r+s for r in RANKS for s in SUITS];random.SystemRandom().shuffle(self.deck)
        for p in self.players:
            if p.get('sitting') and p['stack']>0:p['missed']=True
            p.update(cards=[],folded=False,bet=0,total=0,acted=False,at=0,action='')
        self.dealer=secrets.choice(eligible) if upcoming is None else upcoming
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
        between=self.phase in ('lobby','done')
        nxt=self.upcoming_dealer() if between and me is not None else None
        return dict(nextDealer=nxt,canDeal=bool(between and me is not None and self.may_deal(token)),actionEvents=self.action_events if me is not None else [],players=public,me=me,host=token==self.host and bool(token),code=self.code if me is not None else '',recovery=self.players[me].get('recovery','') if me is not None else '',phase=self.phase,hand=self.handnum,board=self.board,turn=self.turn,pot=self.finalpot if self.phase=='done' else sum(p['total'] for p in self.players),result=self.result,logs=self.logs,history=self.history if me is not None else [],legal=legal,revision=self.dirty,settings=self.settings,sb=self.sb,bb=self.bb,deadline=self.deadline,now=time.time(),session=self.session,paused=bool(self.paused_at),voided=self.voided,previous=self.previous if me is not None else [],retired=self.retired+[self.score_row(p) for p in self.departed] if me is not None else [],departed=[dict(name=p['name'],stack=p['stack'],kicked=p.get('kicked',False)) for p in self.departed] if me is not None else [],departedStatus=next(('kicked' if p.get('kicked') else 'left' for p in self.departed if p['token']==token),''),adjustments=self.adjustments if me is not None else [],balanceEpoch=self.balance_epoch,pending=sum(p['stack']>0 and not p.get('sitting') and p.get('ack',0)<self.balance_epoch for p in self.players),hostAway=time.time()-SEEN.get(self.host,0)>=AWAY_GRACE,resetVote=dict(yes=len(self.reset_vote['yes']),total=len(self.players),mine=token in self.reset_vote['yes'],expires=self.reset_vote['expires']) if me is not None and self.reset_vote else None)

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
        events=[dict(id=e['id'],session=e['session'],hand=e['hand'],street=e.get('street',''),name=e['name'],action=e['action'],paid=e['paid'],allIn=e.get('allIn',e['action']=='All in')) for e in self.action_events]
        return dict(players=players,board=self.board[:],phase=self.phase,turn=self.turn,pot=shown['pot'],
                    result=result,actionEvents=events,session=self.session,hand=self.handnum,paused=bool(self.paused_at),
                    voided=self.voided,sb=self.sb,bb=self.bb,mode=self.settings.get('mode','standard'),sharedTable=self.settings.get('sharedTable',False),revision=self.dirty)

HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#101a16"><title>Train Poker</title>
<style>
:root{color-scheme:dark;--bg:#101a16;--panel:#1d2d26;--line:#35473e;--green:#b6eb9a;--gold:#ffcb69;--dim:#b4c4bc;--text:#f5f9f4;--gap:6px}
*{box-sizing:border-box}html,body{overscroll-behavior:none}body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;-webkit-text-size-adjust:100%}
button,input,select{font:inherit}main{max-width:620px;margin:auto;padding:12px 12px max(20px,env(safe-area-inset-bottom))}.hide{display:none!important}
header{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}h1{font-size:20px;letter-spacing:1px;margin:0}h2{margin:0 0 8px;font-size:19px}h3{margin:0 0 6px;font-size:15px}
.badge{padding:6px 9px;border-radius:20px;background:#293e32;color:var(--green);font-size:12px;font-weight:700}.badge.off{color:var(--gold);background:#423a27}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:14px;margin:10px 0}.dim{color:var(--dim)}.small{font-size:13px}.info{font-size:14px;color:var(--dim);line-height:1.5}
.row{display:flex;gap:8px;align-items:center}.between-row{justify-content:space-between}.wrap{flex-wrap:wrap}
input,select{background:#121e18;border:1px solid #52655b;color:#fff;border-radius:10px;padding:12px;width:100%;min-width:0;font-size:16px}input:focus,select:focus{outline:2px solid var(--green)}label{font-size:13px;color:var(--dim);display:block;margin:10px 0 4px}
button{border:0;border-radius:13px;padding:11px 13px;cursor:pointer;background:#364c3e;color:#f5f9f4;font-weight:750;min-height:46px;touch-action:manipulation;-webkit-tap-highlight-color:transparent}button:active{filter:brightness(1.18)}button:focus-visible{outline:3px solid #fff}
button.primary{background:var(--green);color:#172615}button.warn{background:#6a393c;color:#ffe9e9}button.gold{background:var(--gold);color:#2b1f05}button.subtle{background:#2a3930;color:#c6dccb}button.full{width:100%}button:disabled{opacity:.4;cursor:default}
details summary{cursor:pointer;color:#dcefe0;font-size:15px;font-weight:650;padding:6px 0;min-height:32px}.log{font-size:13px;color:var(--dim);line-height:1.55;max-height:220px;overflow:auto}.code{font-size:26px;font-weight:900;letter-spacing:5px;color:var(--gold)}.url{word-break:break-all;font-size:14px;color:#b9f0c6}
#join{max-width:480px;margin:6vh auto 0}.hero{font-size:34px;line-height:1.05;margin:0 0 12px;color:var(--green);font-weight:850;letter-spacing:-1px}.shared-link{color:#c5e6ce;display:inline-block;padding:10px 0}
.settingsgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}.settingsgrid label{margin:0 0 4px}.recovery{border-top:1px solid #48614f;padding-top:10px;margin-top:12px}.recovery strong{font-family:monospace;letter-spacing:2px;color:var(--gold);font-size:17px}
.historyhand{padding:8px 0;border-bottom:1px solid #405b4a}.historyhand:last-child{border:0}
#error{position:fixed;z-index:40;left:12px;right:12px;top:max(10px,env(safe-area-inset-top));max-width:560px;margin:auto;color:#ffe2d6;background:#6b3527;padding:13px 14px;border-radius:14px;font-size:14px;font-weight:650;box-shadow:0 10px 30px #000a}

/* Two one-screen modes. #game.focus is the hand you are playing, #game.rest is the lobby and
   the result. Both fill the visible screen exactly: the middle flexes, nothing scrolls away.
   #game.menu is an ordinary scrolling page with everything you do not need while playing. */
#game.focus,#game.rest{position:fixed;inset:0;max-width:620px;margin:auto;display:flex;flex-direction:column;gap:var(--gap);padding:max(8px,env(safe-area-inset-top)) max(8px,env(safe-area-inset-right)) max(8px,env(safe-area-inset-bottom)) max(8px,env(safe-area-inset-left));overflow:hidden;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
#game>*{min-width:0}#game.focus .extra,#game.rest .extra{display:none!important}
#game.menu>:not(#strip):not(.extra){display:none!important}#game.menu #strip{position:sticky;top:0;z-index:5;padding:8px 0;background:var(--bg)}
#game.rest>.table,#game.rest>#fxhand,#game.rest>#privatehand,#game.rest>.bar{display:none!important}

/* Top strip: whose turn, what just happened, sound and menu. Solid gold when it is you. */
#strip{display:flex;gap:6px;flex:none;align-items:stretch}
.turnbar{flex:1;min-width:0;height:54px;display:flex;flex-direction:column;justify-content:center;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:0 12px}
.turntitle{font-size:18px;line-height:1.25;font-weight:850;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.eventline{font-size:13px;line-height:1.3;color:#c5d7ca;white-space:nowrap;overflow:hidden}.eventline div{overflow:hidden;text-overflow:ellipsis}
.turnbar.mine{background:var(--gold);border-color:#ffe3a3;color:#241a04}.turnbar.mine .eventline{color:#4b390f}.turnbar.mine .turntitle{font-weight:950;letter-spacing:.3px}.turnbar.win{border-color:var(--green)}.turnbar.win .turntitle{color:var(--green)}.turnbar.wait .turntitle{color:var(--gold)}
#strip button{flex:none;min-width:50px;padding:0 10px;font-size:14px}#soundquick svg{display:block;margin:auto;width:24px;height:24px}#soundquick[aria-pressed=false]{color:#93a79a}
.event-in{animation:action-in .6s ease-out}@keyframes action-in{from{transform:translateY(5px);opacity:.2}}

/* Phone-only mode: everyone and the board in one compact band. */
.table{position:relative;flex:none;border-radius:16px;background:radial-gradient(ellipse at 50% 20%,#1d8158,#0e5038 80%);border:2px solid #344a40;padding:6px}
.shared-mode .table{display:none!important}.seats{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:4px}#bottom{display:none}
.seat{min-width:0;border:1px solid #4e7c66;background:#123a2ccc;border-radius:9px;padding:4px 4px 3px;text-align:center;overflow:hidden}.seat.active{background:var(--gold);border-color:#fff1c9;color:#2b1f05}.seat.you:not(.active){border-color:#dcefe0}.seat.folded{opacity:.5}
.seat-name{font-size:12px;font-weight:750;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.seat .stack{font-size:13px;font-weight:800;font-variant-numeric:tabular-nums;color:#fbe9a9}.seat.active .stack{color:inherit}.seat .action{font-size:11px;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#cfe0d6}.seat.active .action{color:inherit}.tag{font-size:10px;font-weight:900;margin-left:3px;color:var(--gold)}.seat.active .tag{color:inherit}.turntag{font-weight:900}
.table-center{display:flex;align-items:center;justify-content:center;gap:10px;margin-top:6px}.pot{font-size:20px;font-weight:850;color:var(--gold);font-variant-numeric:tabular-nums;line-height:1.1;text-align:center}.pot small{display:block;font-size:11px;font-weight:650;color:#d7ede0}
.cards{display:flex;gap:4px;align-items:center}.card{flex:none;background:#f9f8f1;color:#1e2924;width:36px;height:48px;border-radius:6px;display:flex;flex-direction:column;align-items:center;justify-content:center;font-weight:800;font-size:19px;line-height:1.02}.card span{font-size:17px}.card.red{color:#c53f3c}.card.back{background:repeating-linear-gradient(45deg,#284b61 0,#284b61 4px,#3f687b 4px,#3f687b 7px);color:#d4e3e2;border:2px solid #d4e3e2}.card.empty{background:#0e412d74;color:#5f9478;border:1px dashed #6a9e80}
.cards.mini .card{width:26px;height:33px;font-size:14px;border-radius:4px}.cards.mini .card span{font-size:12px}.dealt{animation:card-deal .25s ease-out both}@keyframes card-deal{from{opacity:.2;transform:translateY(-10px)}}
#chipflight{position:absolute;inset:0;pointer-events:none;overflow:hidden}.flying-chip{position:absolute;left:var(--x,50%);top:var(--y,10%);font-size:22px;color:#ffcf71;animation:chip-to-pot .55s ease-out both}@keyframes chip-to-pot{to{opacity:0;left:32%;top:62%;transform:scale(.6)}}

/* Your cards and chips take whatever height is left. */
.fxhand{flex:1;min-height:0;position:relative}.fxhand canvas{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;border-radius:20px}
.privatehand{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;gap:16px;border-radius:20px;background:#163126}.privatehand .card{width:84px;height:118px;font-size:36px;border-radius:9px}.privatehand .card span{font-size:32px}.privstack{font-weight:850;font-size:24px}.fx-on #privatehand{display:none}

/* Bars: what you can do now. Same height in every state, so nothing jumps under your thumb. */
.focus #actionpanel{flex:none;position:relative}.guide{margin:0;text-align:center;font-size:14px;font-weight:650;color:#ffe2a4;height:20px;line-height:20px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar{flex:none;display:flex;gap:6px;height:58px}.bar button{flex:1;min-width:0;font-size:17px;padding:4px 6px;line-height:1.15;border-radius:15px}
#waitrow{align-items:center;justify-content:center;text-align:center;border-radius:15px;background:#17241e;color:#c5d7ca;font-size:15px;padding:0 14px;line-height:1.3}
#foldnear{background:#5a2a26;color:#ffd9d2}#foldnear.armed{background:#d1483a;color:#fff;flex:1.5}#mainbtn{flex:1.4;background:var(--green);color:#172615;font-weight:850}#raisebtn{background:#2d5a86;color:#eaf4ff}#throwgo{flex:2.2;background:var(--green);color:#172615;font-weight:850}#throwgo:disabled{background:#33443a;color:#dfe9e1;opacity:1}
#playrow,#throwrow,#waitrow{display:none}.myturn:not(.stacked) #playrow,.stacked #throwrow,.focus:not(.myturn):not(.stacked) #waitrow{display:flex}
#peekrow{height:66px}#peekbutton{flex:3;touch-action:none;background:var(--gold);color:#2b1f05;font-weight:900;font-size:19px;box-shadow:inset 0 0 0 2px #ffe3a3}#peekbutton:active{background:#ffe3a3}#cardtoggle{flex:1;font-size:14px}.nocards #peekrow{display:none}
.votebox{position:absolute;z-index:8;left:0;right:0;bottom:calc(100% + 6px);background:#3d3420;border:2px solid var(--gold);border-radius:16px;padding:12px;box-shadow:0 10px 30px #000a}.votebox p{margin:4px 0 10px}.votebox .row button{flex:1}
.sending .bar,.sending .restcta{opacity:.7;pointer-events:none}.disconnected .bar{opacity:.55}

/* Raise sheet: its own number pad, so the phone keyboard never covers the game. */
#raisesheet{position:absolute;z-index:10;left:0;right:0;bottom:0;top:calc(max(8px,env(safe-area-inset-top)) + 60px);background:#14211b;border-top:1px solid #4b6e5b;border-radius:20px 20px 0 0;padding:10px 10px max(10px,env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:8px}
.amountrow{display:flex;gap:8px;align-items:center;flex:none}.amountrow>div{flex:1;text-align:center;min-width:0}.amountrow button{flex:none;width:62px;height:56px;font-size:17px;padding:0}#raiseverb{font-size:14px;color:var(--dim);font-weight:650}#raiseAmount{background:none;border:0;padding:0;text-align:center;font-size:38px;line-height:1.1;font-weight:900;color:var(--gold);font-variant-numeric:tabular-nums;outline:0}#raisenote{font-size:14px;line-height:1.3;min-height:18px;color:#d8e6da}#raisenote.bad{color:#ffb4a3}
.quickrow{display:flex;gap:6px;flex:none}.quickrow button{flex:1;font-size:15px;padding:4px;white-space:nowrap}.keys{flex:1;min-height:0;max-height:300px;display:grid;grid-template-columns:repeat(3,1fr);grid-auto-rows:1fr;gap:6px}.keys button{font-size:23px;min-height:0;padding:0;background:#24382e}.sheetgo{margin-top:auto;height:60px}#raisego{flex:2;background:var(--green);color:#172615;font-weight:850}#raisego.allin{background:#d1483a;color:#fff}

/* Between hands and lobby. */
.rest #actionpanel{flex:1;min-height:0;display:flex;flex-direction:column;gap:8px}.restbody{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;display:flex;flex-direction:column;gap:8px}.restcta{flex:none;display:flex;flex-direction:column;gap:6px}.restcta .big{min-height:64px;font-size:20px;font-weight:900;border-radius:16px}.restcta p{margin:0;text-align:center}
.block{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:10px 12px;flex:none}.block h3{font-size:13px;font-weight:650;color:var(--dim)}
.line{display:flex;align-items:center;gap:8px;min-height:32px;font-size:16px}.line+.line{border-top:1px solid #2d4037}.line .who{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.line .who small{color:var(--dim);font-size:13px}.line b{font-variant-numeric:tabular-nums;min-width:52px;text-align:right}.line.me .who{font-weight:850}.up{color:var(--green)}.down{color:#ffb4a3}.won{font-size:18px;font-weight:850;color:var(--green)}
.dealerbox{text-align:center;color:#ffe2a4;font-size:14px}.dealerbox strong{display:block;font-size:20px;color:var(--gold)}
.joincard{display:flex;gap:12px;align-items:center}.joincard img{width:min(38vw,150px);height:auto;aspect-ratio:1;border-radius:10px;background:#fff;flex:none}.joincard .code{font-size:32px;line-height:1.1}
.seg{display:flex;gap:4px;background:#101a16;border-radius:14px;padding:4px}.seg button{flex:1;min-height:42px;background:none;color:var(--dim);font-size:14px;padding:4px 6px}.seg button[aria-pressed=true]{background:#3c5a49;color:#fff}.setrow{display:flex;align-items:center;gap:10px}.setrow>span{flex:1;font-size:15px}.setrow .seg{flex:1.5}
#allinflash{pointer-events:none;display:none;position:fixed;z-index:20;top:22%;left:50%;transform:translateX(-50%);text-align:center;width:min(90vw,440px);padding:14px;border:1px solid #f6cd7d;border-radius:16px;background:#342a17f5;color:#ffdc91;font-size:26px;font-weight:900;box-shadow:0 8px 30px #0008}#allinflash.flash{display:block;animation:allin-pop 1.3s ease both}#allinflash small{display:block;font-size:14px;color:#f0e1bb}
@keyframes allin-pop{0%{opacity:0;transform:translate(-50%,-8px) scale(.94)}12%,76%{opacity:1;transform:translate(-50%,0) scale(1)}100%{opacity:0;transform:translate(-50%,-6px)}}
@media(max-height:600px){:root{--gap:5px}.turnbar{height:48px}.bar{height:52px}#peekrow{height:58px}#raisesheet{top:calc(max(8px,env(safe-area-inset-top)) + 53px)}.restcta .big{min-height:56px}}
/* Sideways phone: cards and chips on the left, buttons on the right. */
@media(orientation:landscape) and (max-height:520px){#game.focus{max-width:none;display:grid;grid-template-columns:1.25fr 1fr;grid-template-rows:auto auto 1fr auto auto}#game.focus #strip{grid-column:2;grid-row:1}#game.focus .table{grid-column:2;grid-row:2}#game.focus #fxhand,#game.focus #privatehand{grid-column:1;grid-row:1/-1}#game.focus #actionpanel{grid-column:2;grid-row:3;align-self:end}#game.focus #playrow,#game.focus #throwrow,#game.focus #waitrow{grid-column:2;grid-row:4}#game.focus #peekrow{grid-column:2;grid-row:5}
#raisesheet{top:0;border-radius:0;left:auto;width:min(100%,560px)}.keys{grid-template-columns:repeat(6,1fr)}#raiseAmount{font-size:30px}}
@media(prefers-reduced-motion:reduce){#allinflash.flash,.event-in,.dealt,.flying-chip{animation:none!important}}
</style></head><body><main>
<header id="brand"><h1>TRAIN POKER</h1><div id="connection" class="badge off">Connecting…</div></header>
<div id="error" class="hide" role="alert"></div><div id="allinflash" aria-hidden="true"></div>
<section id="join" class="panel"><div class="hero">Take a seat.</div><form id="joinform"><label for="name">Your name</label><input id="name" maxlength="20" required autocomplete="nickname" placeholder="Name at the table"><label for="code">Table code (leave empty if you are the host)</label><input id="code" maxlength="4" autocomplete="off" autocapitalize="characters" placeholder="ABCD"><button class="primary full" style="margin-top:14px;min-height:56px;font-size:18px" type="submit">Join table</button></form><details style="margin-top:14px"><summary>Get my old seat back</summary><form id="recoverform"><label for="recovercode">Table code</label><input id="recovercode" maxlength="4" required><label for="recoverkey">Your saved recovery key</label><input id="recoverkey" maxlength="10" required><button class="full" style="margin-top:8px" type="submit">Recover seat</button></form></details><a class="shared-link" href="/table">This is the iPad: open the shared table</a><p class="small dim" style="margin:0">Virtual chips only. Works without internet.</p></section>
<section id="game" class="hide">
<div id="strip"><div id="turnbar" class="turnbar"><div id="turntitle" class="turntitle" role="status" aria-live="polite"></div><div id="eventline" class="eventline" aria-live="polite"></div></div><button id="soundquick" class="subtle" type="button" aria-pressed="false" aria-label="Sound"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9z" fill="currentColor"/><path id="soundwave" d="M17 9l5 6M22 9l-5 6"/></svg></button><button id="menubtn" class="subtle" type="button" aria-pressed="false">Menu</button></div>
<div class="table"><div id="top" class="seats"></div><div class="table-center"><div id="pot" class="pot"></div><div id="board" class="cards"></div></div><div id="bottom" class="seats"></div><div id="chipflight" aria-hidden="true"></div></div>
<section id="fxhand" class="fxhand hide"><canvas id="fxphone" role="img" aria-label="Your cards and chips. Drag a card corner to peek, double-tap the felt to check, tap chips then flick the stack up to bet."></canvas></section>
<section id="privatehand" class="privatehand hide"><div id="privatecards" class="cards"></div><div><div id="privstack" class="privstack"></div><div id="privstatus" class="small dim"></div></div></section>
<section id="actionpanel"></section>
<div id="playrow" class="bar"><button id="foldnear" type="button" disabled>Fold</button><button id="mainbtn" type="button">Check</button><button id="raisebtn" type="button">Raise</button></div>
<div id="throwrow" class="bar"><button id="takeback" class="subtle" type="button">Take back</button><button id="throwgo" type="button">Throw</button></div>
<div id="waitrow" class="bar" role="status"></div>
<div id="peekrow" class="bar"><button id="cardtoggle" class="subtle" type="button" aria-pressed="false">Show cards</button><button id="peekbutton" type="button" aria-label="Hold to peek at your cards">Hold to peek</button></div>
<section id="raisesheet" class="hide" role="dialog" aria-label="Choose an amount"><div class="amountrow"><button id="raiseless" type="button" aria-label="Less">−</button><div><div id="raiseverb">Raise to</div><input id="raiseAmount" aria-label="Amount" readonly inputmode="none"><div id="raisenote" role="status"></div></div><button id="raisemore" type="button" aria-label="More">+</button></div><div class="quickrow"><button id="raisemin" type="button">Min</button><button id="raisehalf" type="button">½ pot</button><button id="raisepot" type="button">Pot</button><button id="raiseall" type="button">All in</button></div><div id="raisekeys" class="keys"><button type="button" data-k="1">1</button><button type="button" data-k="2">2</button><button type="button" data-k="3">3</button><button type="button" data-k="4">4</button><button type="button" data-k="5">5</button><button type="button" data-k="6">6</button><button type="button" data-k="7">7</button><button type="button" data-k="8">8</button><button type="button" data-k="9">9</button><button type="button" data-k="close" style="font-size:16px">Close</button><button type="button" data-k="0">0</button><button type="button" data-k="del" aria-label="Delete digit">⌫</button></div><div class="bar sheetgo"><button id="raisestack" class="subtle" type="button">Stack chips to flick</button><button id="raisego" type="button">Raise</button></div></section>

<div class="extra row between-row small dim" style="padding:2px 4px"><span id="handlabel">Lobby</span><span id="blindlabel"></span></div>
<section class="panel extra"><h3>Invite friends</h3><div id="inviteqr"></div><div id="tablecode" class="code"></div><div id="url" class="url"></div><p class="small dim">Join the host's hotspot first, then scan. An iPad opens the same address with /table added and takes no seat.</p><div class="recovery"><div class="small dim">Your private recovery key. Screenshot it: it brings your seat back on another phone.</div><strong id="recoverykey"></strong></div></section>
<section id="menupanel" class="panel extra"></section>
<section id="displaypanel" class="panel extra hide"><h3>iPad in the middle</h3><p id="displayinfo" class="small dim"></p><button id="displaytoggle" class="full subtle" type="button"></button></section>
<section class="panel extra"><h3>This phone</h3><button id="soundtoggle" class="subtle full" type="button" aria-pressed="false">Sound: off</button><button id="vibrationtoggle" class="subtle full" type="button" aria-pressed="true" style="margin-top:8px">Buzz on my turn: on</button><button id="hapticstoggle" class="subtle full hide" type="button" aria-pressed="true" style="margin-top:8px">Touch haptics: on</button><button id="tabletoggle" class="subtle full" type="button" aria-pressed="false" style="margin-top:8px">Show the table on my phone: off</button><p class="small dim">With an iPad in the middle, phones show only your own hand. Turn the last one on to see the board and seats here too.</p><a id="tablelink" class="shared-link" href="/table" target="_blank" rel="noopener noreferrer">Open the shared table on this phone</a></section>
<section class="panel extra hide" id="settingspanel"><details><summary>Stakes and table settings</summary><form id="settingsform" style="margin-top:10px"><div class="settingsgrid"><div style="grid-column:1/-1"><label for="mode">Raises</label><select id="mode"><option value="standard">Standard: at least the last full raise</option><option value="casual">Casual: anything above the call</option></select><p class="small dim">Locked after the first hand.</p></div><div><label for="starting">Starting chips</label><input type="number" inputmode="numeric" id="starting" min="100" max="100000" required></div><div><label for="smallblind">Small blind</label><input id="smallblind" type="number" inputmode="numeric" min="1" required></div><div><label for="bigblind">Big blind</label><input id="bigblind" type="number" inputmode="numeric" min="2" required></div><div><label for="increase">Double blinds every</label><select id="increase"><option value="0">Never</option><option value="10">10 hands</option><option value="20">20 hands</option></select></div><div><label for="timer">Turn timer</label><select id="timer"><option value="0">Off</option><option value="30">30 sec</option><option value="60">60 sec</option><option value="120">120 sec</option></select></div><div class="row"><input type="checkbox" id="rebuy" style="width:22px;min-width:22px"><label for="rebuy">Allow rebuys</label></div><div class="row"><input type="checkbox" id="latejoin" style="width:22px;min-width:22px"><label for="latejoin">Allow new players between hands</label></div></div><button type="submit" class="primary full" style="margin-top:12px">Save settings</button></form></details></section>
<section class="panel extra"><details><summary>Recent actions</summary><div id="history" class="log"></div></details><details><summary>Hands this session</summary><div id="sessionhistory" class="log"></div></details><details><summary>Chip ledger and earlier sessions</summary><div id="ledger" class="info"></div><div id="adjustments" class="info"></div><div id="previous" class="info"></div></details><details><summary>Fair play rules</summary><p class="small dim">Initial dealer is random. Registration closes when the first hand starts unless late joining was enabled. Leaving and returning preserve the original chip balance; kicked seats must be allowed back by the host. Rebuys are recorded and only allowed at zero chips if enabled. A player returning after missing hands posts a live big blind (counts toward their call). Disconnected players get up to 60 seconds to reconnect (the optional turn timer can be shorter); if enough players are disconnected, the hand pauses and is refunded after a three-minute pause. No host may fold another player's hand or kick during a hand. Balance corrections and kicks are visible; participating players acknowledge corrections before dealing. Host resets between hands are allowed; a mid-hand reset requires unanimous approval and returns all bets. Prior results are archived. Standard mode uses the last full raise; Casual mode allows any increase of one or more chips.</p></details></section>
</section>
</main><script>
const $=id=>document.getElementById(id);
function storageGet(){try{return localStorage.getItem('trainPokerToken')||''}catch{return ''}}
function storageSet(t){try{t?localStorage.setItem('trainPokerToken',t):localStorage.removeItem('trainPokerToken')}catch{}}
function pref(key){try{return localStorage.getItem(key)}catch{return null}}
function savePref(key,value){try{localStorage.setItem(key,value)}catch{}}
function getJoinNonce(){
 try{const old=localStorage.getItem('trainPokerJoinNonce');if(old&&/^[0-9a-f]{32}$/.test(old))return old}catch{}
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);
 const id=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');
 savePref('trainPokerJoinNonce',id);return id;
}
const joinNonce=getJoinNonce();
let token=storageGet(),state=null,busy=false,polling=false,online=false,raiseDraft=null,lastErrorTimer,lastControl='',lastMenu='',lastSetting='';
let cardsHidden=true,catchingUp=true,animateEvent=false,animateBoard=false,lastEventKey='',lastBoardKey='',lastBoardCards=[],lastPrivateKey='',soundOn=false,audio=null;
let peek=false,flashTimer=null,vibrationOn=pref('trainPokerVibrate')!=='0',showTable=pref('trainPokerShowTable')==='1';
let menuOpen=false,menuHand='',raiseOpen=false,raiseFresh=true,foldArmed=false,foldTimer=null,handStart=null,handDelta=null,joinUrl='';
const suit={s:'♠',h:'♥',d:'♦',c:'♣'};
function esc(s){return String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));}
function fmt(n){return Number(n).toLocaleString('en-IN')}
function me(){return state&&state.me!=null?state.players[state.me]:null}
function tableHidden(){return !!state?.settings?.sharedTable&&!showTable}
function playing(s){return s.phase!=='lobby'&&s.phase!=='done'&&!!s.players[s.me].cards.length}
function myLegal(){return state&&state.legal&&!state.paused&&state.turn===state.me?state.legal:null}
function setText(id,value){const el=$(id);if(el.textContent!==value)el.textContent=value}
function setHTML(id,value){const el=$(id);if(el.innerHTML!==value)el.innerHTML=value}
function card(c,animate=false){const effect=animate?' dealt':'';if(!c)return '<div class="card empty">·</div>';if(c==='XX')return '<div class="card back'+effect+'" aria-label="Face-down card">✦</div>';return '<div class="card '+('hd'.includes(c[1])?'red':'')+effect+'">'+(c[0]==='T'?'10':c[0])+'<span>'+suit[c[1]]+'</span></div>'}
function showError(message){$('error').textContent=message;$('error').classList.remove('hide');clearTimeout(lastErrorTimer);lastErrorTimer=setTimeout(()=>$('error').classList.add('hide'),5000)}
$('error').onclick=()=>$('error').classList.add('hide');
try{const inviteCode=new URLSearchParams(location.search||'').get('code');if(inviteCode&&/^[a-f0-9]{4}$/i.test(inviteCode)){$('code').value=inviteCode.toUpperCase();$('recovercode').value=inviteCode.toUpperCase()}}catch{}

// ---------- talking to the host phone ----------
function conn(good){if(!good)catchingUp=true;online=good;$('connection').textContent=good?'LAN connected':'Reconnecting…';$('connection').classList.toggle('off',!good);$('game').classList.toggle('disconnected',!good);if(!good&&state?.me!=null)renderTurn(state)}
async function req(path,data){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),4000);try{const options=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,token})};const r=await fetch(path,{...options,signal:controller.signal,cache:'no-store'});const j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j}finally{clearTimeout(timer)}}
async function poll(){if(polling||busy)return;polling=true;const requestedToken=token;try{const s=await req('/state?token='+encodeURIComponent(token));if(requestedToken!==token)return;conn(true);if(token&&s.me===null){token='';storageSet('');state=null;showError(s.departedStatus==='kicked'?'You were kicked. The host must allow your return.':s.departedStatus==='left'?'You left the table. Join again to recover your saved chips.':'Your saved seat was not found. Join again or recover your seat.')}accept(s)}catch(e){conn(false)}finally{polling=false}}
// Someone joining or reconnecting between two polls makes the host refuse a tap as out of date. If nothing
// about your own decision changed, send it again by itself instead of making you tap twice.
function situation(s,extra){return JSON.stringify([s.code,s.session,s.hand,s.phase,s.turn,s.board,s.legal,s.settings,'seat' in extra||'order' in extra?s.players.map(p=>p.name):0,s.players[s.me]?.stack,!!s.resetVote])}
async function send(kind,extra={}){
 if(busy)return;if(!online){showError('Reconnecting to the host. Please wait.');return}
 busy=true;$('game').classList.add('sending');
 try{
  let s;const before=situation(state,extra);
  try{s=await req('/action',{kind,revision:state.revision,...extra})}
  catch(e){
   if(!e.message.startsWith('Table updated'))throw e;
   const fresh=await req('/state?token='+encodeURIComponent(token));if(fresh.me===null)throw e;accept(fresh);
   if(situation(fresh,extra)!==before)throw Error('The table just changed. Check it and tap again.');
   s=await req('/action',{kind,revision:fresh.revision,...extra});
  }
  conn(true);raiseDraft=null;accept(s)
 }catch(e){showError(e.name==='AbortError'?'Connection interrupted. Checking the table before retrying.':e.message)}
 finally{busy=false;$('game').classList.remove('sending');poll()}
}
async function login(path,data){if(busy)return;busy=true;try{const r=await req(path,data);token=r.token;storageSet(token);state=null;lastControl='';conn(true);accept(r.state)}catch(e){showError(e.name==='AbortError'?'Could not reach the host. Check the hotspot.':e.message)}finally{busy=false}}
$('joinform').onsubmit=ev=>{ev.preventDefault();login('/join',{name:$('name').value,code:$('code').value.trim().toUpperCase(),nonce:joinNonce})};
$('recoverform').onsubmit=ev=>{ev.preventDefault();login('/recover',{code:$('recovercode').value.trim(),recovery:$('recoverkey').value.trim()})};
function accept(s){
 if(state&&s.me!==null&&state.me!==null&&s.revision<state.revision)return;
 const old=state,changedHand=!old||old.code!==s.code||old.session!==s.session||old.hand!==s.hand||old.me===null||s.me===null;
 const previousSelf=old?.me!=null?old.players[old.me]:null,newSelf=s.me!=null?s.players[s.me]:null;
 if(changedHand||(!previousSelf?.folded&&newSelf?.folded)||old?.settings?.sharedTable!==s.settings?.sharedTable){cardsHidden=true;peek=false}
 if(changedHand||old.turn!==s.turn||old.legal?.minRaise!==s.legal?.minRaise){raiseDraft=null;raiseOpen=false}
 const latest=s.actionEvents?.[s.actionEvents.length-1],previous=old?.actionEvents?.[old.actionEvents.length-1],live=!!(old&&old.me!==null&&!catchingUp&&!document.hidden);
 animateEvent=!!(live&&latest&&(!previous||latest.id!==previous.id));animateBoard=live;
 const nowMyTurn=!s.paused&&s.me!==null&&s.turn===s.me,wasMyTurn=old&&old.me!==null&&!old.paused&&old.turn===old.me&&!changedHand;
 if(nowMyTurn&&!wasMyTurn&&live)alertMe([45],!s.settings.sharedTable);
 const dealsNow=s.me!==null&&s.nextDealer===s.me&&(s.phase==='done'||s.phase==='lobby'),dealtBefore=old&&old.me!==null&&old.nextDealer===old.me&&(old.phase==='done'||old.phase==='lobby')&&!changedHand;
 if(dealsNow&&!dealtBefore&&live)alertMe([60,80,60],true);
 state=s;if(s.me!==null&&(!old||old.me===null))guardBack();trackChips(s);render();if(animateEvent)animateAction(s,latest);animateEvent=false;animateBoard=false;catchingUp=!!document.hidden;
}
function alertMe(pattern,withSound){if(withSound)playTurnSound();if(vibrationOn&&typeof navigator!=='undefined'&&navigator.vibrate)try{navigator.vibrate(pattern)}catch{}}
// What this hand did to your stack. Only known if this phone saw the hand before the flop.
function trackChips(s){const p=s.me!=null?s.players[s.me]:null,key=s.session+'|'+s.hand;if(!p){handStart=handDelta=null;return}
 if(playing(s)&&!s.board.length)handStart={key,chips:p.stack+p.bet};
 if(s.phase==='done'){if(handDelta?.key!==key)handDelta=handStart?.key===key?{key,chips:p.stack-handStart.chips}:null}else handDelta=null}

// ---------- your cards ----------
function displayCards(cards,own){return own&&cardsHidden&&!peek?cards.map(()=>'XX'):cards}
function toggleCards(){if(!state||state.me===null||me().folded)return;peek=false;cardsHidden=!cardsHidden;render()}
$('cardtoggle').onclick=toggleCards;
function hidePeek(){if(peek){peek=false;render()}}
function beginPeek(){if(!state||state.me===null||me().folded||!me().cards.length)return;peek=true;render()}
const peekButton=$('peekbutton');
peekButton.onpointerdown=e=>{if(e.button!==0&&e.pointerType==='mouse')return;e.preventDefault();try{peekButton.setPointerCapture(e.pointerId)}catch{}beginPeek()};
peekButton.onpointerup=hidePeek;peekButton.onpointercancel=hidePeek;peekButton.onlostpointercapture=hidePeek;peekButton.oncontextmenu=e=>e.preventDefault();
peekButton.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();if(!e.repeat)beginPeek()}};
peekButton.onkeyup=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();hidePeek()}};
peekButton.onblur=hidePeek;
function coverCards(){peek=false;cardsHidden=true;render()}
window.addEventListener('blur',coverCards);
function renderPrivate(s){
 const p=s.players[s.me];$('privatehand').classList.toggle('hide',!p.cards.length);
 const key=s.code+'|'+s.session+'|'+s.hand,deal=animateBoard&&key!==lastPrivateKey;lastPrivateKey=key;
 setHTML('privatecards',displayCards(p.cards,true).map(c=>card(c,deal)).join(''));
 setText('privstack',fmt(p.stack));setText('privstatus',p.folded?'Folded':p.stack===0?'All in':p.bet?'Bet '+p.bet:cardsHidden&&!peek?'Cards covered':'Cards visible');
 setText('cardtoggle',cardsHidden?'Show cards':'Hide cards');$('cardtoggle').setAttribute('aria-pressed',String(!cardsHidden));$('cardtoggle').disabled=p.folded;$('peekbutton').disabled=p.folded;
}

// ---------- acting ----------
// One place decides what a pile of chips means, for the Throw button and the flick alike.
function planThrow(amount){
 const l=myLegal(),p=me();if(!p)return {error:'Take a seat first'};
 if(!l)return {error:state.turn!=null&&state.players[state.turn]&&state.turn!==state.me?'Wait for '+state.players[state.turn].name:'Wait for your turn'};
 if(!amount)return {error:'Tap chips first'};
 if(amount>=p.stack)return l.allin?{kind:'allin',label:'All in · '+fmt(p.stack)}:{error:'Raising is closed. Call '+fmt(l.due)};
 if(l.due&&amount===l.due)return {kind:'call',label:'Call '+fmt(l.due)};
 if(amount<l.due)return {error:fmt(l.due-amount)+' more to call'};
 if(!l.raiseAllowed)return {error:'Raising is closed. Call '+fmt(l.due)};
 const total=p.bet+amount;if(total<l.minRaise)return {error:fmt(l.minRaise-total)+' more to '+(l.due||p.bet?'raise':'bet')};
 return {kind:'raise',extra:{amount:total},label:raiseVerb(l,p)+' '+fmt(total)};
}
function raiseVerb(l,p){return l.due||p.bet?'Raise to':'Bet'}
function onlyAllIn(l){return l.raiseAllowed&&l.maxRaise<l.fullMin}
function guideText(s){const l=s.legal,p=s.players[s.me];if(!l)return '';
 if(l.due&&l.due>=p.stack)return 'Calling '+fmt(l.due)+' puts you all in.';
 const start=l.due?fmt(l.due)+' to call. ':'Nothing to call. ';
 if(onlyAllIn(l))return start+'You can raise only by going all in.';
 if(l.raiseAllowed)return start+raiseVerb(l,p)+' '+fmt(l.minRaise)+' or more.';
 return start+(l.due?'Raising is closed.':'')}
function waitText(s){const p=s.players[s.me],turn=s.turn!=null?s.players[s.turn]:null;
 if(s.paused)return 'Paused until enough players reconnect. After three minutes all bets are returned.';
 if(p.folded)return 'You folded. Look up, watch the table.';
 if(p.stack===0)return 'You are all in. Good luck.';
 if(!turn)return 'Dealing…';
 const owe=Math.max(0,Math.max(...s.players.map(x=>x.bet))-p.bet);
 return turn.name+' is deciding. '+(owe?fmt(Math.min(owe,p.stack))+' to call so far.':'Nothing to call so far.')}
function toss(amount){if(amount>0&&typeof TPPhone!=='undefined')TPPhone.toss(amount)}
function disarmFold(){foldArmed=false;clearTimeout(foldTimer);$('foldnear').classList.remove('armed');setText('foldnear','Fold')}
// Nothing scrolls while playing, so never let the browser start a scroll: after a flick, Chrome thinks the page
// is still gliding and swallows the next tap on a button.
if($('game').addEventListener)$('game').addEventListener('touchmove',e=>{if(e.cancelable&&$('game').classList.contains('focus'))e.preventDefault()},{passive:false});
$('foldnear').onclick=()=>{if(!myLegal())return;if(!foldArmed){foldArmed=true;$('foldnear').classList.add('armed');setText('foldnear','Tap again to fold');clearTimeout(foldTimer);foldTimer=setTimeout(disarmFold,2500);return}disarmFold();return send('fold')};
$('mainbtn').onclick=()=>{const l=myLegal();if(!l||busy)return;if(l.due){toss(l.due);return send('call')}if(typeof TPPhone!=='undefined')TPPhone.knock();return send('check')};
$('raisebtn').onclick=()=>{const l=myLegal();if(!l?.raiseAllowed)return;raiseOpen=true;setRaise(onlyAllIn(l)?l.maxRaise:l.minRaise)};
function renderPlay(s){
 const l=myLegal(),p=s.players[s.me];$('game').classList.toggle('myturn',!!l);
 $('foldnear').disabled=!l;if(!l&&foldArmed)disarmFold();setText('foldnear',foldArmed?'Tap again to fold':'Fold');
 setText('mainbtn',l?.due?'Call '+fmt(l.due):'Check');$('mainbtn').disabled=!l;
 setText('raisebtn',l?onlyAllIn(l)?'All in':l.due||p.bet?'Raise':'Bet':'Raise');$('raisebtn').disabled=!l?.raiseAllowed;
 setText('waitrow',waitText(s));renderRaise();
}

// ---------- raise sheet ----------
function setRaise(value){const l=myLegal();if(!l?.raiseAllowed)return;raiseDraft=String(Math.min(l.maxRaise,Math.max(Math.min(l.minRaise,l.maxRaise),value)));$('raiseAmount').value=raiseDraft;raiseFresh=true;renderRaise()}
function stepRaise(delta){const current=Number($('raiseAmount').value);setRaise((Number.isSafeInteger(current)?current:state.legal.minRaise)+delta)}
function quickRaise(factor){const l=myLegal(),p=me();if(!l?.raiseAllowed)return;setRaise(p.bet+l.due+Math.floor((state.pot+l.due)*factor))}
function typeRaise(key){const l=myLegal();if(!l?.raiseAllowed)return;let v=raiseFresh?'':String($('raiseAmount').value);if(key==='del')v=raiseFresh?'':v.slice(0,-1);else v=(v+key).replace(/^0+/,'').slice(0,7);if(Number(v)>l.maxRaise)v=String(l.maxRaise);raiseFresh=false;raiseDraft=v;$('raiseAmount').value=v;renderRaise()}
function raiseValid(l,value){return !!l?.raiseAllowed&&Number.isSafeInteger(value)&&(value===l.maxRaise||value>=l.minRaise)&&value<=l.maxRaise}
function submitRaise(){const l=myLegal(),value=Number($('raiseAmount').value);if(busy)return;if(!raiseValid(l,value)){showError('Pick a whole number from '+fmt(l?.minRaise||0)+' to '+fmt(l?.maxRaise||0)+'.');return}raiseOpen=false;toss(value-me().bet);renderRaise();return value===l.maxRaise?send('allin'):send('raise',{amount:value})}
function renderRaise(){
 const l=myLegal(),p=me();if(!l?.raiseAllowed||menuOpen)raiseOpen=false;$('raisesheet').classList.toggle('hide',!raiseOpen);if(!raiseOpen)return;
 const value=Number($('raiseAmount').value),ok=raiseValid(l,value),all=ok&&value===l.maxRaise,verb=raiseVerb(l,p);
 setText('raiseverb',all?'All in':verb);
 setText('raisenote',!ok?verb+' '+fmt(l.minRaise)+' or more':'You put in '+fmt(value-p.bet)+(l.due?', '+fmt(l.due)+' of it is the call':''));$('raisenote').classList.toggle('bad',!ok);
 setText('raisego',!ok?'Too small':all?'Go all in · '+fmt(p.stack):verb+' '+fmt(value));$('raisego').disabled=!ok;$('raisego').classList.toggle('allin',all);$('raisestack').disabled=!ok;
 for(const id of ['raisemin','raisehalf','raisepot','raiseless','raisemore'])$(id).disabled=onlyAllIn(l);
}
$('raiseless').onclick=()=>stepRaise(-state.bb);$('raisemore').onclick=()=>stepRaise(state.bb);
$('raisemin').onclick=()=>setRaise(state.legal.minRaise);$('raisehalf').onclick=()=>quickRaise(.5);$('raisepot').onclick=()=>quickRaise(1);$('raiseall').onclick=()=>setRaise(state.legal.maxRaise);
$('raisego').onclick=submitRaise;
$('raisestack').onclick=()=>{const n=Number($('raiseAmount').value)-me().bet;raiseOpen=false;renderRaise();if(typeof TPPhone!=='undefined')TPPhone.stack(n)};
$('raisekeys').onclick=e=>{const k=e.target?.getAttribute?.('data-k');if(!k)return;if(k==='close'){raiseOpen=false;renderRaise()}else typeRaise(k)};

// ---------- top strip ----------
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
 const mine=s.me!==null&&s.turn===s.me&&!s.paused,winning=s.phase==='done'&&!s.voided?s.result.filter(r=>r.amount>(r.refund||0)):[],e=s.actionEvents?.[s.actionEvents.length-1];
 let label='',kind='',message=eventText(e);
 if(!online){label='Reconnecting to the table…';kind='wait'}
 else if(s.phase==='lobby'){label='Table '+s.code;message=s.players.length+' of 6 at the table'}
 else if(s.paused){label='Paused';kind='wait';message='Waiting for players to reconnect'}
 else if(s.voided){label='Hand cancelled';kind='wait';message='All bets returned'}
 else if(s.phase==='done'){kind='win';label=winning.length?'Winner'+(winning.length>1?'s: ':': ')+winning.map(r=>r.name).join(', '):'Hand complete';message=winning.map(r=>r.hand).filter((x,i,a)=>a.indexOf(x)===i).join(' | ')+(e?' · Last: '+eventText(e):'')}
 else if(mine){kind='mine';label='YOUR TURN'+(s.legal?.due?' · '+fmt(s.legal.due)+' to call':' · 0 to call')}
 else if(s.turn!==null)label=s.players[s.turn].name+"'s turn";
 else label='Dealing…';
 if(!message)message='Cards dealt · '+(s.players.find(p=>p.dealer)?.name||'')+' is dealer';
 $('turnbar').className='turnbar'+(kind?' '+kind:'');setText('turntitle',label);
 const key=[s.session,s.hand,s.phase==='done'?'done':s.phase==='lobby'?'lobby':'play',e?.id||0,message].join('|');
 if(key!==lastEventKey){lastEventKey=key;$('eventline').innerHTML='<div class="'+(animateEvent?'event-in':'')+'">'+esc(message)+'</div>'}
}
function animateAction(s,e){
 if(!e)return;
 if(e.allIn||e.action==='All in'){
  const el=$('allinflash');clearTimeout(flashTimer);el.className='';el.innerHTML='ALL IN<small>'+esc(e.name)+(e.paid?' · '+e.paid+' chips':'')+'</small>';
  // Restart only for a new confirmed event, never for a state refresh.
  void el.offsetWidth;el.className='flash';flashTimer=setTimeout(()=>{el.className='';el.innerHTML=''},1350);
 }
 if(e.paid>0&&!tableHidden()){const i=Math.max(0,s.players.findIndex(p=>p.name===e.name));$('chipflight').innerHTML='<span class="flying-chip" style="--x:'+Math.round((i+.5)/s.players.length*100)+'%">●</span>'}
}

// ---------- phone-only table (no iPad) ----------
function seat(p,i){const s=state,latest=s.actionEvents?.[s.actionEvents.length-1],status=p.leaving?'Leaving':p.sitting?'Sitting out':!p.online?'Away':p.folded?'Folded':p.inhand&&p.stack===0?'All in':p.bet?'Bet '+fmt(p.bet):p.action||(latest?.name===p.name?latest.action:'');
 return '<div class="seat'+(p.turn?' active':'')+(i===s.me?' you':'')+(p.folded?' folded':'')+'"><div class="seat-name">'+esc(i===s.me?'You':p.name)+(p.dealer?'<span class="tag">D</span>':'')+'</div><div class="stack">'+fmt(p.stack)+'</div><div class="action">'+(p.turn?'<span class="turntag">'+(s.paused?'PAUSED':'TURN')+'</span> ':'')+esc(p.turn&&!p.bet?'':status||'\u00a0')+'</div></div>'}
function renderBoard(s){
 const key=s.session+'|'+s.hand+'|'+s.board.join(',');if(key===lastBoardKey)return;
 const old=lastBoardCards;lastBoardKey=key;lastBoardCards=s.board.slice();
 $('board').innerHTML=[0,1,2,3,4].map(i=>card(s.board[i],animateBoard&&!!s.board[i]&&s.board[i]!==old[i])).join('');
}
function renderTable(s){
 if(tableHidden()){setHTML('top','');setHTML('bottom','');setHTML('board','');setHTML('chipflight','');lastBoardKey='';lastBoardCards=[];return}
 renderBoard(s);setHTML('top',s.players.map(seat).join(''));setHTML('pot','<small>Pot</small>'+fmt(s.pot));
}

// ---------- between hands ----------
const button=(label,action,cls='',extra='')=>'<button class="'+cls+'" '+extra+' onclick="'+action+'">'+label+'</button>';
function resultBlock(s){
 if(!s.result.length)return '';
 const board=!tableHidden()&&s.board.length?'<div class="cards" style="justify-content:center;margin:4px 0 8px">'+s.board.map(c=>card(c)).join('')+'</div>':'';
 return '<div class="block">'+board+s.result.map(x=>{const back=s.voided||x.amount===x.refund;return '<div class="line'+(back?'':' won')+'"><span class="who">'+esc(x.name)+' <small>'+esc(s.voided?'bets returned':back?'uncalled bet returned':x.hand)+(x.refund&&!back?' · includes '+fmt(x.refund)+' returned':'')+'</small></span><b>+'+fmt(x.amount)+'</b></div>'}).join('')+'</div>'}
function standings(s){
 const rows=s.players.map((p,i)=>({p,i})).sort((a,b)=>b.p.stack-a.p.stack);
 return '<div class="block"><h3>Chips</h3>'+rows.map(({p,i})=>{const mine=i===s.me,note=[p.host?'host':'',p.leaving?'leaving':p.sitting?'sitting out':!p.online?'away':p.missed?'returning, posts big blind':''].filter(Boolean).join(' · '),shown=!tableHidden()&&s.phase==='done'&&p.cards.length?displayCards(p.cards,mine):[];
  const delta=mine&&handDelta&&handDelta.chips?'<b class="'+(handDelta.chips>0?'up':'down')+'">'+(handDelta.chips>0?'+':'−')+fmt(Math.abs(handDelta.chips))+'</b>':'';
  return '<div class="line'+(mine?' me':'')+'"><span class="who">'+esc(p.name)+(mine?' (you)':'')+(note?' <small>'+note+'</small>':'')+'</span>'+(shown.length&&shown[0]!=='XX'?'<span class="cards mini">'+shown.map(c=>card(c)).join('')+'</span>':'')+delta+'<b>'+fmt(p.stack)+'</b></div>'}).join('')+'</div>'}
function lobbyBlock(s){
 let html=(s.host?'<div class="block joincard">'+(joinUrl?qrImage():'')+'<div><div class="small dim">Table code</div><div class="code">'+esc(s.code)+'</div><div class="small dim">'+(joinUrl?'Friends join your hotspot, then scan this.':'Turn on your hotspot and the join QR appears here.')+'</div></div></div>':'')
  +'<div class="block"><h3>'+s.players.length+' of 6 players · '+fmt(s.settings.start)+' chips each</h3>'+s.players.map((p,i)=>'<div class="line'+(i===s.me?' me':'')+'"><span class="who">'+esc(p.name)+(i===s.me?' (you)':'')+(p.host||!p.online?' <small>'+(p.host?'host':'away')+'</small>':'')+'</span></div>').join('')+'</div>';
 if(s.host){const seg=(on,label,action)=>'<button aria-pressed="'+on+'" onclick="'+action+'">'+label+'</button>',casual=s.settings.mode==='casual';
  html+='<div class="block"><div class="setrow"><span>iPad in the middle</span><div class="seg">'+seg(!s.settings.sharedTable,'No',"send('display',{enabled:false})")+seg(!!s.settings.sharedTable,'Yes',"send('display',{enabled:true})")+'</div></div>'
  +(s.hand||s.adjustments?.length?'':'<div class="setrow" style="margin-top:8px"><span>Smallest raise</span><div class="seg">'+seg(!casual,'Standard',"setMode('standard')")+seg(casual,'Call + 1',"setMode('casual')")+'</div></div>')+'</div>'}
 return html}
function setMode(mode){const {start,sb,bb,increase,timer,rebuy,latejoin}=state.settings;return send('settings',{settings:{start,sb,bb,increase,timer,rebuy,latejoin,mode}})}
function restHTML(s){
 const p=s.players[s.me],live=s.phase!=='lobby'&&s.phase!=='done',dealer=s.nextDealer!=null?s.players[s.nextDealer]:null,ready=s.players.filter(x=>x.stack>0&&!x.sitting).length;
 let body=s.phase==='done'?resultBlock(s)+standings(s):live?standings(s):lobbyBlock(s),cta='';
 if(live)cta='<p class="dim">A hand is being played. You are dealt in from the next one.</p>';
 else{
  if(p.stack===0&&s.settings.rebuy)cta+=button('Rebuy '+s.settings.start+' chips',"send('rebuy')",'gold big');
  if(!p.ack)cta+='<p class="small">The host corrected chip balances.</p>'+button('Acknowledge updated balances',"send('ack')",'gold');
  else if(s.pending)cta+='<p class="small dim">'+s.pending+' player(s) still have to accept the corrected balances.</p>';
  const blocked=ready<2||s.pending?'disabled':'',deal=label=>button(label,"send('start')",'primary big',blocked);
  if(ready<2)cta+='<p class="small dim">Needs two players with chips to deal.</p>';
  const sit=button(p.sitting?(p.missed?'Return · post live BB':'Return to table'):'Sit out next hand',"send('sit')",'subtle');
  if(s.canDeal&&s.nextDealer===s.me)cta+='<div class="dealerbox" role="alert"><strong>You\'re the dealer</strong></div>'+sit+deal('Deal the cards');
  else if(s.host)cta+=(dealer?'<p class="small dim">'+esc(dealer.name)+' deals next. As host you can deal too.</p>':'')+sit+deal(s.phase==='done'?'Deal next hand':'Start game');
  else cta+=sit+'<p class="dim" style="padding:8px">'+(dealer?'Waiting for '+esc(dealer.name)+' to deal.':'You are in. Waiting for the host to deal.')+'</p>';
 }
 return '<div class="restbody">'+body+'</div><div class="restcta">'+cta+'</div>'}
function voteHTML(s){if(!s.resetVote)return '';
 return '<div class="votebox"><h3>Reset the game? '+s.resetVote.yes+' of '+s.resetVote.total+' agreed</h3><p class="small">Everyone has to agree within 60 seconds. Bets go back first.</p><div class="row">'+button(s.host?'Cancel':'Keep playing',"send('vote_reset',{approve:false})",'warn')+(s.resetVote.mine?'':button('Approve reset',"send('vote_reset',{approve:true})",'primary'))+'</div></div>'}

// ---------- menu ----------
$('menubtn').onclick=()=>{menuOpen=!menuOpen;render();if(typeof window!=='undefined'&&window.scrollTo)try{window.scrollTo(0,0)}catch{}};
function menuHTML(s){
 const p=s.players[s.me],between=s.phase==='lobby'||s.phase==='done';let html='<h3>'+(s.host?'Host controls':'Your seat')+'</h3>';
 if(!between){
  if(s.host&&!s.resetVote)html+=button('Request reset (unanimous)',"if(confirm('Ask everyone to reset? Every seated player must agree. This hand is refunded.'))send('reset')",'subtle full');
  return html+button(p.leaving?'Cancel leaving':'Leave after hand',"if(state.players[state.me].leaving||confirm('Fold at your next turn and leave after the hand? An all-in hand stays in play.'))send('leave')",'warn full','style="margin-top:8px"');
 }
 if(s.host){
  html+='<p class="small dim">Seats, clockwise round the table. The dealer button stays with its player.</p>'+s.players.map((x,i)=>'<div class="line"><span class="who">'+(i+1)+'. '+esc(x.name)+(x.online?'':' <small>away</small>')+'</span>'+button('↑','moveSeat('+i+',-1)','subtle','aria-label="Move '+esc(x.name)+' earlier" '+(i?'':'disabled'))+button('↓','moveSeat('+i+',1)','subtle','aria-label="Move '+esc(x.name)+' later" '+(i<s.players.length-1?'':'disabled'))+'</div>').join('');
  html+='<details><summary>Fix chips, change host, remove a player</summary>'+button('Adjust own chips','adjustStack('+s.me+')','subtle full')+s.players.map((x,i)=>({x,i})).filter(a=>a.i!==s.me).map(a=>'<div class="row wrap small" style="margin-top:10px"><strong style="flex:1 1 100%">'+esc(a.x.name)+'</strong>'+(a.x.online?button('Make host',"if(confirm('Transfer host control?'))send('transfer',{seat:"+a.i+"})",'subtle'):'')+(a.x.away&&!a.x.sitting?button('Sit out',"send('sit',{seat:"+a.i+"})",'subtle'):'')+button('Adjust chips','adjustStack('+a.i+')','subtle')+button('Kick',"if(confirm('Kick this player? Their chip balance will be preserved.'))send('kick',{seat:"+a.i+"})",'warn')+'</div>').join('')+'</details>';
  if(s.departed?.length)html+='<h3 style="margin-top:12px">Left the table</h3>'+s.departed.map((a,i)=>'<div class="line"><span class="who">'+esc(a.name)+' <small>'+fmt(a.stack)+' chips · '+(a.kicked?'kicked':'can return')+'</small></span>'+(a.kicked?button('Allow return',"send('unkick',{seat:"+i+"})",'subtle'):'')+'</div>').join('');
  html+=button('Reset session',"if(confirm('Reset session? Everyone goes back to the starting stack. Players stay seated and the old standings are saved.'))send('reset')",'warn full','style="margin-top:10px"');
 }else if(s.hostAway)html+=button('Take over hosting',"if(confirm('The host has been offline for 60 seconds. Take over hosting?'))send('transfer')",'subtle full');
 return html+button('Leave table',"if(confirm('Leave the table? Your current chips are saved.'))send('leave')",'warn full','style="margin-top:8px"')}
function adjustStack(i){
 const p=state.players[i];if(!p)return;
 const value=prompt('Set new chip balance for '+p.name,p.stack);
 if(value===null)return;
 if(!/^\d+$/.test(value.trim())){showError('Enter a whole nonnegative number of chips.');return}
 const reason=prompt('Reason for correction (visible to everyone)','Table correction');
 if(reason===null||!reason.trim())return;
 if(confirm('Set '+p.name+' from '+p.stack+' to '+value+' chips? Everyone will need to acknowledge.'))send('adjust',{seat:i,stack:Number(value),reason:reason.trim()});
}
function moveSeat(i,d){if(!state)return;const o=state.players.map((_,k)=>k),j=i+d;if(j<0||j>=o.length)return;[o[i],o[j]]=[o[j],o[i]];send('seats',{order:o})}
function configure(e){e.preventDefault();send('settings',{settings:{start:Number($('starting').value),sb:Number($('smallblind').value),bb:Number($('bigblind').value),increase:Number($('increase').value),timer:Number($('timer').value),rebuy:$('rebuy').checked,mode:$('mode').value,latejoin:$('latejoin').checked}})}
$('settingsform').onsubmit=configure;
$('displaytoggle').onclick=()=>{if(state?.host)return send('display',{enabled:!state.settings.sharedTable})};
$('tabletoggle').onclick=()=>{showTable=!showTable;savePref('trainPokerShowTable',showTable?'1':'0');lastBoardKey='';render()};
$('vibrationtoggle').onclick=()=>{if(typeof navigator==='undefined'||typeof navigator.vibrate!=='function'){showError('This phone\'s browser cannot vibrate. The gold bar still shows your turn.');return}vibrationOn=!vibrationOn;savePref('trainPokerVibrate',vibrationOn?'1':'0');if(vibrationOn)try{navigator.vibrate(35)}catch{}syncPrefs()};
function syncPrefs(){
 setText('tabletoggle','Show the table on my phone: '+(showTable?'on':'off'));$('tabletoggle').setAttribute('aria-pressed',String(showTable));
 setText('vibrationtoggle','Buzz on my turn: '+(vibrationOn?'on':'off'));$('vibrationtoggle').setAttribute('aria-pressed',String(vibrationOn));
 setText('soundtoggle','Sound: '+(soundOn?'on':'off'));for(const id of ['soundtoggle','soundquick'])$(id).setAttribute('aria-pressed',String(soundOn));
 $('soundquick').setAttribute('aria-label','Sound '+(soundOn?'on':'off'));$('soundwave').setAttribute('d',soundOn?'M16 9a4.5 4.5 0 0 1 0 6M19 6a9 9 0 0 1 0 12':'M17 9l5 6M22 9l-5 6');
}
function playTurnSound(){
 if(!soundOn||!audio||audio.state!=='running')return;
 try{const osc=audio.createOscillator(),gain=audio.createGain(),now=audio.currentTime;osc.type='sine';osc.frequency.setValueAtTime(660,now);osc.frequency.setValueAtTime(880,now+.09);gain.gain.setValueAtTime(.0001,now);gain.gain.exponentialRampToValueAtTime(.045,now+.025);gain.gain.exponentialRampToValueAtTime(.0001,now+.20);osc.connect(gain);gain.connect(audio.destination);osc.start(now);osc.stop(now+.21)}catch{}
}
async function toggleSound(){
 if(soundOn){soundOn=false}
 else{
  try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error('unsupported');audio=audio||new AC();await audio.resume();soundOn=audio.state==='running';if(!soundOn)throw Error('unsupported');playTurnSound()}catch{soundOn=false;showError('Sound is unavailable in this browser. The gold bar still shows your turn.')}
 }
 if(typeof TPSound!=='undefined')TPSound.enable(soundOn);
 syncPrefs();
}
$('soundtoggle').onclick=toggleSound;$('soundquick').onclick=toggleSound;
syncPrefs();

// Join QR. The host plays at 127.0.0.1, which nobody else can open, so ask the engine for the hotspot address.
function qrImage(){return '<img alt="Scan to join this table" src="/invite.svg?token='+encodeURIComponent(token)+'&for='+encodeURIComponent(joinUrl)+'">'}
async function loadInvite(){if(!token||!state||state.me===null||document.hidden)return;const inLobby=state.phase==='lobby';if(!menuOpen&&!inLobby)return;let url='';try{url=(await req('/invite?token='+encodeURIComponent(token))).joinUrl||''}catch{}if(url!==joinUrl){joinUrl=url;render()}}

// ---------- render ----------
function renderRecords(s){
 $('history').innerHTML=s.logs.filter(x=>!tableHidden()||!(/^(Flop|Turn|River):/.test(x))).slice().reverse().map(x=>'<div>'+esc(x)+'</div>').join('');
 $('sessionhistory').innerHTML=(s.history||[]).slice().reverse().map(h=>'<div class="historyhand"><strong>Hand '+h.hand+' · '+h.pot+' chips</strong><div>'+h.result.map(x=>esc(x.name)+' +'+x.amount).join(' · ')+'</div></div>').join('')||'<div class="small dim">No completed hands yet.</div>';
 const boundary=s.phase==='lobby'||s.phase==='done';
 const ledgerRow=x=>'<div class="row between-row small wrap" style="margin-top:8px;overflow-wrap:anywhere"><strong>'+esc(x.name)+'</strong><span>Stack '+x.stack+' · '+(x.bought===null||x.bought===undefined?'prior buy-in untracked':'Bought '+x.bought+(boundary||x.net!==undefined?' · Poker net '+((x.net??(x.stack-x.bought-(x.admin_delta||0)))>=0?'+':'')+(x.net??(x.stack-x.bought-(x.admin_delta||0))):''))+(x.admin_delta?' · Manual '+(x.admin_delta>0?'+':'')+x.admin_delta:'')+'</span></div>';
 const adjusted=a=>'<p class="small">'+esc(a.host)+' changed '+esc(a.name)+': '+a.before+' → '+a.after+' ('+esc(a.reason)+')</p>';
 $('ledger').innerHTML='<p><strong>Current session</strong></p>'+[...s.players,...(s.retired||[])].map(ledgerRow).join('');
 $('adjustments').innerHTML=(s.adjustments||[]).slice().reverse().map(adjusted).join('');
 $('previous').innerHTML=(s.previous||[]).slice().reverse().map(x=>'<hr style="border:0;border-top:1px solid #405b4a"><p><strong>Session '+x.session+' · '+x.hands+' hands</strong></p>'+x.players.map(ledgerRow).join('')+(x.adjustments||[]).map(adjusted).join('')).join('');
}
function renderMenu(s){
 setText('handlabel','Session '+s.session+' · '+(s.hand?'Hand '+s.hand:'Lobby'));setText('blindlabel',(s.settings.mode==='casual'?'Casual':'Standard')+' · Blinds '+s.sb+' / '+s.bb);
 $('displaypanel').classList.toggle('hide',!s.host);setText('displayinfo',s.settings.sharedTable?'The iPad shows the table. Phones show only your own hand. Turn this off if the iPad dies; the hand carries on.':'Phones show the whole table. With an iPad open at /table, turn this on so phones show only your own hand.');setText('displaytoggle',s.settings.sharedTable?'Switch to phone-only mode':'Enable shared table mode');
 setText('tablecode',s.code);setText('recoverykey',s.recovery);
 const local=location.hostname==='localhost'||location.hostname==='127.0.0.1';setText('url',joinUrl?joinUrl.split('/?')[0]:local?'Friends: use the hotspot gateway address (Router in Wi-Fi settings) + :'+(location.port||'8765'):location.origin);setHTML('inviteqr',joinUrl?'<div class="joincard" style="margin:6px 0">'+qrImage()+'</div>':'');
 $('settingspanel').classList.toggle('hide',!s.host||s.phase!=='lobby');
 if(lastSetting!==JSON.stringify(s.settings)){lastSetting=JSON.stringify(s.settings);$('starting').value=s.settings.start;$('smallblind').value=s.settings.sb;$('bigblind').value=s.settings.bb;$('increase').value=s.settings.increase;$('timer').value=s.settings.timer;$('rebuy').checked=s.settings.rebuy;$('mode').value=s.settings.mode||'standard';$('latejoin').checked=!!s.settings.latejoin}
 renderRecords(s);
 const html=menuHTML(s);if(html!==lastMenu){const box=$('menupanel'),opened=box.querySelector('details')?.open;box.innerHTML=html;if(opened&&box.querySelector('details'))box.querySelector('details').open=true;lastMenu=html}
}
function render(){
 const s=state,seated=!!s&&s.me!==null,g=$('game').classList;
 $('join').classList.toggle('hide',seated);g.toggle('hide',!seated);$('brand').classList.toggle('hide',seated&&!menuOpen);
 if(!seated){cardsHidden=true;for(const id of ['privatecards','top','bottom','actionpanel','menupanel','board','eventline'])setHTML(id,'');lastControl=lastMenu=lastEventKey=lastBoardKey=lastPrivateKey='';peek=menuOpen=raiseOpen=false;lastBoardCards=[];return}
 const inHand=playing(s),handKey=s.session+'|'+s.hand;if(handKey!==menuHand){menuHand=handKey;menuOpen=false;$('brand').classList.add('hide')}
 g.toggle('menu',menuOpen);g.toggle('focus',inHand&&!menuOpen);g.toggle('rest',!inHand&&!menuOpen);g.toggle('shared-mode',tableHidden());g.toggle('nocards',s.players[s.me].folded);
 setText('menubtn',menuOpen?'Back to game':'Menu');$('menubtn').setAttribute('aria-pressed',String(menuOpen));
 syncPrefs();renderTurn(s);renderPrivate(s);renderTable(s);renderMenu(s);renderPlay(s);
 if(typeof TPPhone!=='undefined')TPPhone.render(s);
 const html=inHand?'<p class="guide">'+esc(guideText(s))+'</p>'+voteHTML(s):restHTML(s);
 if(html!==lastControl){const scroller=$('actionpanel').querySelector('.restbody'),at=scroller?.scrollTop||0;$('actionpanel').innerHTML=html;lastControl=html;if(at){const next=$('actionpanel').querySelector('.restbody');if(next)next.scrollTop=at}}
}

// ---------- staying in the game ----------
// The phone's Back gesture closes the sheet or menu instead of leaving the table; a second Back leaves.
function guardBack(){if(typeof history!=='undefined'&&history.pushState&&!history.state?.tp)try{history.pushState({tp:1},'')}catch{}}
window.addEventListener('popstate',()=>{if(!state||state.me===null)return;if(raiseOpen||menuOpen){raiseOpen=menuOpen=false;render();guardBack();return}showError('Go back once more to leave the page. Your seat is kept.');setTimeout(guardBack,3000)});
// Keep the screen awake while seated. Browsers allow this only on the host phone (localhost is a secure page).
let wake=null;async function keepAwake(){if(wake||document.hidden||!state||state.me===null||typeof navigator==='undefined'||!navigator.wakeLock)return;try{wake=await navigator.wakeLock.request('screen');wake.addEventListener('release',()=>{wake=null})}catch{wake=null}}
poll();setInterval(poll,700);setInterval(()=>{loadInvite();keepAwake()},2500);
document.addEventListener('visibilitychange',()=>{if(document.hidden){catchingUp=true;coverCards()}else poll()});
window.addEventListener('pagehide',()=>{catchingUp=true;coverCards()});
</script><script src="/fx/phone.js"></script></body></html>"""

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
/* V7: canvas table (fx). The DOM table stays underneath for screen readers and as the fallback. */
#fxcanvas{position:absolute;inset:0;display:none;z-index:1}.fx #fxcanvas{display:block}.fx .felt{background:#14110e;border-color:#14110e;box-shadow:none;min-height:min(80vh,620px)}.fx .felt>:not(#fxcanvas){opacity:0;pointer-events:none}
</style></head><body><main id="main">
<header><div><h1>TRAIN POKER · TABLE</h1><small id="hand">Connecting to the game</small></div><div class="header-right"><span id="connection" class="badge off">Connecting…</span><button id="soundtoggle" class="table-btn" type="button" aria-pressed="false">Sound off</button><button id="invitetoggle" class="table-btn" type="button" aria-expanded="false" aria-controls="invitepanel">Show invite</button><a href="/">Player view</a></div></header>
<div class="felt"><canvas id="fxcanvas" aria-hidden="true"></canvas><div id="allinsplash" class="allin-splash" aria-hidden="true"><strong>ALL IN</strong><span id="allinplayer"></span></div><div class="seats" id="top"></div>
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
const fxOn=()=>typeof TPTable!=='undefined'&&!!TPTable.attached;
function animateClass(el,cl,duration){if(!realDOM||reduced()||!el||fxOn())return;el.classList.remove(cl);void el.offsetWidth;el.classList.add(cl);setTimeout(()=>el.classList.remove(cl),duration)}
function seatNode(i){return $('table-seat-'+i)}
function stillHand(session,hand){return connected&&!document.hidden&&snapshot&&snapshot.session===session&&snapshot.hand===hand}
function chipFlight(from,to,delay=0,s= snapshot){if(!realDOM||reduced()||!from||!to||!s||fxOn())return;const a=from.getBoundingClientRect(),b=to.getBoundingClientRect(),x=a.left+a.width/2,y=a.top+a.height/2,dx=b.left+b.width/2-x,dy=b.top+b.height/2-y;
 const chip=document.createElement('i');chip.className='chip-flight';chip.setAttribute('aria-hidden','true');for(const [k,v] of Object.entries({x:x+'px',y:y+'px',dx:dx+'px',dy:dy+'px','chip-delay':delay+'ms'}))chip.style.setProperty('--'+k,v);document.body.appendChild(chip);setTimeout(()=>chip.remove(),delay+480)}
function playSound(type){if(fxOn()||!soundOn||!audio||audio.state!=='running'||document.hidden)return;try{const notes=type==='win'?[392,523,659]:type==='allin'?[294,392]:type==='chip'?[620,250]:type==='card'?[490]:[375];const t=audio.currentTime;notes.forEach((hz,i)=>{const o=audio.createOscillator(),g=audio.createGain(),start=t+i*.065;o.type='sine';o.frequency.value=hz;g.gain.setValueAtTime(.0001,start);g.gain.exponentialRampToValueAtTime(.065,start+.012);g.gain.exponentialRampToValueAtTime(.0001,start+.095);o.connect(g);g.connect(audio.destination);o.start(start);o.stop(start+.1)})}catch{}}
async function toggleSound(){if(soundOn){soundOn=false;try{await audio?.suspend()}catch{}}else{try{const AC=hasWindow&&(window.AudioContext||window.webkitAudioContext);if(!AC)throw Error();audio=audio||new AC();await audio.resume();soundOn=audio.state==='running';if(soundOn)playSound('card')}catch{soundOn=false}}
 if(typeof TPSound!=='undefined')await TPSound.enable(soundOn);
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
 if(fxOn())TPTable.update(s,fresh);
}
async function poll(){if(busy)return;busy=true;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),3000);try{const r=await fetch('/table/state',{signal:controller.signal,cache:'no-store',credentials:'omit'});if(!r.ok)throw Error('unavailable');const s=await r.json();const fresh=!!(connected&&caughtUp&&!document.hidden&&snapshot&&snapshot.session===s.session);connected=true;caughtUp=!document.hidden;text('connection','LAN connected');$('connection').className='badge';$('main').classList.remove('fade');render(s,fresh)}catch{connected=false;caughtUp=false;text('connection','Reconnecting…');$('connection').className='badge off';$('main').classList.add('fade');text('turn-title','Connection lost · awaiting live state')}finally{clearTimeout(timeout);busy=false}}
document.addEventListener('visibilitychange',()=>{caughtUp=false;if(document.hidden){if(inviteOpen)closeInvite()}else poll()});poll();setInterval(poll,500);
</script><script src="/fx/table.js"></script><script>if(window.TPTable){document.getElementById('main').classList.add('fx');TPTable.attach(document.getElementById('fxcanvas'))}</script></body></html>
"""

# --- FX BEGIN (optional visual layer: canvas animation, synthesised sound, phone gestures) ---
# Served as separate scripts so every page still works, and the tests still run, without them.
SOUND_FX_JS=r"""/* Train Poker sound kit: every sound is synthesised offline with WebAudio (no files, no network).
   Muted until a page turns it on from a user gesture. */
(function(){
'use strict';
var ac=null,on=false,master=null,noiseBuf=null;
function ctx(){if(!ac){var AC=window.AudioContext||window.webkitAudioContext;if(!AC)return null;ac=new AC();master=ac.createGain();master.gain.value=.9;var comp=ac.createDynamicsCompressor();master.connect(comp);comp.connect(ac.destination);
 noiseBuf=ac.createBuffer(1,ac.sampleRate,ac.sampleRate);var d=noiseBuf.getChannelData(0);for(var i=0;i<d.length;i++)d[i]=Math.random()*2-1}return ac}
function live(){return on&&ac&&ac.state==='running'&&!document.hidden}
function noise(t,len,type,freq,q,gain,attack){var s=ac.createBufferSource(),f=ac.createBiquadFilter(),g=ac.createGain();s.buffer=noiseBuf;s.loopStart=Math.random()*.5;
 f.type=type;f.frequency.setValueAtTime(freq,t);f.Q.value=q;g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(gain,t+(attack||.002));g.gain.exponentialRampToValueAtTime(.0001,t+len);
 s.connect(f);f.connect(g);g.connect(master);s.start(t,Math.random()*.5);s.stop(t+len+.02);return f}
function tone(t,len,type,f0,f1,gain,attack){var o=ac.createOscillator(),g=ac.createGain();o.type=type;o.frequency.setValueAtTime(f0,t);if(f1)o.frequency.exponentialRampToValueAtTime(f1,t+len);
 g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(gain,t+(attack||.003));g.gain.exponentialRampToValueAtTime(.0001,t+len);o.connect(g);g.connect(master);o.start(t);o.stop(t+len+.02)}
var kit={
 clack:function(power,delay){if(!live())return;var t=ac.currentTime+(delay||0),p=Math.max(.15,Math.min(1,power||.5));
  noise(t,.035,'bandpass',2600+Math.random()*2200,6,.35*p);tone(t,.05,'sine',3100+Math.random()*900,2400,.06*p);noise(t+.006,.02,'highpass',5000,1,.12*p)},
 rattle:function(n,power){if(!live())return;for(var i=0;i<n;i++)kit.clack((power||.5)*(1-i/n*.6),i*.028+Math.random()*.012)},
 slide:function(power){if(!live())return;var t=ac.currentTime,f=noise(t,.22,'lowpass',2600,1,.18*(power||.6),.03);f.frequency.exponentialRampToValueAtTime(700,t+.2)},
 flip:function(){if(!live())return;var t=ac.currentTime;noise(t,.05,'highpass',1800,1,.3);tone(t,.07,'sine',180,90,.18)},
 riffle:function(){if(!live())return;var t=ac.currentTime;for(var i=0;i<34;i++){var u=i/34,at=t+.6*(1-Math.pow(1-u,1.6));noise(at,.018,'bandpass',3200+u*1400,3,.16)}noise(t+.62,.12,'lowpass',900,1,.3)},
 knock:function(){if(!live())return;var t=ac.currentTime;[0,.13].forEach(function(d){tone(t+d,.14,'sine',150,55,.55);noise(t+d,.06,'lowpass',500,1,.35)})},
 puck:function(){if(!live())return;var t=ac.currentTime;noise(t,.18,'lowpass',1200,1,.12,.04);tone(t+.16,.06,'sine',900,600,.1)},
 allin:function(){if(!live())return;var t=ac.currentTime;tone(t,1.1,'sine',110,40,.5,.01);tone(t,.9,'triangle',220,110,.12,.02);noise(t,.8,'lowpass',400,1,.2,.05)},
 win:function(){if(!live())return;var t=ac.currentTime;[523,659,784,1047].forEach(function(f,i){tone(t+i*.11,.7,'triangle',f,0,.12,.01)})},
 turn:function(){if(!live())return;var t=ac.currentTime;tone(t,.12,'sine',660,0,.06);tone(t+.09,.14,'sine',880,0,.06)},
 enabled:function(){return on},
 enable:function(v){if(!v){on=false;return Promise.resolve(false)}var a=ctx();if(!a)return Promise.resolve(false);return a.resume().then(function(){on=a.state==='running';return on},function(){on=false;return false})}
};
window.TPSound=kit;
})();
"""
TABLE_FX_JS=r"""/* Train Poker iPad table FX. Draws the shared table on a canvas from public /table/state
   snapshots: shuffle and deal, five face-down board cards opened street by street, dealer and
   blind pucks, chips with 2.5D physics, folds into the muck, showdown and payouts.
   Display only: it never sends anything and never delays the game. Stale or reconnected
   snapshots are drawn instantly, never animated as new events. */
(function(){
'use strict';
var DENOMS=[{v:5000,face:'#b85d17',rim:'#ffe2b8',ink:'#fff'},{v:1000,face:'#e2b52f',rim:'#3a2a05',ink:'#2a1d00'},{v:500,face:'#6b3fa0',rim:'#efe6ff',ink:'#fff'},
 {v:100,face:'#1f2023',rim:'#efe3bf',ink:'#efe3bf'},{v:25,face:'#1d7a49',rim:'#f4f0e4',ink:'#fff'},{v:5,face:'#c0392b',rim:'#f8efe2',ink:'#fff'},{v:1,face:'#f1ede3',rim:'#2f5fb3',ink:'#1d2b45'}];
var VW=1200,VH=740,CX=600,CY=392,RX=430,RY=232,CW=62,CH=88,CR=19,TILT=.8,THICK=4,G=1500,PACE=1.3;
var S={flight:.95,stagger:.11,bounce:.42,keep:.5,friction:6,slow:.32};
var DECK={x:CX-132,y:CY-118},MUCK={x:CX+132,y:CY-118},POT={x:CX,y:CY+82},STREETS={preflop:0,flop:1,turn:2,river:3};
var SIX=[90,145,215,270,325,35],F='Inter,system-ui,-apple-system,sans-serif',SUIT={s:'\u2660',h:'\u2665',d:'\u2666',c:'\u2663'};
var canvas,ctx,dpr=1,cw=0,chh=0,scale=1,offx=0,offy=0,raf=0,last=0;
var sc={seats:[],cards:[],chips:[],pucks:[],parts:[],queue:[],wait:0,clock:0,slow:1,shake:0,banner:null,strip:null,s:null,
 lastId:0,qStreet:0,qBoard:0,qDone:false,hand:null,session:null};
function reduced(){return window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches}
function snd(n){var k=window.TPSound;if(k&&k[n])k[n].apply(k,[].slice.call(arguments,1))}
function rnd(a,b){return a+Math.random()*(b-a)}
function ease(t){return 1-Math.pow(1-t,3)}
function fmt(n){return Number(n).toLocaleString('en-IN')}
function breakdown(a){var out=[];DENOMS.forEach(function(d){var n=Math.floor(a/d.v);a-=n*d.v;while(n-->0)out.push(d)});return out}
function angles(n){return n===6?SIX:Array.from({length:n},function(_,i){return 90+i*360/n})}
function pt(i,fx,fy,da){var n=sc.seats.length||1,a=(angles(n)[i]+(da||0))*Math.PI/180;return {x:CX+RX*fx*Math.cos(a),y:CY+RY*fy*Math.sin(a)}}
function seatPt(i){return pt(i,1.13,1.17)}function handPt(i){return pt(i,.86,.84)}function betPt(i){return pt(i,.57,.53)}
function boardPt(i){return {x:CX+(i-2)*(CW+10),y:CY-6}}
function seatOf(name){var s=sc.s;return s?s.players.findIndex(function(p){return p.name===name}):-1}
function tween(x1,y1,dur,delay,arc,rot1,spin){return {x0:null,x1:x1,y1:y1,dur:Math.max(.001,dur*PACE),t:-delay*PACE,arc:arc||0,rot1:rot1||0,spin:spin||0}}
function enqueue(fn){sc.queue.push(fn)}

// ---------- scene from a snapshot (no animation) ----------
function syncSeats(s){
 var old=sc.seats;sc.seats=s.players.map(function(p,i){var o=old.find(function(x){return x.name===p.name})||{};return {name:p.name,x:o.x,y:o.y}});
 sc.seats.forEach(function(q,i){var t=seatPt(i);if(q.x===undefined){q.x=t.x;q.y=t.y}});
}
function hole(i,k,face){var h=handPt(i),o=face?33:15;return {kind:'hole',owner:i,x:h.x+(k?o:-o),y:h.y-(face?6:0),z:0,rot:k?.06:-.06,face:!!face,label:face||'',big:!!face}}
function pile(owner,amount,base,neat){breakdown(amount).forEach(function(d,k){sc.chips.push({d:d,owner:owner,x:base.x+(neat?0:rnd(-14,14)),y:base.y+(neat?0:rnd(-10,10)),z:0,level:neat?0:k%6,state:'rest',wob:0,ph:0})});if(neat)restack(owner,base)}
function snap(s){
 sc.queue=[];sc.wait=0;sc.cards=[];sc.chips=[];sc.parts=[];sc.banner=null;sc.session=s.session;sc.hand=s.hand;
 var latest=s.actionEvents[s.actionEvents.length-1];sc.lastId=latest?latest.id:0;
 sc.qStreet=STREETS[s.phase]!==undefined?STREETS[s.phase]:3;sc.qBoard=s.board.length;sc.qDone=s.phase==='done';
 if(s.phase!=='lobby'&&s.hand){
  s.players.forEach(function(p,i){if(!p.inhand)return;
   if(p.folded){for(var k=0;k<2;k++)sc.cards.push({kind:'muck',x:MUCK.x+rnd(-20,20),y:MUCK.y+rnd(-24,24),z:0,rot:rnd(-1.3,1.3),face:false})}
   else{var shown=p.shownCards||[];sc.cards.push(hole(i,0,shown[0]),hole(i,1,shown[1]))}});
  for(var b=0;b<5;b++){var q=boardPt(b),lab=s.board[b];sc.cards.push({kind:'board',x:q.x,y:q.y,z:0,rot:0,face:!!lab,label:lab||'',flip:lab?1:0})}
  var bets=0;s.players.forEach(function(p,i){if(p.bet>0&&s.phase!=='done'){pile(i,p.bet,betPt(i));bets+=p.bet}});
  if(s.phase!=='done'&&s.pot-bets>0)pile('pot',s.pot-bets,POT,true);
 }
 placePucks(s,true);setStrip(s);
}
function setStrip(s){
 var e=s.actionEvents[s.actionEvents.length-1];
 sc.strip=s.phase==='lobby'?{title:'Waiting for the host to deal',tone:'gold'}:s.phase==='done'?winText(s):e?{title:said(e),tone:tone(e)}:{title:'Hand '+s.hand,tone:'gold'};
}
function placePucks(s,instant){
 var d=s.players.findIndex(function(p){return p.dealer}),sb=s.players.findIndex(function(p){return p.blind==='SB'}),bb=s.players.findIndex(function(p){return p.blind==='BB'});
 if(s.phase==='lobby'||d<0){sc.pucks=[];return}
 [['D',d,0],['SB',sb,1],['BB',bb,2]].forEach(function(r){var k=sc.pucks.find(function(x){return x.t===r[0]});
  if(r[1]<0){sc.pucks=sc.pucks.filter(function(x){return x!==k});return}
  var t=pt(r[1],.8,.78,r[2]===0?13:-13);if(r[0]==='BB'&&r[1]===sb)t=pt(r[1],.8,.78,-24);if(r[0]==='SB'&&r[1]===d)t=pt(r[1],.8,.78,24);
  if(!k){k={t:r[0],x:instant?t.x:DECK.x,y:instant?t.y:DECK.y};sc.pucks.push(k)}k.tx=t.x;k.ty=t.y;if(instant){k.x=t.x;k.y=t.y}});
}

// ---------- chips ----------
function owned(o){return sc.chips.filter(function(c){return c.owner===o})}
function restack(owner,base){
 var chips=owned(owner).sort(function(a,b){return b.d.v-a.d.v}),cols=[],col=null,per=owner==='pot'?7:3;
 chips.forEach(function(c){if(!col||col.d!==c.d||col.list.length>=10){col={d:c.d,list:[]};cols.push(col)}col.list.push(c)});
 cols.forEach(function(cl,ci){var row=Math.floor(ci/per),inRow=Math.min(per,cols.length-row*per),k=ci-row*per;
  cl.list.forEach(function(c,li){c.tx=base.x+(k-(inRow-1)/2)*(CR*2+3)+row*12;c.ty=base.y+row*26;c.tl=li})});
}
function throwChips(i,amount,power){
 var from=handPt(i),to=betPt(i),T=S.flight*PACE/(power||1),n0=owned(i).length;
 breakdown(amount).forEach(function(d,k){var tx=to.x+rnd(-16,16),ty=to.y+rnd(-12,12),lx=from.x+(tx-from.x)*.82,ly=from.y+(ty-from.y)*.82,z0=34;
  sc.chips.push({d:d,owner:i,x:from.x,y:from.y,z:z0,vx:(lx-from.x)/T,vy:(ly-from.y)/T,vz:(G*T*T/2-z0)/T,state:'fly',delay:k*S.stagger*PACE,wob:0,ph:rnd(0,6),level:0,lvl0:n0+k})});
 return S.flight*PACE+breakdown(amount).length*S.stagger*PACE+.5;
}
function moveChips(owner,chips,base,arc,dur){
 chips.forEach(function(c){c.owner=owner;c.y-=c.level*THICK;c.level=0});restack(owner,base);
 chips.forEach(function(c,k){c.state='move';c.tw=tween(c.tx,c.ty-c.tl*THICK,dur||.6,k*.018,arc,0)});
}
function collect(){var bets=sc.chips.filter(function(c){return typeof c.owner==='number'});if(!bets.length)return 0;
 moveChips('pot',bets.concat(owned('pot')),POT,8);snd('rattle',Math.min(10,bets.length),.5);return .9*PACE}

// ---------- cards ----------
function reveal(from,n,labels){var list=sc.cards.filter(function(c){return c.kind==='board'});
 list.forEach(function(c,i){if(i>=from&&i<from+n&&labels[i]){c.label=labels[i];c.flip=0;c.flipDelay=(.35+(i-from)*.38)*PACE;c.flipDur=.42*PACE}});
 return (.35+n*.38+.6)*PACE}
function fold(i){var m=sc.cards.filter(function(c){return c.kind==='muck'}).length;
 sc.cards.forEach(function(c,k){if(c.owner!==i||c.kind!=='hole')return;c.kind='muck';m++;c.tw=tween(MUCK.x+rnd(-22,22),MUCK.y+rnd(-26,26)-m*.6,1.25,k%2*.12,95,rnd(-1.3,1.3),Math.PI*3)});
 return 1.6*PACE}

// ---------- banners (no timers: the big card shrinks into a strip that stays until the next event) ----------
function said(e){var a=e.action,n=e.name.toUpperCase();if(e.allIn||a==='All in')return n+' IS ALL IN'+(e.paid?' \u00b7 '+fmt(e.paid):'');if(a==='Fold')return n+' FOLDS';if(a==='Check')return n+' CHECKS';
 if(a.indexOf('Call ')===0)return n+' CALLS '+fmt(+a.slice(5));if(a.indexOf('Raise to ')===0)return n+' RAISES TO '+fmt(+a.slice(9));return n+' \u00b7 '+a.toUpperCase()}
function tone(e){return e.allIn||e.action==='All in'?'gold':e.action==='Fold'?'red':e.action==='Check'||e.action.indexOf('Call')===0?'green':'gold'}
function winText(s){if(s.voided)return {title:'HAND VOIDED \u00b7 BETS RETURNED',tone:'red'};var w=s.result.filter(function(r){return r.amount>r.refund});
 if(!w.length&&s.result.length)w=s.result;if(!w.length)return {title:'HAND COMPLETE',tone:'gold'};
 return {title:(w.length>1?'SPLIT POT \u00b7 ':'')+w.map(function(r){return r.name.toUpperCase()+' WINS '+fmt(r.amount)}).join(' \u00b7 '),sub:w.map(function(r){return r.hand}).join(' \u00b7 '),tone:'gold'}}
function nextUp(s){if(s.turn===null||s.turn===undefined||s.paused||s.phase==='done')return 'Pot '+fmt(s.pot);var p=s.players[s.turn],top=Math.max.apply(null,s.players.map(function(q){return q.bet})),due=Math.min(p.stack,top-p.bet);
 return p.name+"'s turn \u00b7 "+(due>0?'to call '+fmt(due):'check or bet')+' \u00b7 Pot '+fmt(s.pot)}
function announce(b,actor,big){sc.banner={title:b.title,sub:b.sub||'',tone:b.tone,actor:actor,t:0,big:(big||2.4)*PACE};sc.strip={title:b.title,tone:b.tone}}

// ---------- queued storyboard ----------
function newHandSteps(s){
 enqueue(function(){var any=sc.cards.length+sc.chips.length;sc.cards.forEach(function(c){c.kind='sweep';c.face=false;c.flip=undefined;c.tw=tween(DECK.x,DECK.y,.5,rnd(0,.15),20,0,.3)});
  sc.chips.forEach(function(c){c.state='fade'});sc.banner=null;if(any)snd('slide',.5);return any?.75*PACE:0});
 enqueue(function(){sc.cards=[];sc.chips=sc.chips.filter(function(c){return c.state!=='fade'});placePucks(s,false);snd('puck');
  var d=s.players.find(function(p){return p.dealer});announce({title:'HAND '+s.hand,sub:(d?d.name+' deals \u00b7 ':'')+'Blinds '+fmt(s.sb)+' / '+fmt(s.bb),tone:'gold'},undefined,1.6);return .7*PACE});
 enqueue(function(){for(var i=0;i<14;i++){var side=i%2?1:-1,k=i>>1,c={kind:'shuffle',x:DECK.x,y:DECK.y-i*.7,z:0,rot:0,face:false,done:'remove'};
   c.tw=tween(DECK.x+side*48,DECK.y-k*1.2,.3,i*.012,10,side*.14);c.queue=[tween(DECK.x+rnd(-2,2),DECK.y-i*.7,.16,(.28+(k*2+(side>0?1:0))*.05),16,rnd(-.03,.03))];sc.cards.push(c)}
  setTimeout(function(){snd('riffle')},400*PACE);return 1.55*PACE});
 enqueue(function(){var d=s.players.findIndex(function(p){return p.dealer}),n=s.players.length,order=[];
  for(var j=1;j<=n;j++){var i=(d+j)%n;if(s.players[i].inhand)order.push(i)}
  var gap=.13,t=0;for(var r=0;r<2;r++)order.forEach(function(i){var h=handPt(i),c={kind:'hole',owner:i,x:DECK.x,y:DECK.y,z:0,rot:.5,face:false};
   c.tw=tween(h.x+(r?15:-15),h.y,.36,t,12,r?.06:-.06,rnd(.8,1.6));c.sound=true;sc.cards.push(c);t+=gap});
  for(var b=0;b<5;b++){var q=boardPt(b),c={kind:'board',x:DECK.x,y:DECK.y,z:0,rot:.3,face:false,label:'',flip:0};c.tw=tween(q.x,q.y,.34,t+.25+b*.12,8,0,.4);c.sound=true;sc.cards.push(c)}
  return (t+.25+5*.12+.5)*PACE});
 enqueue(function(){var t=0;s.players.forEach(function(p,i){if(p.blind==='SB'&&p.inhand)t=Math.max(t,throwChips(i,Math.min(s.sb,p.bet+p.stack),.9));
   if(p.blind==='BB'&&p.inhand)t=Math.max(t,throwChips(i,Math.min(s.bb,p.bet+p.stack),.9))});return t});
 sc.qStreet=0;sc.qBoard=0;sc.qDone=false;sc.hand=s.hand;
}
function streetSteps(to,s){
 while(sc.qStreet<to){sc.qStreet++;var k=sc.qStreet,from=k===1?0:k+1,n=k===1?3:1,board=s.board.slice(),name=['','THE FLOP','THE TURN','THE RIVER'][k];
  sc.qBoard=from+n;
  enqueue(function(){return collect()});
  enqueue((function(from,n,board,name){return function(){var t=reveal(from,n,board);announce({title:name,sub:board.slice(0,from+n).map(cardText).join('  '),tone:'gold'},undefined,2.2);return t}})(from,n,board,name));
 }
}
function cardText(c){return (c[0]==='T'?'10':c[0])+SUIT[c[1]]}
function eventSteps(s){
 s.actionEvents.forEach(function(e,idx){
  if(e.id<=sc.lastId||e.session!==s.session||e.hand!==s.hand)return;sc.lastId=e.id;
  if(e.street&&STREETS[e.street]>sc.qStreet)streetSteps(STREETS[e.street],s);
  var isLast=idx===s.actionEvents.length-1;
  enqueue(function(){var i=seatOf(e.name);if(i<0)return 0;var b={title:said(e),sub:isLast?nextUp(sc.s):'',tone:tone(e)},t=.6;
   if(e.action==='Fold')t=fold(i);else if(e.action==='Check'){snd('knock');knockAt(i);t=1.1*PACE}
   if(e.paid>0)t=Math.max(t,throwChips(i,e.paid,e.allIn?1.25:1));
   if(e.allIn||e.action==='All in'){snd('allin');sc.shake=reduced()?0:9;spark(sc.seats[i].x,sc.seats[i].y,26,'#ffd45a')}
   announce(b,i,e.action==='Fold'?1.5:2.4);return Math.max(t,(e.action==='Fold'?1.3:1.8)*PACE)});
 });
}
function doneSteps(s){
 sc.qDone=true;
 if(s.voided){enqueue(function(){sc.chips.forEach(function(c){c.state='fade'});announce(winText(s),undefined,2.4);return 1})};
 if(s.voided)return;
 if(s.board.length>sc.qBoard)streetSteps(s.board.length===3?1:s.board.length===4?2:3,s);
 enqueue(function(){return collect()});
 enqueue(function(){var t=0;sc.cards.forEach(function(c){if(c.kind!=='hole')return;var p=s.players[c.owner],sh=p&&p.shownCards||[];var k=sc.cards.filter(function(x){return x.kind==='hole'&&x.owner===c.owner}).indexOf(c);
   if(sh[k]){var h=handPt(c.owner);c.label=sh[k];c.flip=0;c.flipDelay=t;c.flipDur=.4*PACE;c.big=true;c.tw=tween(h.x+(k?33:-33),h.y-6,.35,0,10,k?.05:-.05);t+=.3*PACE}});return t+(t?.8*PACE:0)});
 enqueue(function(){var pot=owned('pot'),wins=s.result.filter(function(r){return r.amount>0});sc.chips=sc.chips.filter(function(c){return c.owner!=='pot'});
  wins.forEach(function(r,k){var i=seatOf(r.name);if(i<0)return;var h=handPt(i),b=betPt(i),base={x:(h.x+b.x)/2,y:(h.y+b.y)/2};
   breakdown(r.amount).forEach(function(d){sc.chips.push({d:d,owner:'won'+i,x:POT.x+rnd(-20,20),y:POT.y+rnd(-8,8),z:0,level:0,state:'rest',wob:0,ph:0})});
   moveChips('won'+i,owned('won'+i),base,60,1.1);if(!reduced())spark(sc.seats[i].x,sc.seats[i].y,30,'#ffe9a8')});
  snd('win');snd('rattle',8,.45);var w=winText(s);announce(w,wins.length===1?seatOf(wins[0].name):undefined,3.2);return 1.6*PACE});
}
function reconcileStep(){enqueue(function(){if(sc.queue.length)return 0;var s=sc.s;if(!s||s.phase==='lobby')return 0;
 s.players.forEach(function(p,i){var mine=owned(i),have=mine.reduce(function(a,c){return a+c.d.v},0),want=s.phase==='done'?0:p.bet;
  if(have!==want&&mine.every(function(c){return c.state==='rest'})){sc.chips=sc.chips.filter(function(c){return c.owner!==i});if(want)pile(i,want,betPt(i))}
  if(p.folded)sc.cards.forEach(function(c){if(c.kind==='hole'&&c.owner===i&&!c.tw){c.kind='muck';c.x=MUCK.x+rnd(-20,20);c.y=MUCK.y+rnd(-24,24);c.rot=rnd(-1.3,1.3)}})});
 if(s.phase!=='done'){var bets=s.players.reduce(function(a,p){return a+p.bet},0),pot=owned('pot'),have=pot.reduce(function(a,c){return a+c.d.v},0);
  if(have!==s.pot-bets&&pot.every(function(c){return c.state==='rest'})){sc.chips=sc.chips.filter(function(c){return c.owner!=='pot'});pile('pot',s.pot-bets,POT,true)}}
 return 0})}
function update(s,fresh){
 var prev=sc.s;sc.s=s;syncSeats(s);if(!canvas)return;
 if(!fresh||!prev||prev.session!==s.session||reduced()||(s.phase==='lobby')){snap(s);return}
 if(s.hand!==sc.hand&&s.phase!=='lobby')newHandSteps(s);
 eventSteps(s);
 var st=STREETS[s.phase];if(st!==undefined&&st>sc.qStreet&&s.board.length>sc.qBoard)streetSteps(st,s);
 if(s.phase==='done'&&!sc.qDone)doneSteps(s);
 if(s.phase!=='done')placePucks(s,false);
 reconcileStep();
}
function knockAt(i){var h=handPt(i);sc.parts.push({ring:true,x:h.x,y:h.y,t:0,life:.6},{ring:true,x:h.x+6,y:h.y+2,t:-.13,life:.6})}
function spark(x,y,n,col){for(var i=0;i<n;i++)sc.parts.push({x:x,y:y,vx:rnd(-260,260),vy:rnd(-380,-80),life:rnd(.5,1),t:0,col:col})}

// ---------- physics ----------
function stepTween(o,dt){var w=o.tw;w.t+=dt;if(w.t<0)return false;if(w.x0===null){w.x0=o.x;w.y0=o.y;w.r0=o.rot||0}
 var k=Math.min(1,w.t/w.dur),e=ease(k);o.x=w.x0+(w.x1-w.x0)*e;o.y=w.y0+(w.y1-w.y0)*e;o.z=Math.sin(Math.PI*k)*w.arc;o.rot=w.r0+(w.rot1-w.r0)*e+w.spin*(1-e);
 if(k>=1){o.z=0;o.tw=o.queue&&o.queue.length?o.queue.shift():null;return !o.tw}return false}
function chipStep(c,t){
 if(c.state==='fly'){if(c.delay>0){c.delay-=t;return}c.vz-=G*t;c.x+=c.vx*t;c.y+=c.vy*t;c.z+=c.vz*t;
  if(c.z<=0&&c.vz<0){var hit=-c.vz;c.z=0;snd('clack',hit/700);
   if(hit>110){c.vz=hit*S.bounce;c.vx*=S.keep;c.vy*=S.keep;c.wob=Math.min(1,hit/600)}else{c.vz=0;c.state='roll';c.wob=Math.max(c.wob,.5)}}}
 else if(c.state==='roll'){var f=Math.exp(-S.friction*t);c.vx*=f;c.vy*=f;c.x+=c.vx*t;c.y+=c.vy*t;
  if(Math.hypot(c.vx,c.vy)<8&&c.wob<.06){var under=sc.chips.filter(function(o){return o!==c&&o.owner===c.owner&&o.state==='rest'&&Math.hypot(o.x-c.x,o.y-c.y)<CR*1.4});
   if(under.length){var top=under.reduce(function(a,b){return a.level>=b.level?a:b});c.level=top.level+1;c.x+=(top.x-c.x)*.7;c.y+=(top.y-c.y)*.7;snd('clack',.2)}c.state='rest'}}
 else if(c.state==='move'){if(stepTween(c,t)){c.state='rest';c.y=c.ty;c.level=c.tl;snd('clack',.15)}}
 if(c.wob>0){c.wob*=Math.exp(-3.5*t);c.ph+=t*30}
}
function cardStep(c,t){
 if(c.tw){if(stepTween(c,t)){if(c.done==='remove'||c.kind==='sweep')return false;snd(c.kind==='muck'?'slide':'slide',.35)}else if(c.sound&&c.tw&&c.tw.t>=0){c.sound=false;snd('slide',.4)}}
 else if(c.flipDelay!==undefined&&c.flip<1){c.flipDelay-=t;if(c.flipDelay<=0){c.flip=Math.min(1,c.flip+t/c.flipDur);if(c.flip>=.5&&!c.face){c.face=true;snd('flip')}}}
 return true}
function step(dt){
 var falling=sc.chips.some(function(c){return c.state==='fly'&&c.delay<=0&&c.vz<0&&c.z<60});
 sc.slow+=((falling&&!reduced()?S.slow:1)-sc.slow)*Math.min(1,dt*10);
 var speed=sc.queue.length>8?3:sc.queue.length>4?1.7:1,t=dt*sc.slow*speed;sc.clock+=t;
 sc.wait-=t;while(sc.wait<=0&&sc.queue.length){sc.wait=sc.queue.shift()()||0}
 if(sc.wait<0)sc.wait=0;
 sc.chips.forEach(function(c){chipStep(c,t)});sc.chips=sc.chips.filter(function(c){if(c.state==='fade'){c.a=(c.a===undefined?1:c.a)-t*2.5;return c.a>0}return true});
 sc.cards=sc.cards.filter(function(c){return cardStep(c,t)});
 sc.parts=sc.parts.filter(function(p){p.t+=t;if(!p.ring){p.vy+=900*t;p.x+=p.vx*t;p.y+=p.vy*t}return p.t<p.life});
 sc.pucks.forEach(function(k){var a=1-Math.exp(-3*t);k.x+=(k.tx-k.x)*a;k.y+=(k.ty-k.y)*a});
 sc.seats.forEach(function(q,i){var s=seatPt(i),a=1-Math.exp(-6*dt);q.x+=(s.x-q.x)*a;q.y+=(s.y-q.y)*a});
 if(sc.banner)sc.banner.t+=t;sc.shake*=Math.exp(-8*dt);
}
window.TPTable={DENOMS:DENOMS,breakdown:breakdown,sc:sc,update:update,step:step,attach:attach,
 draw:function(){},consts:{VW:VW,VH:VH,CX:CX,CY:CY,RX:RX,RY:RY,CW:CW,CH:CH,CR:CR,TILT:TILT,THICK:THICK,DECK:DECK,MUCK:MUCK,POT:POT},
 pts:{seatPt:seatPt,handPt:handPt,betPt:betPt,boardPt:boardPt,pt:pt},util:{fmt:fmt,cardText:cardText,rnd:rnd,reduced:reduced}};
function attach(el){canvas=el;window.TPTable.attached=true;ctx=el.getContext('2d');resize();window.addEventListener('resize',resize);if(sc.s)snap(sc.s);
 cancelAnimationFrame(raf);var loop=function(now){var dt=Math.min(.033,(now-(last||now))/1000);last=now;if(!document.hidden){step(dt);resizeIfNeeded();window.TPTable.draw(ctx,{dpr:dpr,scale:scale,offx:offx,offy:offy,w:cw,h:chh})}raf=requestAnimationFrame(loop)};raf=requestAnimationFrame(loop)}
function resizeIfNeeded(){var r=canvas.parentNode.getBoundingClientRect();if(Math.abs(r.width-cw)>1||Math.abs(r.height-chh)>1)resize()}
function resize(){var r=canvas.parentNode.getBoundingClientRect();dpr=Math.min(window.devicePixelRatio||1,2);cw=r.width;chh=r.height;
 canvas.width=Math.round(cw*dpr);canvas.height=Math.round(chh*dpr);canvas.style.width=cw+'px';canvas.style.height=chh+'px';
 scale=Math.min(cw/VW,chh/VH);offx=(cw-VW*scale)/2;offy=(chh-VH*scale)/2}
})();
/* Train Poker iPad table FX: painting. Pure drawing from TPTable.sc. */
(function(){
'use strict';
var T=window.TPTable,K=T.consts,sc=T.sc,P=T.pts,fmt=T.util.fmt,F='Inter,system-ui,-apple-system,sans-serif',ctx;
var PUCK={D:{face:'#f7f3ea',ink:'#1b1b1b',r:16},SB:{face:'#2f6fd6',ink:'#fff',r:14},BB:{face:'#e3b23c',ink:'#1b1b1b',r:14}};
var TONES={gold:'#ffd45a',red:'#ff8a7a',green:'#8fe3a8'},SUIT={s:'\u2660',h:'\u2665',d:'\u2666',c:'\u2663'};
function rr(x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath()}
function shade(hex){var n=parseInt(hex.slice(1),16);return 'rgb('+((n>>16)*.62|0)+','+(((n>>8)&255)*.62|0)+','+((n&255)*.62|0)+')'}
function text(t,x,y,font,col,align){ctx.font=font;ctx.fillStyle=col;ctx.textAlign=align||'center';ctx.textBaseline='middle';ctx.fillText(t,x,y)}
function felt(){
 var cx=K.CX,cy=K.CY,rx=K.RX,ry=K.RY;
 ctx.save();ctx.shadowColor='rgba(0,0,0,.6)';ctx.shadowBlur=40;ctx.shadowOffsetY=18;ctx.beginPath();ctx.ellipse(cx,cy,rx+40,ry+40,0,0,Math.PI*2);
 var rail=ctx.createLinearGradient(0,cy-ry,0,cy+ry);rail.addColorStop(0,'#5a3a24');rail.addColorStop(1,'#2a1a10');ctx.fillStyle=rail;ctx.fill();ctx.restore();
 ctx.beginPath();ctx.ellipse(cx,cy,rx+6,ry+6,0,0,Math.PI*2);ctx.fillStyle='#c9a25a';ctx.fill();
 ctx.beginPath();ctx.ellipse(cx,cy,rx,ry,0,0,Math.PI*2);var g=ctx.createRadialGradient(cx,cy-40,30,cx,cy,rx);g.addColorStop(0,'#2f7a50');g.addColorStop(1,'#174a31');ctx.fillStyle=g;ctx.fill();
 ctx.beginPath();ctx.ellipse(cx,cy,rx*.72,ry*.66,0,0,Math.PI*2);ctx.strokeStyle='rgba(232,214,160,.16)';ctx.lineWidth=2;ctx.stroke();
 for(var i=0;i<5;i++){var b=P.boardPt(i);rr(b.x-K.CW/2,b.y-K.CH/2,K.CW,K.CH,6);ctx.strokeStyle='rgba(232,214,160,.14)';ctx.lineWidth=1.5;ctx.stroke()}
 if(sc.s&&sc.s.phase!=='lobby'&&!sc.cards.some(function(c){return c.kind==='shuffle'}))for(var k=0;k<4;k++)card({x:K.DECK.x+k*.6,y:K.DECK.y-k*1.4,z:0,rot:0,face:false});
 text('DEALER',K.DECK.x,K.DECK.y-K.CH/2-14,'600 11px '+F,'rgba(232,214,160,.42)');text('MUCK',K.MUCK.x,K.MUCK.y-K.CH/2-14,'600 11px '+F,'rgba(232,214,160,.42)');
}
function back(w,h,sc_){ctx.fillStyle='#8e2c2c';ctx.fill();ctx.strokeStyle='#f1e2c4';ctx.lineWidth=2.5*sc_;rr(-w/2+4,-h/2+4,w-8,h-8,4);ctx.stroke();
 ctx.save();rr(-w/2+6,-h/2+6,w-12,h-12,3);ctx.clip();ctx.strokeStyle='rgba(241,226,196,.3)';ctx.lineWidth=1;
 for(var i=-3;i<10;i++){ctx.beginPath();ctx.moveTo(-w/2,-h/2+i*12);ctx.lineTo(w/2,-h/2+14+i*12);ctx.stroke()}ctx.restore()}
function card(c){
 var s=c.big?1:(c.kind==='hole'||c.kind==='muck'||c.kind==='sweep'?.78:1),w=K.CW*s,h=K.CH*s,z=c.z||0;
 var flipping=c.flip!==undefined&&c.flip<1&&c.flipDelay!==undefined&&c.flipDelay<=0,fx=flipping?Math.max(.04,Math.abs(Math.cos(Math.PI*c.flip))):1,lift=flipping?Math.sin(Math.PI*c.flip)*14:0;
 ctx.save();ctx.fillStyle='rgba(0,0,0,'+(.32-Math.min(.2,(z+lift)/500))+')';ctx.beginPath();ctx.ellipse(c.x+3+(z+lift)*.15,c.y+5,w*.55*fx,h*.5,c.rot||0,0,Math.PI*2);ctx.fill();
 ctx.translate(c.x,c.y-z-lift);ctx.rotate(c.rot||0);ctx.scale(fx,1);rr(-w/2,-h/2,w,h,6*s);
 if(c.face&&c.label){ctx.fillStyle='#fbf7ee';ctx.fill();var red='hd'.indexOf(c.label[1])>=0,col=red?'#c0392b':'#16181d';
  text(c.label[0]==='T'?'10':c.label[0],0,-h*.16,'700 '+Math.round(26*s)+'px Georgia,serif',col);text(SUIT[c.label[1]]+'\uFE0E',0,h*.2,Math.round(28*s)+'px Georgia,serif',col)}
 else back(w,h,s);
 ctx.restore();
}
function chip(c){
 var lift=(c.z||0)+(c.level||0)*K.THICK,k=K.TILT*(1+(c.wob||0)*.45*Math.sin(c.ph||0)),R=K.CR,a=c.a===undefined?1:Math.max(0,c.a);ctx.globalAlpha=a;
 if((c.level||0)<.5){ctx.fillStyle='rgba(0,0,0,'+Math.max(.08,.4-(c.z||0)/300)+')';ctx.beginPath();ctx.ellipse(c.x+2+(c.z||0)*.2,c.y+3,R*(1+(c.z||0)/400),R*K.TILT*(1+(c.z||0)/400),0,0,Math.PI*2);ctx.fill()}
 ctx.save();ctx.translate(c.x,c.y-lift);ctx.rotate((c.wob||0)*.25*Math.sin((c.ph||0)*.7));
 ctx.fillStyle=shade(c.d.face);ctx.beginPath();ctx.ellipse(0,K.THICK,R,R*k,0,0,Math.PI*2);ctx.fill();
 ctx.fillStyle=c.d.face;ctx.beginPath();ctx.ellipse(0,0,R,R*k,0,0,Math.PI*2);ctx.fill();ctx.strokeStyle=c.d.rim;ctx.lineWidth=4;
 for(var i=0;i<6;i++){var an=i*Math.PI/3+.3;ctx.beginPath();ctx.ellipse(0,0,R-2,(R-2)*k,0,an,an+.32);ctx.stroke()}
 ctx.lineWidth=1;ctx.strokeStyle='rgba(255,255,255,.35)';ctx.beginPath();ctx.ellipse(0,0,R*.62,R*.62*k,0,0,Math.PI*2);ctx.stroke();
 ctx.scale(1,k);var v=c.d.v;text(v>=1000?v/1000+'K':String(v),0,1,'800 '+(v>=100&&v<1000?11:13)+'px '+F,c.d.ink);ctx.restore();ctx.globalAlpha=1;
}
function puck(p){var s=PUCK[p.t];ctx.fillStyle='rgba(0,0,0,.35)';ctx.beginPath();ctx.ellipse(p.x+2,p.y+5,s.r+1,(s.r+1)*K.TILT,0,0,Math.PI*2);ctx.fill();
 ctx.fillStyle=shade(s.face);ctx.beginPath();ctx.ellipse(p.x,p.y+5,s.r,s.r*K.TILT,0,0,Math.PI*2);ctx.fill();ctx.fillRect(p.x-s.r,p.y,s.r*2,5);
 ctx.fillStyle=s.face;ctx.beginPath();ctx.ellipse(p.x,p.y,s.r,s.r*K.TILT,0,0,Math.PI*2);ctx.fill();
 ctx.strokeStyle='rgba(0,0,0,.25)';ctx.lineWidth=1;ctx.beginPath();ctx.ellipse(p.x,p.y,s.r-3,(s.r-3)*K.TILT,0,0,Math.PI*2);ctx.stroke();
 ctx.save();ctx.translate(p.x,p.y);ctx.scale(1,K.TILT);text(p.t,0,1,'900 '+(p.t==='D'?15:11)+'px '+F,s.ink);ctx.restore()}
function seats(){var s=sc.s;if(!s)return;
 sc.seats.forEach(function(q,i){var p=s.players[i];if(!p)return;var turn=s.turn===i&&!s.paused&&s.phase!=='done',b=sc.banner,glow=b&&b.actor===i&&b.t<b.big,
  win=s.phase==='done'&&!s.voided&&s.result.some(function(r){return r.name===p.name&&r.amount>r.refund}),w=200,h=68;
  ctx.save();ctx.globalAlpha=p.folded||p.sitting||!p.inhand&&s.phase!=='lobby'?.55:1;
  if(glow||turn||win){ctx.shadowColor=win||glow?'#ffd45a':'rgba(255,212,90,.7)';ctx.shadowBlur=glow||win?30:16}
  rr(q.x-w/2,q.y-h/2,w,h,34);ctx.fillStyle=turn?'#3a3318':'#1e2a24';ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=turn||glow||win?2.5:1;ctx.strokeStyle=turn||glow||win?'#ffd45a':'rgba(232,214,160,.35)';ctx.stroke();
  ctx.font='700 22px '+F;var nm=p.name;while(nm.length>3&&ctx.measureText(nm).width>w-22)nm=nm.slice(0,-1);text(nm===p.name?nm:nm.slice(0,-1)+'\u2026',q.x,q.y-13,'700 22px '+F,'#f4eedc');
  var allin=p.inhand&&!p.folded&&p.stack===0&&s.phase!=='done'&&s.phase!=='lobby';
  text(p.folded?'Folded':p.sitting?'Sitting out':!p.online?'Away \u00b7 '+fmt(p.stack):allin?'ALL IN':fmt(p.stack),q.x,q.y+16,'700 20px '+F,allin?'#ffb36b':p.folded||!p.online?'#c9c2b0':'#ffd45a');
  ctx.restore();
  if(turn){rr(q.x-38,q.y-h/2-11,76,22,11);ctx.fillStyle='#ffd45a';ctx.fill();text('TO ACT',q.x,q.y-h/2,'800 12px '+F,'#2a2108')}});
}
function labels(){var tot={};sc.chips.forEach(function(c){if(c.state!=='fly'||c.delay<=0)tot[c.owner]=(tot[c.owner]||0)+c.d.v});
 Object.keys(tot).forEach(function(o){if(o.indexOf('won')===0)return;var b=o==='pot'?K.POT:P.betPt(+o),t=(o==='pot'?'Pot ':'')+fmt(tot[o]);
  ctx.font='800 17px '+F;var w=ctx.measureText(t).width+20;rr(b.x-w/2,b.y+22,w,28,14);ctx.fillStyle='rgba(10,14,12,.78)';ctx.fill();text(t,b.x,b.y+36,'800 17px '+F,'#ffe9a8')})}
function banner(){var b=sc.banner,s=sc.s;
 if(b&&b.t<b.big+.5){var tin=Math.min(1,b.t/.25),tout=b.t>b.big?Math.max(0,1-(b.t-b.big)/.5):1,col=TONES[b.tone]||TONES.gold;
  ctx.save();ctx.globalAlpha=tin*tout;var p=b.actor!==undefined&&sc.seats[b.actor]?sc.seats[b.actor]:{x:K.CX,y:K.CY};
  var g=ctx.createRadialGradient(p.x,p.y,50,p.x,p.y,520);g.addColorStop(0,'rgba(0,0,0,0)');g.addColorStop(1,'rgba(0,0,0,.55)');ctx.fillStyle=g;ctx.fillRect(-1500,-1500,K.VW+3000,K.VH+3000);
  var sz=1+.08*Math.max(0,1-b.t/.35),w=Math.min(1040,Math.max(560,b.title.length*24+120));ctx.translate(K.CX,K.CY-20);ctx.scale(sz,sz);
  ctx.shadowColor='rgba(0,0,0,.6)';ctx.shadowBlur=30;rr(-w/2,-56,w,b.sub?112:86,20);ctx.fillStyle='rgba(12,16,14,.93)';ctx.fill();ctx.shadowBlur=0;ctx.strokeStyle=col;ctx.lineWidth=2;ctx.stroke();
  ctx.shadowColor=col;ctx.shadowBlur=18;text(b.title,0,b.sub?-18:-13,'800 '+(b.title.length>26?30:40)+'px Georgia,serif',col);ctx.shadowBlur=0;
  if(b.sub)text(b.sub,0,28,'500 18px '+F,'#e8e0cc');ctx.restore();return}
 var st=sc.strip;if(!st)return;var line=st.title+(s&&s.phase!=='lobby'&&s.phase!=='done'&&!s.paused?'   \u00b7   '+nextLine(s):'');
 ctx.font='700 17px '+F;var w2=Math.min(1100,ctx.measureText(line).width+48);rr(K.CX-w2/2,8,w2,40,20);ctx.fillStyle='rgba(12,16,14,.88)';ctx.fill();ctx.strokeStyle=(TONES[st.tone]||TONES.gold)+'99';ctx.lineWidth=1;ctx.stroke();
 text(line,K.CX,29,'700 17px '+F,'#f4eedc')}
function nextLine(s){if(s.turn===null||s.turn===undefined)return 'Dealing';var p=s.players[s.turn],top=Math.max.apply(null,s.players.map(function(q){return q.bet})),due=Math.min(p.stack,top-p.bet);
 return p.name+' to act \u00b7 '+(due>0?'to call '+fmt(due):'check or bet')}
function center(){var s=sc.s;if(!s)return;
 if(s.phase==='lobby'){text(s.players.length?'Waiting for the host to deal':'Waiting for players to join',K.CX,K.CY-10,'700 26px Georgia,serif','rgba(244,238,220,.75)');
  text(s.players.length+' of 6 seated \u00b7 Blinds '+fmt(s.sb)+' / '+fmt(s.bb),K.CX,K.CY+24,'500 16px '+F,'rgba(232,224,204,.6)')}
 if(s.paused){ctx.fillStyle='rgba(0,0,0,.45)';ctx.fillRect(-1500,-1500,K.VW+3000,K.VH+3000);text('PAUSED \u00b7 WAITING FOR PLAYERS TO RECONNECT',K.CX,K.CY,'800 26px '+F,'#ffe9a8')}}
T.draw=function(c,v){ctx=c;ctx.setTransform(v.dpr,0,0,v.dpr,0,0);ctx.clearRect(0,0,v.w,v.h);
 ctx.setTransform(v.dpr*v.scale,0,0,v.dpr*v.scale,v.dpr*v.offx,v.dpr*v.offy);
 var sh=sc.shake>.3?sc.shake:0;ctx.translate(T.util.rnd(-sh,sh),T.util.rnd(-sh,sh));
 felt();
 var rest=sc.cards.filter(function(c){return !c.tw});
 rest.filter(function(c){return c.kind==='muck'}).forEach(card);rest.filter(function(c){return c.kind==='board'}).forEach(card);rest.filter(function(c){return c.kind==='hole'}).forEach(card);
 sc.pucks.forEach(puck);
 sc.chips.filter(function(c){return !(c.state==='fly'&&c.delay>0)}).sort(function(a,b){return (a.y+a.level*.01)-(b.y+b.level*.01)||a.level-b.level}).forEach(chip);
 labels();seats();
 sc.cards.filter(function(c){return c.tw&&c.tw.t<0}).forEach(card);sc.cards.filter(function(c){return c.tw&&c.tw.t>=0}).forEach(card);
 sc.parts.forEach(function(p){if(p.t<0)return;if(p.ring){var r=14+p.t*110;ctx.strokeStyle='rgba(255,233,168,'+Math.max(0,1-p.t/p.life)+')';ctx.lineWidth=3;ctx.beginPath();ctx.ellipse(p.x,p.y,r,r*.6,0,0,Math.PI*2);ctx.stroke()}
  else{ctx.globalAlpha=Math.max(0,1-p.t/p.life);ctx.fillStyle=p.col;ctx.fillRect(p.x-2,p.y-2,4,4);ctx.globalAlpha=1}});
 center();banner();
};
})();
"""
PHONE_FX_JS=r"""/* Train Poker phone FX: your cards and chips as objects you handle.
   Squeeze a card corner to peek, swipe the cards up then tap Fold to fold, double-tap the felt to knock (check),
   tap chips into your hand (tap the stack to take one back), then flick the stack up to throw it.
   The canvas fills whatever height the page gives it, so it never makes the screen scroll. Every throw maps to a normal server action; the server stays authoritative. */
(function(){
'use strict';
var DENOMS=[{v:1,face:'#f1ede3',rim:'#2f5fb3',ink:'#1d2b45'},{v:5,face:'#c0392b',rim:'#f8efe2',ink:'#fff'},{v:25,face:'#1d7a49',rim:'#f4f0e4',ink:'#fff'},{v:100,face:'#1f2023',rim:'#efe3bf',ink:'#efe3bf'},
 {v:500,face:'#6b3fa0',rim:'#efe6ff',ink:'#fff'},{v:1000,face:'#e2b52f',rim:'#3a2a05',ink:'#2a1d00'},{v:5000,face:'#b85d17',rim:'#ffe2b8',ink:'#fff'}];
var NICE=[5,4,3,4,2,2,99],SUIT={s:'\u2660',h:'\u2665',d:'\u2666',c:'\u2663'},F='system-ui,-apple-system,sans-serif',R=21,TILT=.78,THICK=4;
var $=function(id){return document.getElementById(id)},cv=$('fxphone'),ctx=cv.getContext('2d'),W=360,H=400,dpr=1;
var inv={},hand=[],fly=[],ripples=[],drag=null,lastTap=null,hint=null,shakeT=0,open=0,openTarget=0,peel=[0,0],peelTarget=[0,0],peelSide=[1,1],peelPt=[null,null],
 dealT=1,foldT=-1,handKey='',lastS=null,haptics=true,hapticStep=[0,0],holdTimer=0;
try{haptics=localStorage.getItem('trainPokerHaptics')!=='0'}catch(e){}
function buzz(p){if(haptics&&navigator.vibrate)try{navigator.vibrate(p)}catch(e){}}
function snd(n,a,b){if(window.TPSound&&soundOn)window.TPSound[n](a,b)}
function S(){return typeof state!=='undefined'?state:null}
function rack(){var p=me(),st=p?p.stack+p.bet:0,list=DENOMS.filter(function(d){return d.v<=Math.max(1,st/3)});return list.slice(-6)}
function greedy(a,list){var out=[];list.slice().reverse().forEach(function(d){var n=Math.floor(a/d.v);a-=n*d.v;while(n-->0)out.push(d)});return out}
function nice(a){var list=rack(),out={};list.forEach(function(d,i){var k=Math.min(NICE[DENOMS.indexOf(d)]||2,Math.floor(a/d.v));if(i===list.length-1)k=0;out[d.v]=k;a-=k*d.v});
 greedy(a,list).forEach(function(d){out[d.v]=(out[d.v]||0)+1});return out}
function sum(l){return l.reduce(function(a,c){return a+c.d.v},0)}
function invTotal(){return Object.keys(inv).reduce(function(a,k){return a+k*inv[k]},0)}
// Tall canvas: cards above, bet circle below. Short canvas (small phone, or the board is on it too): side by side.
function L(){var top=H-98,cw,ch;
 if(top<236){ch=Math.max(60,Math.min(150,top-20));cw=Math.min(ch/1.4,W*.27);ch=cw*1.4;var left=14+cw*2.2;
  return {cw:cw,ch:ch,cx:10+cw*1.12,cy:top/2+3,felt:{x:(left+W)/2,y:top/2+12,rx:(W-left)/2-12,ry:Math.min(44,top*.32)},rackY:H-46,side:true}}
 var room=top-126;cw=Math.min(112,W*.29,(room-18)/1.4);ch=cw*1.4;return {cw:cw,ch:ch,cx:W/2,cy:12+room/2,felt:{x:W/2,y:top-54,rx:Math.min(140,W*.34),ry:46},rackY:H-46}}
function cardPos(k){var l=L();return {x:l.cx+(k?1:-1)*l.cw*.56,y:l.cy,rot:k?.06:-.06}}
function rackPt(i,n){return {x:W/2+(i-(n-1)/2)*Math.min(58,(W-24)/n),y:L().rackY}}
function legal(){return myLegal()}
function say(t,bad){hint={t:t,a:3,bad:!!bad};if(bad){shakeT=.35;buzz([40])}}
function setHand(n){var p=me();if(!p)return;n=Math.max(0,Math.min(p.stack,n|0));inv=nice(p.stack-n);var l=rack(),f=L().felt;
 hand=greedy(n,l).map(function(d,k){var r=rackPt(l.indexOf(d),l.length);return {d:d,x:r.x,y:r.y,wob:.5,ph:k}});if(n)snd('rattle',Math.min(6,hand.length),.4)}
function addChip(d){var p=me();if(!p||sum(hand)+d.v>p.stack){say('Not enough chips',true);return}
 if(!inv[d.v]){inv=nice(p.stack-sum(hand));if(!inv[d.v]){say('Break: pick another chip',true);return}}
 inv[d.v]--;var l=rack(),r=rackPt(l.indexOf(d),l.length);hand.push({d:d,x:r.x,y:r.y-20,wob:.6,ph:0});buzz(6);snd('clack',.35);sync()}
function removeChip(){var c=hand.pop();if(!c)return;inv[c.d.v]=(inv[c.d.v]||0)+1;buzz(5);snd('clack',.25);sync()}
function launch(vx,vy){hand.forEach(function(c,i){c.vx=vx*.4+(Math.random()-.5)*140;c.vy=Math.min(-900,vy)-i*14;c.a=1;c.wob=.9;fly.push(c)});hand=[];buzz([12,40,30]);snd('rattle',6,.6)}
function throwHand(vx,vy){var plan=planThrow(sum(hand));if(plan.error){say(plan.error,true);return false}launch(vx,vy);sync();send(plan.kind,plan.extra);return true}
// Chips fly for the Call and Raise buttons too.
function toss(n){setHand(n);launch(0,-1400);sync()}
// The bar under the canvas says what the stacked chips would do.
var shown='';function sync(){var amt=sum(hand),plan=amt?planThrow(amt):{},key=amt+'|'+(plan.label||plan.error||'');if(key===shown)return;shown=key;
 $('game').classList.toggle('stacked',amt>0);$('throwgo').textContent=plan.label?'Throw \u00b7 '+plan.label:plan.error||'';$('throwgo').disabled=!plan.kind}
function knock(x,y,real){ripples.push({x:x,y:y,t:0},{x:x+5,y:y+3,t:-.12});buzz([15,70,15]);snd('knock');var l=legal(),s=S();
 if(!l){say('Wait for your turn',true);return}if(l.due>0){say("Can't check: call "+fmt(l.due)+' or fold',true);return}if(real)send('check')}
function fold(){var l=legal();if(!l){say('Fold on your turn',true);return false}foldT=0;buzz([30]);snd('slide',.6);send('fold');return true}
// A swipe up only arms the Fold button: folding by accident is worse than one more tap.
function swipeFold(){if(!legal()){say('Fold on your turn',true);return}var b=$('foldnear');
 if(b&&typeof b.onclick==='function'&&!b.disabled){b.onclick();buzz(15);if(b.classList.contains('armed'))say('Tap Fold to confirm')}else fold()}

// ---------- pointer ----------
function local(q,k){var c=cardPos(k),dx=q.x-c.x,dy=q.y-c.y,co=Math.cos(-c.rot),si=Math.sin(-c.rot);return {x:dx*co-dy*si,y:dx*si+dy*co}}
function onCard(q){var l=L();for(var k=1;k>=0;k--){var u=local(q,k);if(Math.abs(u.x)<=l.cw/2&&Math.abs(u.y)<=l.ch/2)return {k:k,u:u}}return null}
function P(e){var r=cv.getBoundingClientRect();return {x:e.clientX-r.left,y:e.clientY-r.top,cx:e.clientX,cy:e.clientY,t:performance.now()}}
cv.addEventListener('pointerdown',function(e){
 var q=P(e),p=me(),l=L();if(!p)return;try{cv.setPointerCapture(e.pointerId)}catch(_){}e.preventDefault();
 var list=rack();for(var i=0;i<list.length;i++){var r=rackPt(i,list.length);if(Math.abs(q.x-r.x)<26&&q.y>r.y-60&&q.y<r.y+30){addChip(list[i]);return}}
 if(hand.length&&Math.abs(q.x-l.felt.x)<l.felt.rx&&Math.abs(q.y-l.felt.y)<l.felt.ry+20){drag={kind:'hand',x:q.x,y:q.y,cx0:q.cx,cy0:q.cy,s:[q]};return}
 var c=p.cards.length&&!p.folded&&foldT<0?onCard(q):null;
 if(c){var corner=c.u.y>l.ch*.12&&Math.abs(c.u.x)>l.cw*.12;
  if(corner){peelSide[c.k]=c.u.x>0?1:-1;drag={kind:'peel',k:c.k,x:q.x,y:q.y};hapticStep[c.k]=0;movePeel(q);return}
  drag={kind:'cards',x:q.x,y:q.y,cy0:q.cy,dy:0,s:[q],moved:false};clearTimeout(holdTimer);holdTimer=setTimeout(function(){if(drag&&drag.kind==='cards'&&!drag.moved){drag.peek=true;openTarget=1;buzz(12)}},230);return}
 if(lastTap&&q.t-lastTap.t<380&&Math.hypot(q.x-lastTap.x,q.y-lastTap.y)<50){lastTap=null;knock(q.x,q.y,true)}else{lastTap=q;ripples.push({x:q.x,y:q.y,t:.3,small:true})}
});
function movePeel(q){var k=drag.k,l=L(),u=local(q,k),C={x:peelSide[k]*l.cw/2,y:l.ch/2};u.x=Math.max(-l.cw/2,Math.min(l.cw/2,u.x));u.y=Math.max(-l.ch/2,Math.min(l.ch/2,u.y));
 var d=Math.hypot(u.x-C.x,u.y-C.y),lift=Math.min(1,d/(l.ch*.95));peelPt[k]=u;peelTarget[k]=lift;var step=Math.floor(lift*6);
 if(step>hapticStep[k]){buzz(lift>.3&&hapticStep[k]<2?16:7);hapticStep[k]=step}if(lift>.78){openTarget=1}}
cv.addEventListener('pointermove',function(e){if(!drag)return;var q=P(e);drag.x=q.x;drag.y=q.y;
 if(drag.kind==='peel'){movePeel(q);return}
 if(drag.s){drag.s.push(q);if(drag.s.length>8)drag.s.shift()}
 if(drag.kind==='cards'){drag.dy=q.cy-drag.cy0;if(Math.abs(drag.dy)>12){drag.moved=true;clearTimeout(holdTimer)}}});
function up(e,cancel){if(!drag)return;var d=drag,q=P(e);drag=null;clearTimeout(holdTimer);
 if(d.kind==='peel'){peelTarget[d.k]=0;if(peelPt[d.k]&&peel[d.k]>.2)buzz(8);openTarget=0;return}
 if(d.kind==='cards'){openTarget=0;if(!cancel&&d.moved&&q.cy-d.cy0<-110)swipeFold();return}
 if(d.kind==='hand'){var a=d.s[0],b=d.s[d.s.length-1],dt=Math.max(16,b.t-a.t)/1000,vy=(b.cy-a.cy)/dt,vx=(b.cx-a.cx)/dt;
  if(cancel)return;if(Math.hypot(q.cx-d.cx0,q.cy-d.cy0)<8){removeChip();return}
  if(vy<-500||q.cy-d.cy0<-120)throwHand(vx,vy)}}
cv.addEventListener('pointerup',function(e){up(e,false)});cv.addEventListener('pointercancel',function(e){up(e,true)});
cv.addEventListener('contextmenu',function(e){e.preventDefault()});

// ---------- the bar under the canvas ----------
$('takeback').onclick=function(){setHand(0);sync()};$('throwgo').onclick=function(){throwHand(0,-1400)};
var ht=$('hapticstoggle');if(ht){ht.classList.remove('hide');var label=function(){ht.textContent='Touch haptics: '+(haptics?'on':'off');ht.setAttribute('aria-pressed',String(haptics))};label();
 ht.onclick=function(){haptics=!haptics;try{localStorage.setItem('trainPokerHaptics',haptics?'1':'0')}catch(e){}label();buzz(20)}}
function render(s){
 var game=$('game'),p=me();game.classList.add('fx-on');$('fxhand').classList.toggle('hide',!p);
 if(!p){hand=[];sync();return}
 var key=s.code+'|'+s.session+'|'+s.hand;if(key!==handKey){var dealing=!!handKey&&!catchingUp&&p.cards.length;handKey=key;foldT=-1;hand=[];if(dealing){dealT=0;snd('slide',.5);buzz(10)}}
 if(p.folded&&foldT<0)foldT=catchingUp?1:0;
 lastS=s;shown='';sync();
}

// ---------- drawing ----------
function rr(x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath()}
function text(t,x,y,font,col,al){ctx.font=font;ctx.fillStyle=col;ctx.textAlign=al||'center';ctx.textBaseline='middle';ctx.fillText(t,x,y)}
function shade(hex){var n=parseInt(hex.slice(1),16);return 'rgb('+((n>>16)*.62|0)+','+(((n>>8)&255)*.62|0)+','+((n&255)*.62|0)+')'}
function chip(c,level,alpha){var k=TILT*(1+(c.wob||0)*.4*Math.sin(c.ph||0)),y=c.y-level*THICK;ctx.globalAlpha=alpha===undefined?1:alpha;
 if(!level){ctx.fillStyle='rgba(0,0,0,.35)';ctx.beginPath();ctx.ellipse(c.x+2,c.y+4,R,R*TILT,0,0,Math.PI*2);ctx.fill()}
 ctx.fillStyle=shade(c.d.face);ctx.beginPath();ctx.ellipse(c.x,y+THICK,R,R*k,0,0,Math.PI*2);ctx.fill();ctx.fillStyle=c.d.face;ctx.beginPath();ctx.ellipse(c.x,y,R,R*k,0,0,Math.PI*2);ctx.fill();
 ctx.strokeStyle=c.d.rim;ctx.lineWidth=4;for(var i=0;i<6;i++){var a=i*Math.PI/3+.3;ctx.beginPath();ctx.ellipse(c.x,y,R-2,(R-2)*k,0,a,a+.32);ctx.stroke()}
 ctx.save();ctx.translate(c.x,y);ctx.scale(1,k);var v=c.d.v;text(v>=1000?v/1000+'K':String(v),0,1,'800 '+(v>=100&&v<1000?12:14)+'px '+F,c.d.ink);ctx.restore();ctx.globalAlpha=1}
function face(lab,w,h){rr(-w/2,-h/2,w,h,10);ctx.fillStyle='#fbf7ee';ctx.fill();ctx.strokeStyle='#d8d0bd';ctx.lineWidth=1;ctx.stroke();if(!lab)return;
 var red='hd'.indexOf(lab[1])>=0,col=red?'#c0392b':'#16181d',r=lab[0]==='T'?'10':lab[0],su=SUIT[lab[1]]+'\uFE0E';
 text(r,0,-h*.12,'700 '+Math.round(w*.4)+'px Georgia,serif',col);text(su,0,h*.2,Math.round(w*.4)+'px Georgia,serif',col);
 [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(function(s){ctx.save();ctx.translate(s[0]*(w/2-13),s[1]*(h/2-20));if(s[1]>0)ctx.rotate(Math.PI);text(r,0,-6,'700 17px Georgia,serif',col);text(su,0,11,'15px Georgia,serif',col);ctx.restore()})}
function backFace(w,h){rr(-w/2,-h/2,w,h,10);ctx.fillStyle='#8e2c2c';ctx.fill();ctx.strokeStyle='#f1e2c4';ctx.lineWidth=3;rr(-w/2+6,-h/2+6,w-12,h-12,6);ctx.stroke();
 ctx.save();rr(-w/2+8,-h/2+8,w-16,h-16,5);ctx.clip();ctx.strokeStyle='rgba(241,226,196,.28)';ctx.lineWidth=1.2;for(var i=-6;i<16;i++){ctx.beginPath();ctx.moveTo(-w/2,-h/2+i*13);ctx.lineTo(w/2,-h/2+16+i*13);ctx.stroke()}ctx.restore()}
function halfPlane(M,n,sign){var L2=2000,px=-n.y,py=n.x;ctx.beginPath();ctx.moveTo(M.x+px*L2,M.y+py*L2);ctx.lineTo(M.x-px*L2,M.y-py*L2);ctx.lineTo(M.x-px*L2+sign*n.x*L2,M.y-py*L2+sign*n.y*L2);ctx.lineTo(M.x+px*L2+sign*n.x*L2,M.y+py*L2+sign*n.y*L2);ctx.closePath()}
function drawCard(k,lab,x,y,rot,o){var l=L(),w=l.cw,h=l.ch,sx=Math.max(.04,Math.abs(Math.cos(Math.PI*o)));
 ctx.save();ctx.translate(x,y-Math.sin(Math.PI*o)*16);ctx.rotate(rot);ctx.save();ctx.scale(sx,1);if(peel[k]<.02||o>.5){ctx.shadowColor='rgba(0,0,0,.55)';ctx.shadowBlur=18;ctx.shadowOffsetY=7;rr(-w/2,-h/2,w,h,10);ctx.fillStyle='#000';ctx.fill();ctx.shadowColor='transparent'}
 var pk=peel[k],pp=peelPt[k];
 if(o>.5){face(lab,w,h);ctx.restore();ctx.restore();return}
 if(pk<.02||!pp){backFace(w,h);ctx.restore();ctx.restore();return}
 var C={x:peelSide[k]*w/2,y:h/2},len=pk*h*.95,dir={x:pp.x-C.x,y:pp.y-C.y},dl=Math.hypot(dir.x,dir.y)||1,Fp={x:C.x+dir.x/dl*len,y:C.y+dir.y/dl*len},M={x:(C.x+Fp.x)/2,y:(C.y+Fp.y)/2},n={x:dir.x/dl,y:dir.y/dl};
 ctx.save();rr(-w/2,-h/2,w,h,10);ctx.clip();halfPlane(M,n,1);ctx.clip();backFace(w,h);
 var g=ctx.createLinearGradient(M.x,M.y,M.x+n.x*30,M.y+n.y*30);g.addColorStop(0,'rgba(0,0,0,.45)');g.addColorStop(1,'rgba(0,0,0,0)');ctx.fillStyle=g;ctx.fillRect(-w,-h,2*w,2*h);ctx.restore();
 var md=M.x*n.x+M.y*n.y;ctx.save();ctx.transform(1-2*n.x*n.x,-2*n.x*n.y,-2*n.x*n.y,1-2*n.y*n.y,2*md*n.x,2*md*n.y);
 rr(-w/2,-h/2,w,h,10);ctx.clip();halfPlane(M,n,-1);ctx.clip();ctx.shadowColor='rgba(0,0,0,.5)';ctx.shadowBlur=14;ctx.scale(-1,1);face(lab,w,h);
 var g2=ctx.createLinearGradient(0,0,0,h);g2.addColorStop(0,'rgba(255,255,255,0)');g2.addColorStop(1,'rgba(0,0,0,.12)');ctx.fillStyle=g2;ctx.fillRect(-w/2,-h/2,w,h);ctx.restore();
 ctx.restore();ctx.restore()}
function draw(){var s=lastS,p=me(),l=L(),mine=!!legal(),sx=shakeT>0?Math.sin(shakeT*70)*7*shakeT/.35:0;
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,W,H);ctx.translate(sx,0);
 rr(2,2,W-4,H-4,22);var g=ctx.createLinearGradient(0,0,0,H);g.addColorStop(0,'#1c3a2b');g.addColorStop(1,'#0f2219');ctx.fillStyle=g;ctx.fill();
 if(mine){ctx.save();ctx.shadowColor='#ffd45a';ctx.shadowBlur=18;ctx.strokeStyle='#ffd45a';ctx.lineWidth=3;rr(3,3,W-6,H-6,21);ctx.stroke();ctx.restore()}
 if(!p||!s)return;
 var f=l.felt;if(!p.folded){ctx.strokeStyle='rgba(255,212,90,.28)';ctx.setLineDash([5,6]);ctx.lineWidth=1.5;ctx.beginPath();ctx.ellipse(f.x,f.y,f.rx,f.ry,0,0,Math.PI*2);ctx.stroke();ctx.setLineDash([])}
 if(!hand.length&&!p.folded&&p.stack)(mine&&legal().due===0?['Double-tap','to check']:l.side?['Tap chips,','flick up']:['Tap chips below,','then flick them up']).forEach(function(t,i){text(t,f.x,f.y-9+i*18,'600 14px '+F,'rgba(244,238,220,.62)')});
 ripples.forEach(function(r){if(r.t<0)return;var rad=10+r.t*(r.small?40:100);ctx.strokeStyle='rgba(255,233,168,'+Math.max(0,(r.small?.3:1)*(1-r.t/.6))+')';ctx.lineWidth=3;ctx.beginPath();ctx.ellipse(r.x,r.y,rad,rad*.6,0,0,Math.PI*2);ctx.stroke()});
 var hasCards=p.cards.length&&s.phase!=='lobby';
 if(!hasCards)text('Not in this hand',l.cx,l.cy,'500 15px '+F,'rgba(244,238,220,.55)');
 else if(foldT<1){var e=1-Math.pow(1-dealT,3),dy=(1-e)*-(l.cy+l.ch)+(drag&&drag.kind==='cards'&&drag.moved?Math.min(0,drag.dy):0)-Math.max(0,foldT)*(l.cy+l.ch+40);
  ctx.globalAlpha=1-Math.max(0,foldT);var vis=!cardsHidden||peek;
  for(var k=0;k<2;k++){var c=cardPos(k);drawCard(k,p.cards[k]==='XX'?'':p.cards[k],c.x,c.y+dy,c.rot+(1-e)*(k?-.5:.5),vis?1:open)}ctx.globalAlpha=1;
  if(drag&&drag.kind==='cards'&&drag.moved&&drag.dy<-110){rr(l.cx-80,l.cy-16,160,32,16);ctx.fillStyle='rgba(150,30,25,.92)';ctx.fill();text('Let go, then tap Fold',l.cx,l.cy,'700 14px '+F,'#fff')}}
 else text('Folded',l.cx,l.cy,'600 17px '+F,'rgba(244,238,220,.55)');
 var dragging=drag&&drag.kind==='hand';hand.forEach(function(c,i){var tx=dragging?drag.x:f.x,ty=dragging?drag.y:f.y+8;c.x+=(tx+((i%3)-1)*4-c.x)*.35;c.y+=(ty-c.y)*.35;chip(c,i)});
 if(hand.length)text(fmt(sum(hand))+'  \u2191 flick',f.x,f.y-f.ry-13,'800 16px '+F,'#ffe9a8');
 var list=rack();rr(8,l.rackY-58,W-16,96,18);ctx.fillStyle='rgba(0,0,0,.28)';ctx.fill();
 text('Your chips '+fmt(p.stack)+(p.bet?' \u00b7 in front '+fmt(p.bet):''),W/2,l.rackY-44,'700 12px '+F,'#ffd45a');
 list.forEach(function(d,i){var r=rackPt(i,list.length),n=inv[d.v]||0;for(var k=0;k<Math.min(n,7);k++)chip({d:d,x:r.x,y:r.y+8},k);
  if(!n){ctx.strokeStyle='rgba(255,255,255,.14)';ctx.lineWidth=1;ctx.beginPath();ctx.ellipse(r.x,r.y+8,R,R*TILT,0,0,Math.PI*2);ctx.stroke()}text('\u00d7'+n,r.x,r.y+36,'600 11px '+F,'rgba(244,238,220,.6)')});
 fly.forEach(function(c){chip(c,0,c.a)});
 if(hint){ctx.globalAlpha=Math.min(1,hint.a*2);ctx.font='600 13px '+F;var hw=Math.min(W-30,ctx.measureText(hint.t).width+28);rr(W/2-hw/2,f.y-14,hw,28,14);ctx.fillStyle=hint.bad?'rgba(130,32,24,.94)':'rgba(10,14,12,.9)';ctx.fill();text(hint.t,W/2,f.y,'600 13px '+F,'#fff');ctx.globalAlpha=1}
}
function tick(dt){var p=me();
 if(p&&!drag&&!fly.length){if(invTotal()+sum(hand)!==p.stack){hand=sum(hand)<=p.stack?hand:[];inv=nice(p.stack-sum(hand));sync()}}
 var red=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches,k=red?1:Math.min(1,dt*12);
 open+=(openTarget-open)*k;for(var i=0;i<2;i++){peel[i]+=(peelTarget[i]-peel[i])*(red?1:Math.min(1,dt*18));if(peel[i]<.01&&!peelTarget[i])peelPt[i]=peelPt[i]&&drag&&drag.k===i?peelPt[i]:peelPt[i]}
 if(dealT<1)dealT=red?1:Math.min(1,dealT+dt*2.2);if(foldT>=0&&foldT<1)foldT=red?1:Math.min(1,foldT+dt*2.4);
 fly=fly.filter(function(c){c.vy+=500*dt;c.x+=c.vx*dt;c.y+=c.vy*dt;c.a-=dt*1.4;c.ph+=dt*40;return c.a>0&&c.y>-60});
 hand.forEach(function(c){c.wob=(c.wob||0)*Math.exp(-4*dt);c.ph=(c.ph||0)+dt*30});
 ripples=ripples.filter(function(r){r.t+=dt;return r.t<.6});if(hint){hint.a-=dt*.6;if(hint.a<=0)hint=null}shakeT=Math.max(0,shakeT-dt)}
function resize(){var r=cv.getBoundingClientRect();dpr=Math.min(window.devicePixelRatio||1,2.5);W=Math.max(280,r.width);H=Math.max(150,r.height);cv.width=Math.round(W*dpr);cv.height=Math.round(H*dpr)}
var last=0;function loop(now){var dt=Math.min(.05,(now-(last||now))/1000);last=now;if(!document.hidden&&cv.offsetParent){var box=cv.getBoundingClientRect();if(Math.abs(box.width-W)>1||Math.abs(box.height-H)>1)resize();tick(dt);draw()}requestAnimationFrame(loop)}
function cover(){openTarget=0;peelTarget=[0,0];drag=null}
window.addEventListener('blur',cover);document.addEventListener('visibilitychange',cover);
window.TPPhone={render:render,cover:cover,toss:toss,stack:function(n){setHand(n);sync()},knock:function(){var f=L().felt;knock(f.x,f.y,false)}};resize();requestAnimationFrame(loop);if(S())render(S());
})();
"""
FX_SCRIPTS={'/fx/table.js':SOUND_FX_JS+TABLE_FX_JS,'/fx/phone.js':SOUND_FX_JS+PHONE_FX_JS}
# --- FX END ---

TABLE=Table()
STATEFILE=None
def no_lan_hosts():return []
LAN_HOSTS=no_lan_hosts  # The Android adapter replaces this with a lookup of the phone's hotspot address.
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
    def invite_host(self,seated):
        # The host phone plays at 127.0.0.1, which friends cannot open. The Android app supplies
        # its hotspot address through LAN_HOSTS; everyone else already used a shareable address.
        host=self.headers.get('Host','')
        if seated and re.fullmatch(r'(127\.0\.0\.1|localhost)(:[0-9]{1,5})?',host):
            found=LAN_HOSTS()
            if found:return f'{found[0]}:{self.server.server_port}'
        return host
    def do_GET(self):
        path=urlparse(self.path)
        if path.path=='/':self.sendbody(200,HTML.encode(),'text/html; charset=utf-8')
        elif path.path=='/table':self.sendbody(200,TABLE_HTML.encode(),'text/html; charset=utf-8')
        elif path.path in FX_SCRIPTS:self.sendbody(200,FX_SCRIPTS[path.path].encode(),'text/javascript; charset=utf-8')
        elif path.path=='/table/state':
            with LOCK:body=jsonbody(TABLE.table_snapshot())
            self.sendbody(200,body,'application/json; charset=utf-8')
        elif path.path in ('/invite','/invite.svg'):
            # The public table page needs shared mode; a seated player may always invite friends.
            token=parse_qs(path.query).get('token',[''])[0]
            with LOCK:
                seated=bool(token) and any(secrets.compare_digest(p['token'],token) for p in TABLE.players)
                if not TABLE.players or not (seated or TABLE.settings.get('sharedTable',False)):
                    self.js({'error':'Ask the host to enable shared table mode after joining.'},403);return
                code=TABLE.code
            try:
                url=join_url_from_host(self.invite_host(seated),code)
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
        elif kind=='seats':TABLE.reorder(token,data.get('order'))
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
    print('\nTRAIN POKER • v8 • Offline LAN • Virtual chips only')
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
