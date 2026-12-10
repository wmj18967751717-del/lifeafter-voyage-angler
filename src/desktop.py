import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import mss
import numpy as np
from control import Controller, Options
from vision import Vision

U=C.WinDLL('user32',use_last_error=True)
K=C.WinDLL('kernel32',use_last_error=True)
U.GetForegroundWindow.restype=W.HWND
U.GetAncestor.argtypes=[W.HWND,W.UINT]
U.GetAncestor.restype=W.HWND
U.WindowFromPoint.argtypes=[W.POINT]
U.WindowFromPoint.restype=W.HWND
WindowVisitor=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
U.EnumWindows.argtypes=[WindowVisitor,W.LPARAM]
U.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
U.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
U.IsWindowVisible.argtypes=[W.HWND]
U.IsIconic.argtypes=[W.HWND]
U.ShowWindowAsync.argtypes=[W.HWND,C.c_int]
U.SetForegroundWindow.argtypes=[W.HWND]
K.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]
K.OpenProcess.restype=W.HANDLE
K.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
K.CloseHandle.argtypes=[W.HANDLE]
GAME_TITLES=('明日之后','明日之後','lifeafter')


class Mouse(C.Structure):
    _fields_=[('x',W.LONG),('y',W.LONG),('data',W.DWORD),('flags',W.DWORD),
              ('time',W.DWORD),('extra',C.c_size_t)]

class Key(C.Structure):
    _fields_=[('vk',W.WORD),('scan',W.WORD),('flags',W.DWORD),('time',W.DWORD),
              ('extra',C.c_size_t)]

class Payload(C.Union):
    _fields_=[('mouse',Mouse),('key',Key)]

class Input(C.Structure):
    _fields_=[('kind',W.DWORD),('data',Payload)]

def send(action):
    event=Input()
    if action in ('down','up'):
        event.data.mouse.flags=2 if action=='down' else 4
    else:
        event.kind=1
        event.data.key.scan=0x10  # Q on a standard PC keyboard
        event.data.key.flags=8 if action=='qdown' else 10
    if U.SendInput(1,C.byref(event),C.sizeof(event))!=1:
        raise OSError('Windows 未接受输入，请确认游戏和助手使用相同的权限级别')

def is_game(hwnd):
    if not hwnd or not U.IsWindowVisible(hwnd):
        return False
    rect=W.RECT()
    if not U.IsIconic(hwnd) and (not U.GetClientRect(W.HWND(hwnd),C.byref(rect))
                                 or rect.right<320 or rect.bottom<200):
        return False
    title=C.create_unicode_buffer(256)
    U.GetWindowTextW(hwnd,title,len(title))
    caption=title.value.strip().casefold()
    game_title=caption in GAME_TITLES
    pid=W.DWORD()
    U.GetWindowThreadProcessId(hwnd,C.byref(pid))
    handle=K.OpenProcess(0x1000,False,pid.value)
    if not handle:
        return game_title
    try:
        size=W.DWORD(32768)
        name=C.create_unicode_buffer(size.value)
        if K.QueryFullProcessImageNameW(handle,0,name,C.byref(size)):
            p=Path(name.value)
            if p.name.casefold() not in ('lifeafter.exe','mingrizhihou.exe'):
                return False
            if caption.rsplit(' - ',1)[-1] in GAME_TITLES:
                return True
            return any((folder/'mrzh_launcher.exe').is_file() for folder in p.parents[:4])
    finally:
        K.CloseHandle(handle)
    return game_title

def game_window():
    front=U.GetForegroundWindow()
    if is_game(front):
        return front
    found=[]
    @WindowVisitor
    def visit(hwnd,_):
        if is_game(hwnd):
            found.append(hwnd)
            return False
        return True
    U.EnumWindows(visit,0)
    return found[0] if found else None

def client(hwnd):
    rect=W.RECT()
    origin=W.POINT()
    if not U.GetClientRect(W.HWND(hwnd),C.byref(rect)) or not U.ClientToScreen(W.HWND(hwnd),C.byref(origin)):
        raise RuntimeError('无法定位游戏窗口')
    if rect.right<320 or rect.bottom<200:
        raise RuntimeError('请恢复游戏窗口后再开始')
    return dict(left=origin.x,top=origin.y,width=rect.right,height=rect.bottom)

