import subprocess, os, time, pathlib, json, urllib.request, re, shutil, xml.etree.ElementTree as ET
root=pathlib.Path(__file__).resolve().parents[1]
adb=shutil.which('adb')
if not adb: raise SystemExit('Install Android SDK platform-tools and put adb on PATH')
apk=pathlib.Path(os.environ.get('TRAIN_POKER_APK',str(root/'app/build/outputs/apk/debug/app-debug.apk')))
pkg='com.trainpoker.host'
def run(*args,check=True,timeout=35):
    return subprocess.run([adb,*args],capture_output=True,text=True,check=check,timeout=timeout).stdout.strip()
def shell(*args,check=True,timeout=35):
    return run('shell',*args,check=check,timeout=timeout)
def wait_for(fn,seconds,what):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        try:
            value=fn()
            if value:return value
        except (OSError, subprocess.SubprocessError, ET.ParseError): pass
        time.sleep(2)
    raise RuntimeError('Timed out '+what)
def screen():
    shell('uiautomator','dump','/sdcard/trainpoker-ui.xml',timeout=35)
    return ET.fromstring(shell('cat','/sdcard/trainpoker-ui.xml'))
def tap_text(text):
    def find():
        for n in screen().iter('node'):
            if n.attrib.get('text','').casefold()==text.casefold() and n.attrib.get('enabled')=='true':
                x1,y1,x2,y2=map(int,re.findall(r'\d+',n.attrib['bounds']))
                return (str((x1+x2)//2),str((y1+y2)//2))
        # Not on screen: the lower buttons are below the fold on a small phone.
        shell('input','swipe','160','500','160','250','300')
    coords=wait_for(find,70,'finding '+text)
    shell('input','tap',*coords)
def snapshot():
    with urllib.request.urlopen('http://127.0.0.1:18765/table/state',timeout=5) as resp:
        return json.load(resp)
print('Waiting for Android boot...',flush=True)
wait_for(lambda: shell('getprop','sys.boot_completed',check=False,timeout=10)=='1',360,'Android boot')
print('PASS Android emulator booted:',shell('getprop','ro.build.version.release'),flush=True)
if shell('getprop','ro.kernel.qemu') != '1': raise SystemExit('This test clears the app data; run it ONLY on a disposable Android emulator.')
if not apk.is_file(): raise SystemExit('Build the APK before testing')
print(run('install','-r',str(apk),timeout=100),flush=True)
shell('pm','clear',pkg,timeout=80)
shell('pm','grant',pkg,'android.permission.POST_NOTIFICATIONS',check=False)
shell('input','keyevent','KEYCODE_WAKEUP')
shell('wm','dismiss-keyguard',check=False)
shell('am','start','-n',pkg+'/.MainActivity')
tap_text('2. Host game')
run('forward','tcp:18765','tcp:8765')
s=wait_for(snapshot,100,'local HTTP server startup')
assert s['phase']=='lobby' and len(s['players'])==0
print('PASS native app started the actual Python HTTP server',flush=True)
# Verify foreground service persists when activity is no longer foreground.
shell('input','keyevent','KEYCODE_HOME')
time.sleep(2)
assert snapshot()['phase']=='lobby'
print('PASS server reachable from background',flush=True)
env=os.environ.copy();env['TRAIN_POKER_TEST_PORT']='18765'
subprocess.run(['node',str(root/'tests/test_browser_flow.cjs')],env=env,check=True,timeout=160)
before=snapshot();assert before['session']>1 and len(before['players'])==6
print('PASS six browser clients + shared table against APK server',flush=True)
shell('am','start','-n',pkg+'/.MainActivity')
tap_text('Stop hosting')
tap_text('Stop')
def is_stopped():
    try:snapshot();return False
    except OSError:return True
wait_for(is_stopped,60,'native stop')
print('PASS native Stop hosting closed the server',flush=True)
tap_text('2. Host game')
after=wait_for(snapshot,100,'native restart')
assert after['session']==before['session'] and [(p['name'],p['stack']) for p in after['players']]==[(p['name'],p['stack']) for p in before['players']]
print('PASS native restart preserved game state',flush=True)
shell('input','keyevent','KEYCODE_SLEEP')
time.sleep(4)
assert snapshot()['session']==before['session']
print('PASS server responds while screen off',flush=True)
shell('input','keyevent','KEYCODE_WAKEUP')
shell('wm','dismiss-keyguard',check=False)
shell('am','force-stop',pkg)
wait_for(is_stopped,40,'force-stop')
shell('am','start','-n',pkg+'/.MainActivity')
tap_text('2. Host game')
assert wait_for(snapshot,100,'force-stop recovery')['session']==before['session']
print('PASS force-stop recovery retained session',flush=True)
print('ANDROID EMULATOR E2E PASSED',flush=True)
