import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
import winreg

from desktop import U, client, is_game


MODES={'compact':'小窗置顶','main':'主窗口置顶','off':'不置顶'}
PREF_KEY=r'Software\赏金远航垂钓助手'


def read_preference(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as key:
            return winreg.QueryValueEx(key,name)[0]
    except OSError:
        return None


def load_mode():
    mode=read_preference('DisplayMode')
    return mode if isinstance(mode,str) and mode in MODES else 'compact'


def load_skill_threshold():
    threshold=read_preference('SkillThreshold')
    return threshold if threshold in (3,4) else 4


def save_skill_threshold(threshold):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as key:
        winreg.SetValueEx(key,'SkillThreshold',0,winreg.REG_DWORD,threshold)


def save_mode(mode):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as key:
        winreg.SetValueEx(key,'DisplayMode',0,winreg.REG_SZ,mode)


class MonitorInfo(C.Structure):
    _fields_=[('size',W.DWORD),('monitor',W.RECT),('work',W.RECT),('flags',W.DWORD)]


U.GetWindowLongW.argtypes=[W.HWND,C.c_int]
U.GetWindowLongW.restype=W.LONG
U.SetWindowLongW.argtypes=[W.HWND,C.c_int,W.LONG]
U.SetWindowLongW.restype=W.LONG
U.SetWindowPos.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT]
U.MonitorFromWindow.argtypes=[W.HWND,W.DWORD]
U.MonitorFromWindow.restype=W.HANDLE
U.GetMonitorInfoW.argtypes=[W.HANDLE,C.POINTER(MonitorInfo)]
if hasattr(U,'GetDpiForWindow'):
    U.GetDpiForWindow.argtypes=[W.HWND]
    U.GetDpiForWindow.restype=W.UINT

GWL_EXSTYLE=-20
WS_EX_LAYERED=0x80000
WS_EX_TRANSPARENT=0x20
WS_EX_NOACTIVATE=0x08000000
SWP_NOACTIVATE=0x10
SWP_SHOWWINDOW=0x40
SWP_HIDEWINDOW=0x80
SWP_NOMOVE=0x02
SWP_NOSIZE=0x01
SWP_NOZORDER=0x04
HWND_TOPMOST=-1
WINDOW_ORDER_ONLY=SWP_NOACTIVATE|SWP_NOMOVE|SWP_NOSIZE