class Engine:
    def __init__(self):
        self.events=SimpleQueue()
        self.stop=Event()
        self.stop.set()
        self.quit=Event()
        self.worker=None
        self.lock=Lock()
        self.held=False
        self.left_edge_since=None
        self.left_edge_retried=False
        self.tap_up_at=None
        self.tap_released_at=float('-inf')
        self.q_release_at=None
        self.options=Options()
        self.stats={'cast':0,'hook':0,'skill':0}
        self.latest=None
        self.panel=None

    def toggle(self):
        if self.stop.is_set():
            self.start()
        else:
            self.pause()

    def start(self):
        if self.worker and self.worker.is_alive() and self.stop.is_set():
            self.worker.join()
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            hwnd=game_window()
            if not hwnd:
                self.events.put('未找到明日之后游戏窗口，请打开官方 PC 客户端后点开始')
                return
            # A panel click gives this process foreground activation rights.
            if U.IsIconic(hwnd):
                U.ShowWindowAsync(hwnd,9)
            if U.GetForegroundWindow()!=hwnd:
                U.SetForegroundWindow(hwnd)
            self.stop.clear()
            self.worker=Thread(target=self.run,args=(hwnd,),daemon=True)
            self.worker.start()

    def release_mouse(self):
        if self.held or self.tap_up_at is not None:
            send('up')
            self.held=False
            self.tap_released_at=monotonic()
            self.tap_up_at=None

    def release(self):
        self.release_mouse()
        self.left_edge_since=None
        self.left_edge_retried=False
        if self.q_release_at is not None:
            send('qup')
            self.q_release_at=None

    def pause(self):
        self.stop.set()
        with self.lock:
            self.release()

    def stalled_hold(self,act,reading):
        # With the button continuously down, a ring still pinned at the left
        # stop cannot be following a clearly visible fish far to the right.
        if act!='hold' or not self.held or not self.options.occlusion_assist:
            self.left_edge_since=None
            self.left_edge_retried=False
            return False
        if not reading or not reading.bar or reading.circle is None or reading.fish is None:
            self.left_edge_since=None
            return False
        if reading.circle>330 or reading.fish-reading.circle<40:
            self.left_edge_since=None
            if reading.circle>340:
                self.left_edge_retried=False
            return False
        now=monotonic()
        if self.left_edge_since is None:
            self.left_edge_since=now
        if now-self.left_edge_since<.30 or self.left_edge_retried:
            return False
        self.left_edge_retried=True
        return True

    def output(self,act,hwnd,skip_point=None,interrupt_tap=False,also_skill=False,reading=None):
        with self.lock:
            if self.stop.is_set() or U.GetForegroundWindow()!=hwnd:
                self.release()
                return False
            if self.q_release_at is not None and (monotonic()>=self.q_release_at or act in ('hook','skip')):
                send('qup')
                self.q_release_at=None
            if self.tap_up_at is not None and (monotonic()>=self.tap_up_at or interrupt_tap
                                               or act in ('hook','hold','skip')):
                self.release_mouse()
            if act!='hold' and self.held:
                self.release_mouse()
            if self.stalled_hold(act,reading):
                self.release_mouse()
                if self.stop.wait(.025) or self.stop.is_set() or U.GetForegroundWindow()!=hwnd:
                    return False
            if act in ('cast','recast_tap','hook') or (act=='hold' and not self.held):
                point=W.POINT()
                if not U.GetCursorPos(C.byref(point)):
                    return False
                if U.GetAncestor(U.WindowFromPoint(point),2)!=hwnd:
                    bounds=client(hwnd)
                    point=W.POINT(bounds['left']+bounds['width']//2,bounds['top']+bounds['height']//2)
                    if (U.GetAncestor(U.WindowFromPoint(point),2)!=hwnd or
                            U.GetForegroundWindow()!=hwnd or not U.SetCursorPos(point.x,point.y)):
                        return False
            if act=='hold' and not self.held:
                send('down')
                self.held=True
            if act=='skip' and skip_point is not None:
                bounds=client(hwnd)
                x,y=skip_point
                if not (0<=x<bounds['width'] and 0<=y<bounds['height']):
                    return False
                original=W.POINT()
                if not U.GetCursorPos(C.byref(original)):
                    return False
                target=W.POINT(bounds['left']+x,bounds['top']+y)
                if U.GetAncestor(U.WindowFromPoint(target),2)!=hwnd:
                    return False
                try:
                    if not U.SetCursorPos(bounds['left']+x,bounds['top']+y):
                        return False
                    if self.stop.wait(.025) or U.GetForegroundWindow()!=hwnd:
                        return False
                    send('down')
                    try:
                        self.stop.wait(.035)
                    finally:
                        send('up')
                    self.events.put('已点击右上角「跳过」，等待 3 秒后摇和操作提示恢复')
                finally:
                    if U.GetForegroundWindow()==hwnd:
                        U.SetCursorPos(original.x,original.y)
            if (act=='skill' or also_skill) and self.options.skill:
                if self.stop.is_set() or U.GetForegroundWindow()!=hwnd:
                    return False
                send('qdown')
                self.q_release_at=monotonic()+.035
                self.stats['skill']+=1
                self.events.put(f'专注度已达到 {self.options.skill_threshold} 格，已按 Q')
            if act in ('cast','recast_tap','hook'):
                if self.tap_up_at is not None:
                    return
                # A render frame may have lasted longer than the last tap.
                # The game needs a distinct up edge before the next press.
                gap=self.tap_released_at+.017-monotonic()
                if gap>0 and self.stop.wait(gap):
                    return False
                if self.stop.is_set() or U.GetForegroundWindow()!=hwnd:
                    return False
                if act=='hook':
                    send('down')
                    try:
                        self.stop.wait(.035)
                    finally:
                        send('up')
                else:
                    send('down')
                    self.tap_up_at=monotonic()+.026
                if act!='recast_tap':
                    self.stats[act]+=1
                    self.events.put({'cast':'已轻点抛竿','hook':'识别到咬钩，已提竿'}[act])

    def run(self,hwnd):
        try:
            cv2.setNumThreads(2)
            with mss.mss() as cap:
                control=Controller(monotonic())
                next_align=0.
                visible=False
                calibrated=False
                while not self.stop.is_set():
                    start=monotonic()
                    front=U.GetForegroundWindow()
                    if front!=hwnd and is_game(front):
                        hwnd=front
                        visible=False
                    if front!=hwnd or U.IsIconic(hwnd):
                        if visible:
                            self.events.put('等游戏回到前台后继续')
                        visible=False
                        with self.lock:
                            self.release()
                        self.latest=(None,'运行中 · 等游戏回到前台',False,0)
                        self.stop.wait(.09)
                        continue
                    try:
                        bounds=client(hwnd)
                        grab_started=monotonic()
                        frame=np.asarray(cap.grab(bounds))[:,:,:3]
                        sampled_at=(grab_started+monotonic())*.5
                    except (RuntimeError,mss.exception.ScreenShotError):
                        if U.IsIconic(hwnd) or U.GetForegroundWindow()!=hwnd:
                            continue
                        raise
                    if not visible:
                        with self.lock:
                            self.release()
                        if not control.first:
                            control.resync(start)
                        cursor=W.POINT()
                        if U.GetCursorPos(C.byref(cursor)) and not (
                                bounds['left']<=cursor.x<bounds['left']+bounds['width'] and
                                bounds['top']<=cursor.y<bounds['top']+bounds['height']):
                            if U.GetForegroundWindow()==hwnd and not self.stop.is_set():
                                U.SetCursorPos(bounds['left']+bounds['width']//2,bounds['top']+bounds['height']//2)
                        vision=Vision()
                        next_align=0.
                        visible=True
                        self.events.put('游戏窗口已就绪')
                    if vision.shape!=frame.shape[:2]:
                        vision.use_window_layout(frame)
                        calibrated=False
                    seeking_bite=control.recasting or (vision.rail_y is None and
                                 (control.first or control.after_cast or control.was_waiting))
                    assist=(self.options.occlusion_assist and control.skip_at is None and
                            (control.fighting or (control.bite_latched and not control.recasting)))
                    acquire=(self.options.occlusion_assist and control.recasting and control.skip_at is None)
                    r=vision.read(frame,seeking_bite=seeking_bite,assist=assist,acquire=acquire)
                    # The first action never waits for template calibration.
                    if (not control.first and not calibrated and not (r.bite or r.bar or r.rail_visible or r.bar_ended)
                            and start>=next_align):
                        next_align=start+.65
                        if vision.calibrate(frame):
                            calibrated=True
                            r=vision.read(frame,seeking_bite=seeking_bite,assist=assist,acquire=acquire)
                    check_king=(control.skip_at is not None or control.fighting or r.bar_ended or
                                control.recasting or (not r.waiting and not r.bite and
                                (control.after_cast or (control.first and not r.active))))
                    if check_king and (control.skip_at is not None or not (r.bar or r.rail_visible)):
                        r.skip=vision.find_skip(frame,start)
                        r.skip_pending=vision.skip_candidate is not None and r.skip is None
                    if U.GetForegroundWindow()!=hwnd:
                        with self.lock:
                            self.release()
                        visible=False
                        continue
                    act=control.step(r,monotonic(),self.options,sampled_at=sampled_at)
                    if act=='pause':
                        self.events.put(control.status)
                        break
                    if self.output(act,hwnd,r.skip,interrupt_tap=r.bite or r.skip_pending,
                                   also_skill=control.skill_with_mouse,reading=r) is False:
                        if act=='skip':
                            control.skip_at=None
                        visible=False
                        self.stop.wait(.05)
                        continue
                    self.latest=(r,control.status, self.held, (monotonic()-start)*1000)
                    self.stop.wait(max(0,1/60-(monotonic()-start)))
        except Exception as exc:
            self.events.put(str(exc))
        finally:
            self.pause()
            self.latest=None
            self.events.put('已暂停')

    def hotkeys(self):
        # Reserve unmodified Space only in the client and the assistant. Windows'
        # MOD_NOREPEAT makes holding it one toggle and suppresses in-game jump.
        registered=False
        previous=None
        msg=W.MSG()
        try:
            while not self.quit.wait(.012):
                front=U.GetForegroundWindow()
                if front!=previous:
                    previous=front
                    eligible=bool(front) and (front==self.panel or is_game(front))
                    if eligible and not registered:
                        registered=bool(U.RegisterHotKey(None,81,0x4000,0x20))
                        if not registered:
                            self.events.put('空格热键被占用，请使用面板的开始／停止按钮')
                    elif registered and not eligible:
                        U.UnregisterHotKey(None,81)
                        registered=False
                while U.PeekMessageW(C.byref(msg),None,0x312,0x312,1):
                    if registered and msg.wParam==81 and U.GetForegroundWindow()==front:
                        self.toggle()
        finally:
            if registered:
                U.UnregisterHotKey(None,81)
