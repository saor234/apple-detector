import ctypes, time, sys, subprocess, re, random, os
from pathlib import Path
import cv2, numpy as np, mss, json
from ctypes import wintypes
MUMU_ROOT = Path(os.environ.get('MUMU_ROOT', r'C:\MuMuPlayer15'))
ADB = str(MUMU_ROOT / 'nx_device' / '15.0' / 'shell' / 'adb.exe')
MANAGER = str(MUMU_ROOT / 'nx_main' / 'MuMuManager.exe')
VM_INDEX = os.environ.get('MUMU_INDEX', '0')
SERIAL = os.environ.get('MUMU_ADB', '127.0.0.1:16384')
FLAGS = subprocess.CREATE_NO_WINDOW
console=ctypes.windll.kernel32.GetConsoleWindow()
if console: ctypes.windll.user32.ShowWindow(console, 0)
def adb(*args):
    p=subprocess.run([ADB,'-s',SERIAL,*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=FLAGS,timeout=15)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors='replace'))
    return p.stdout
def find_game_display():
    activities=adb('shell','dumpsys','activity','activities').decode(errors='replace')
    blocks=re.findall(r'Display #(\d+) \(activities from top to bottom\):(.*?)(?=Display #\d+ \(activities from top to bottom\):|\Z)',activities,re.S)
    logical=next ( (int(n) for n,body in blocks if 'com.br.top' in body), None )
    if logical is None: raise RuntimeError('Black Russia is not open in MuMu')
    displays=adb('shell','dumpsys','display').decode(errors='replace')
    match=re.search(r'mDisplayId='+str(logical)+r'\s+.*?mBaseDisplayInfo=DisplayInfo\{.*?uniqueId "local:(\d+)"',displays,re.S)
    if not match: raise RuntimeError('Cannot find game display identifier')
    return logical, match.group(1)

def screenshot():
    data=adb('exec-out','screencap','-p','-d',physical_display)
    png_start=data.find(bytes.fromhex('89504e470d0a1a0a'))
    if png_start < 0: raise RuntimeError('MuMu did not return a PNG screenshot: ' + data[:200].decode(errors='replace'))
    frame=cv2.imdecode(np.frombuffer(data[png_start:],dtype=np.uint8),cv2.IMREAD_COLOR)
    if frame is None: raise RuntimeError('Cannot read MuMu screen')
    return frame
try:
    subprocess.run([ADB,'connect',SERIAL],capture_output=True,creationflags=FLAGS,timeout=10,check=True)
    logical_display,physical_display=find_game_display()
    sample=cv2.imread(str(Path(__file__).with_name('apple_sample.png')))[25:125,55:160]
    frame=screenshot()
    H,W=frame.shape[:2]
    info=json.loads(subprocess.check_output([MANAGER,'info','-v',VM_INDEX],creationflags=FLAGS,timeout=20))
    hwnd=int((info if 'render_wnd' in info else info[VM_INDEX])['render_wnd'],16)
    user32=ctypes.windll.user32
    user32.SetProcessDPIAware()
    def bounds():
        rect=wintypes.RECT(); pt=wintypes.POINT(0,0)
        if not user32.GetClientRect(hwnd,ctypes.byref(rect)) or not user32.ClientToScreen(hwnd,ctypes.byref(pt)):
            raise RuntimeError('MuMu window not found; restart')
        return pt.x,pt.y,rect.right,rect.bottom
    left,top,rw,rh=bounds()
    grabber=mss.mss()
    desktop=grabber.monitors[0]
    image=np.array(grabber.grab(desktop))[:,:,:3]
    scale=min(1,(user32.GetSystemMetrics(0)-100)/image.shape[1],(user32.GetSystemMetrics(1)-150)/image.shape[0])
    preview=cv2.resize(image,None,fx=scale,fy=scale)
    x,y,w,h=map(int,cv2.selectROI('Select game field and press ENTER',preview,False,False))
    cv2.destroyAllWindows()
    if not w or not h: sys.exit()
    x=round(x/scale)+desktop['left']; y=round(y/scale)+desktop['top']
    w=round(w/scale); h=round(h/scale)
    if x<left or y<top or x+w>left+rw or y+h>top+rh:
        raise RuntimeError('Select the game field inside the MuMu window')
    offset_x=x-left; offset_y=y-top
    base=w/1350
    factor=0.5
    sample_gray=cv2.cvtColor(sample,cv2.COLOR_BGR2GRAY)
    templates=[cv2.resize(sample_gray,None,fx=base*v*factor,fy=base*v*factor) for v in (0.8,0.9,1,1.1,1.2)]
    shell=subprocess.Popen([ADB,'-s',SERIAL,'shell'],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS)
    time.sleep(2)
    last=0
    next_delay=random.uniform(0.02, 0.05)
    while not (ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000):
        left,top,current_w,current_h=bounds()
        if (current_w,current_h)!=(rw,rh): raise RuntimeError('MuMu window size changed; restart')
        field=np.array(grabber.grab({'left':left+offset_x,'top':top+offset_y,'width':w,'height':h}))[:,:,:3]
        field=cv2.resize(cv2.cvtColor(field,cv2.COLOR_BGR2GRAY),None,fx=factor,fy=factor,interpolation=cv2.INTER_AREA)
        best=(0,None,None)
        for t in templates:
            if t.shape[0]>field.shape[0] or t.shape[1]>field.shape[1]: continue
            _,score,_,loc=cv2.minMaxLoc(cv2.matchTemplate(field,t,cv2.TM_CCOEFF_NORMED))
            if score>best[0]: best=(score,loc,t.shape)
        if best[0]>0.75 and time.monotonic()-last>next_delay:
            _,(px,py),shape=best
            tx=round((offset_x+(px+shape[1]/2)/factor)*W/rw)
            ty=round((offset_y+(py+shape[0]/2)/factor)*H/rh)
            if shell.poll() is not None: raise RuntimeError('MuMu input connection closed')
            shell.stdin.write(f'input -d {logical_display} tap {tx} {ty}\n'.encode())
            shell.stdin.flush()
            last=time.monotonic()
            next_delay=random.uniform(0.02, 0.05)
        time.sleep(0.005)
except Exception as e:
    if console: ctypes.windll.user32.ShowWindow(console, 5)
    print('Error:',e,flush=True)
    input('Press Enter to close...')