class GameOverlay:
    def __init__(self,root):
        self.window=tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.title('垂钓观察窗')
        self.window.configure(bg='#12202a')
        self.window.attributes('-toolwindow',True,'-disabled',True,'-alpha',.94)
        self.canvas=tk.Canvas(self.window,bg='#12202a',highlightthickness=0,bd=0)
        self.canvas.pack(fill='both',expand=True)
        self.window.update_idletasks()
        self.hwnd=U.GetAncestor(self.window.winfo_id(),2)
        style=U.GetWindowLongW(self.hwnd,GWL_EXSTYLE)
        C.set_last_error(0)
        if not U.SetWindowLongW(self.hwnd,GWL_EXSTYLE,
                                style|WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE):
            error=C.get_last_error()
            if error:
                self.window.destroy()
                raise C.WinError(error)
        self.front=None
        self.game=False
        self.box=None
        self.painted=None
        self.lowered_panel=None

    def restore_panel(self):
        if self.lowered_panel is not None:
            U.SetWindowPos(self.lowered_panel,HWND_TOPMOST,0,0,0,0,WINDOW_ORDER_ONLY)
            self.lowered_panel=None

    def hide(self):
        if self.box is not None:
            U.SetWindowPos(self.hwnd,None,0,0,0,0,
                           SWP_HIDEWINDOW|SWP_NOACTIVATE|SWP_NOMOVE|SWP_NOSIZE|SWP_NOZORDER)
            self.box=None

    def refresh(self,status,r,held,active,stats,panel=None):
        front=U.GetForegroundWindow()
        if front!=self.front:
            self.front=front
            self.game=is_game(front)
        if not self.game or U.IsIconic(front):
            self.restore_panel()
            self.hide()
            return
        try:
            b=client(front)
        except RuntimeError:
            self.restore_panel()
            self.hide()
            return
        left,top=b['left'],b['top']
        right,bottom=left+b['width'],top+b['height']
        if panel is not None:
            bounds=W.RECT()
            overlaps=(active and not U.IsIconic(panel) and U.GetWindowRect(W.HWND(panel),C.byref(bounds))
                      and bounds.left<right and bounds.right>left and bounds.top<bottom and bounds.bottom>top)
            if not overlaps:
                self.restore_panel()
                self.hide()
                return
            if self.lowered_panel!=panel:
                U.SetWindowPos(panel,-2,0,0,0,0,WINDOW_ORDER_ONLY)
                U.SetWindowPos(panel,front,0,0,0,0,WINDOW_ORDER_ONLY)
                self.lowered_panel=panel
        monitor=MonitorInfo()
        monitor.size=C.sizeof(monitor)
        area=None
        if U.GetMonitorInfoW(U.MonitorFromWindow(front,2),C.byref(monitor)):
            area=monitor.work
            left,top=max(left,area.left),max(top,area.top)
            right,bottom=min(right,area.right),min(bottom,area.bottom)
        if right-left<200 or bottom-top<100:
            self.hide()
            return
        dpi=(U.GetDpiForWindow(front) or 96) if hasattr(U,'GetDpiForWindow') else 96
        scale=min(dpi/96,(right-left-12)/214,(bottom-top-10)/58)
        fight=bool(active and r and r.bar and r.circle is not None)
        height=58 if fight else 40
        w,h=round(214*scale),round(height*scale)
        margin=round(5*scale)
        x,y=right-w-margin,bottom-h-margin
        # Prefer unused desktop space so even a cue at a corner stays visible.
        if area is not None:
            if bottom+margin+h<=area.bottom:
                y=bottom+margin
            elif right+margin+w<=area.right:
                x=right+margin
            elif top-margin-h>=area.top:
                y=top-margin-h
            elif left-margin-w>=area.left:
                x=left-margin-w
        box=(x,y,w,h)
        focus=r.focus if active and r else None
        fish=round(r.fish) if fight and r.fish is not None else None
        circle=round(r.circle) if fight else None
        state=(status,focus,circle,fish,held,active,stats,scale)
        if state!=self.painted:
            self.draw(*state)
            self.painted=state
        if box!=self.box:
            if not U.SetWindowPos(self.hwnd,HWND_TOPMOST,*box,SWP_SHOWWINDOW|SWP_NOACTIVATE):
                raise C.WinError(C.get_last_error())
            self.box=box

    def draw(self,status,focus,circle,fish,held,active,stats,scale):
        c=self.canvas
        c.delete('all')
        def coord(n):
            return round(n*scale)
        def text(x,y,value,color,size,anchor='w',bold=False):
            return c.create_text(coord(x),coord(y),anchor=anchor,text=value,fill=color,
                                 font=('Microsoft YaHei UI',-coord(size),'bold' if bold else 'normal'))
        def marker(x):
            return coord(10+142*max(0,min(1,(x-300)/360)))
        accent='#77ded3' if active else '#9cafbb'
        c.create_oval(coord(7),coord(8),coord(12),coord(13),fill=accent,outline='')
        title=text(17,11,status,'#edf4f5',12,bold=True)
        # Leave room for focus at the right even at a different game DPI.
        cut=len(status)
        while cut and c.bbox(title)[2]>coord(140):
            cut-=1
            c.itemconfigure(title,text=status[:cut]+'…')
        text(207,11,'专注 '+(str(focus)+'/10' if focus is not None else '—'),
             '#e9bd75',12,'e')
        if circle is not None:
            y=coord(29)
            c.create_line(coord(10),y,coord(152),y,fill='#45606e',width=coord(3))
            x=marker(circle)
            c.create_rectangle(x-coord(7),y-coord(4),x+coord(7),y+coord(4),outline='#e9bd75')
            if fish is not None:
                x=marker(fish)
                c.create_line(x,y-coord(6),x,y+coord(6),fill='#edf4f5',width=coord(2))
            text(207,29,'按住 →' if held else '← 松开',accent,11,'e')
        footer=47 if circle is not None else 29
        casts,hooks,skills=stats
        text(7,footer,f'抛竿 {casts}   提竿 {hooks}   Q {skills}','#b5c4cc',11)
        text(207,footer,'空格停止' if active else '空格开始',accent,11,'e')
