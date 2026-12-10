import os
import sys
import tkinter as tk
from tkinter import simpledialog
import webbrowser
from pathlib import Path
from threading import Thread
from time import strftime
from desktop import Engine, U
from overlay import GameOverlay, MODES, load_mode, save_mode, load_skill_threshold, save_skill_threshold

BG='#101820'
PANEL='#192530'
CARD='#223341'
INK='#edf4f5'
DIM='#9cafbb'
SEA='#77ded3'
GOLD='#e9bd75'
FONT='Microsoft YaHei UI'

def label(parent,text,size=10,color=INK,bg=None,bold=False,**kw):
    return tk.Label(parent,text=text,fg=color,bg=bg or parent['bg'],
                    font=(FONT,size,'bold' if bold else 'normal'),**kw)

def button(parent,text,command,bg=CARD,fg=INK):
    return tk.Button(parent,text=text,command=command,bg=bg,fg=fg,activebackground='#385164',
                     activeforeground='white',font=(FONT,10,'bold'),relief='flat',bd=0,
                     cursor='hand2',padx=12,pady=8)

STARTUP_NOTICE=(
    ('账号风险','本助手使用 Python 开发，未修改《明日之后》的游戏包体。自动钓鱼会模拟鼠标和键盘操作，仍有封号风险。请自行判断是否使用。'),
    ('推荐玩法','建议单人出航时选择「满舱船长」。本期活动只持续一周，助手先以基础版发布，主要适配这一专长的单人钓鱼流程。'),
    ('组队提醒','组队远航时，建议在第 5 至第 7 站暂停助手，改为手动钓鱼。多人技能接连触发时，动画可能遮住感叹号或搏鱼条，导致漏提竿或跟丢鱼。'),
)


class StartupNotice(simpledialog.Dialog):
    def body(self,master):
        self.configure(bg=BG)
        self.resizable(False,False)
        master.configure(bg=BG,padx=14,pady=6)
        width=min(round(self.winfo_fpixels('300p')),self.winfo_screenwidth()-80)
        for heading,paragraph in STARTUP_NOTICE:
            label(master,heading,11,GOLD if heading=='账号风险' else SEA,bold=True).pack(anchor='w',pady=(9,2))
            label(master,paragraph,10,wraplength=width,justify='left').pack(anchor='w')

    def buttonbox(self):
        button(self,'我知道了',self.cancel,SEA,BG).pack(anchor='e',padx=19,pady=(2,14))
        self.bind('<Return>',self.cancel)
        self.bind('<Escape>',self.cancel)


GUIDE=[
 ('开航前 · 选专长','想练基本操作，可以先试满舱船长。它的技能能给下一竿增加鱼获。巨物猎手适合冲大鱼，独杆钓神适合重复钓订单鱼，航海向导可以支援全队。登船后到甲板上的远航之星领一件道具。'),
 ('前两站 · 先认订单','订单进度全队共享。先看限时订单的目标，再看普通订单有没有同一种鱼。两单目标相同，可以优先买这种鱼的饵。满舱船长遇到“任意鱼”订单时适合开技能；要自己择时，可以先关闭自动 Q。'),
 ('每竿 · 看鱼和圈','轻点左键抛竿。角色头上亮出感叹号时再点一下。进入横条后，白鱼在金圈右边就按住左键，在左边就松开。鱼突然掉头时立即换向，盯住鱼与圆心的距离。'),
 ('站间 · 用船资买物资','每到休息阶段先看下一站的订单，再花船资。独杆钓神可以先钓到指定鱼，再用技能延续鱼种；航海向导可以优先准备全队专注度恢复道具。船资和补给只在这次航程内有效。'),
 ('直接收鱼与鱼王','搏鱼灰条消失后，助手连续点左键抛下一竿。低级鱼直接入篓时，从金色鱼获图标出现开始连点。一个、两个或三个感叹号出现时，助手结束连点，单点一次提竿。鱼王出场时会点击右上角“跳过动画”。按钮消失且点击已满 3 秒后恢复连点。'),
 ('后几站 · 分工追单','一个人追限时鱼种，队友继续推普通订单。后段鱼移动快，先保证圈能跟上。选完技能和物资回到钓位，按空格开始下一站。')]

class App:
    def __init__(self,root):
        self.root=root
        self.engine=Engine()
        self.engine.options.skill_threshold=load_skill_threshold()
        self.threshold=tk.IntVar(root,value=self.engine.options.skill_threshold)
        root.title('赏金远航 · 垂钓助手')
        root.configure(bg=BG)
        root.geometry('700x480')
        root.minsize(620,420)
        top=tk.Frame(root,bg=BG)
        top.pack(fill='x',padx=12,pady=(7,6))
        icon=tk.Canvas(top,width=37,height=37,bg=BG,highlightthickness=0)
        icon.pack(side='left',padx=(0,10))
        icon.create_oval(1,1,36,36,fill='#204a4c',outline='')
        icon.create_polygon(9,25,28,25,24,30,14,30,fill=SEA)
        icon.create_polygon(17,8,17,23,7,23,fill=INK)
        icon.create_polygon(20,11,28,23,20,23,fill=GOLD)
        label(top,'赏金远航',17,bold=True).pack(side='left')
        self.tabs=[]
        for i,title in [(1,'新手攻略'),(0,'垂钓控制台')]:
            b=button(top,title,lambda i=i:self.show(i))
            b.pack(side='right',padx=(5,0))
            self.tabs.insert(0,b)
        self.overlay=None
        self.mode=tk.StringVar(root,value=load_mode())
        self.display_button=tk.Menubutton(top,bg=CARD,fg=INK,activebackground='#385164',
                                          activeforeground=INK,font=(FONT,10,'bold'),relief='flat',
                                          padx=10,pady=8,cursor='hand2')
        self.display_button.pack(side='right',padx=(5,0))
        menu=tk.Menu(self.display_button,tearoff=False)
        self.display_button.configure(menu=menu)
        for mode,title in MODES.items():
            menu.add_radiobutton(label=title,value=mode,variable=self.mode,command=self.change_mode)
        self.change_mode(remember=False)
        tk.Frame(root,bg='#30414e',height=1).pack(fill='x')
        self.main=tk.Frame(root,bg=BG)
        self.book=tk.Frame(root,bg=BG)
        side=tk.Frame(self.main,bg=PANEL,width=165,padx=8,pady=7)
        side.pack(side='left',fill='y',padx=(0,8))
        side.pack_propagate(False)
        label(side,'钓竿控制',14,bold=True).pack(anchor='w')
        for attr,name,hint in [('cast','自动抛竿','收竿后开始下一竿'),('hook','自动提竿','感叹号出现时轻点左键'),('skill','自动释放 Q',None)]:
            var=tk.BooleanVar(value=True)
            def change(a=attr,v=var):
                setattr(self.engine.options,a,v.get())
            cb=tk.Checkbutton(side,text=name,variable=var,command=change,bg=PANEL,fg=INK,selectcolor='#294350',
                              activebackground=PANEL,activeforeground=SEA,font=(FONT,11,'bold'),anchor='w',bd=0)
            cb.pack(fill='x',pady=(5,0))
            if hint:
                label(side,hint,9,DIM).pack(anchor='w',padx=22)
        threshold_row=tk.Frame(side,bg=PANEL)
        threshold_row.pack(anchor='w',padx=3)
        label(threshold_row,'满',9,DIM).pack(side='left')
        for number in (3,4):
            tk.Radiobutton(threshold_row,text=f'{number} 格',value=number,variable=self.threshold,
                           command=self.change_threshold,font=(FONT,9),fg=INK,bg=PANEL,
                           activebackground=PANEL,activeforeground=SEA,selectcolor='#294350',
                           padx=1,pady=0,bd=0).pack(side='left')
        self.assist=tk.BooleanVar(root,value=False)
        tk.Checkbutton(side,text='遮挡辅助（试验）',variable=self.assist,
                       command=lambda:setattr(self.engine.options,'occlusion_assist',self.assist.get()),
                       bg=PANEL,fg=INK,selectcolor='#294350',activebackground=PANEL,
                       activeforeground=SEA,font=(FONT,10),anchor='w',bd=0).pack(fill='x',pady=(5,0))
        tk.Frame(side,bg='#344550',height=1).pack(fill='x',pady=7)
        label(side,'站间休息',10,GOLD,bold=True).pack(anchor='w')
        label(side,'空格启停。本站结束后，选好物资再按空格。',9,DIM,wraplength=145,justify='left').pack(anchor='w',pady=(3,0))
        self.toggle_button=button(side,'开始垂钓     空格',self.engine.toggle,SEA,BG)
        self.toggle_button.pack(side='bottom',fill='x',pady=(7,0))
        right=tk.Frame(self.main,bg=BG)
        right.pack(side='left',fill='both',expand=True)
        head=tk.Frame(right,bg=BG)
        head.pack(fill='x')
        label(head,'本次航程',16,bold=True).pack(side='left')
        self.status=label(head,'已暂停',10,SEA,bold=True)
        self.status.pack(side='right')
        row=tk.Frame(right,bg=BG)
        row.pack(fill='x',pady=5)
        self.values=[]
        for i,name in enumerate(('当前专注度','已抛竿','已提竿','已按 Q')):
            box=tk.Frame(row,bg=CARD,padx=5,pady=3)
            box.grid(row=0,column=i,sticky='ew',padx=(0,6 if i<3 else 0))
            row.columnconfigure(i,weight=1,uniform='stat')
            label(box,name,9,DIM).pack(anchor='w')
            val=label(box,'—' if i==0 else '0',18,GOLD if i==0 else INK,bold=True)
            val.pack(anchor='w')
            self.values.append(val)
        rail=tk.Frame(right,bg=PANEL,padx=8,pady=4)
        rail.pack(fill='x')
        label(rail,'搏鱼位置',11,bold=True).pack(anchor='w')
        self.canvas=tk.Canvas(rail,height=62,bg=PANEL,highlightthickness=0)
        self.canvas.pack(fill='x')
        self.hint=label(rail,'金圈为控制位置，白鱼为目标位置',9,DIM)
        self.hint.pack(anchor='w')
        logs=tk.Frame(right,bg=PANEL,padx=8,pady=5)
        logs.pack(fill='both',expand=True,pady=(6,0))
        label(logs,'操作记录',11,bold=True).pack(anchor='w')
        self.logbox=tk.Text(logs,bg=PANEL,fg=DIM,font=(FONT,10),bd=0,highlightthickness=0,height=4,state='disabled',wrap='word')
        self.logbox.pack(fill='both',expand=True,pady=(8,0))
        self.build_book()
        self.show(0)
        self.log('到钓位后按空格开始，再按空格停止。')
        root.update_idletasks()
        self.engine.panel=U.GetAncestor(root.winfo_id(),2)
        self.keys=Thread(target=self.engine.hotkeys,daemon=True)
        if '--self-test' not in sys.argv:
            self.keys.start()
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.refresh()

    def build_book(self):
        head=tk.Frame(self.book,bg=BG)
        head.pack(fill='x',pady=(0,10))
        label(head,'新手航海手册',16,bold=True).pack(side='left')
        button(head,'查看专长攻略图',lambda:os.startfile(Path(__file__).with_name('guide.png'))).pack(side='right')
        area=tk.Frame(self.book,bg=PANEL,padx=16,pady=12)
        area.pack(fill='both',expand=True)
        body=tk.Text(area,bg=PANEL,fg=INK,relief='flat',bd=0,padx=6,wrap='word',
                     font=(FONT,11),highlightthickness=0,cursor='arrow')
        bar=tk.Scrollbar(area,command=body.yview)
        bar.pack(side='right',fill='y')
        body.configure(yscrollcommand=bar.set)
        body.pack(fill='both',expand=True)
        body.tag_config('h',foreground=SEA,font=(FONT,12,'bold'),spacing1=6,spacing3=5)
        body.tag_config('p',spacing3=13,lmargin2=1)
        for title,content in GUIDE:
            body.insert('end',title+'\n','h')
            body.insert('end',content+'\n','p')
        body.configure(state='disabled')
        links=tk.Frame(self.book,bg=BG)
        links.pack(fill='x',pady=(10,0))
        for title,url in [('活动说明','https://www.gaoshouyou.com/zhuanqu/1004194.html'),('订单与船资','https://wap.pp.cn/news/1605257.html'),('抖音 · 四专长攻略','https://www.douyin.com/video/7715459470268042547'),('玩家分享视频','https://v.douyin.com/qXtWvLzDyHQ/')]:
            button(links,title,lambda url=url:webbrowser.open(url)).pack(side='left',padx=(0,6))

    def show(self,i):
        self.main.pack_forget()
        self.book.pack_forget()
        (self.main,self.book)[i].pack(fill='both',expand=True,padx=10,pady=7)
        for n,b in enumerate(self.tabs):
            b.configure(fg=SEA if n==i else DIM,bg=CARD if n==i else BG)

    def log(self,text):
        b=self.logbox
        b.configure(state='normal')
        b.insert('end',strftime('%H:%M:%S')+'    '+text+'\n')
        if int(b.index('end-1c').split('.')[0])>160:
            b.delete('1.0','25.0')
        b.see('end')
        b.configure(state='disabled')

    def change_threshold(self):
        value=self.threshold.get()
        self.engine.options.skill_threshold=value
        try:
            save_skill_threshold(value)
        except OSError:
            self.log('专注度设置已生效，本次选择未能保存。')

    def change_mode(self,remember=True):
        mode=self.mode.get()
        if self.overlay is not None:
            self.overlay.restore_panel()
            self.overlay.hide()
        self.root.attributes('-topmost',mode=='main')
        self.display_button.configure(text=MODES[mode]+'  ▾')
        if remember:
            try:
                save_mode(mode)
            except OSError:
                self.log('窗口显示方式已切换，本次选择未能保存。')

    def refresh(self):
        eng=self.engine
        while not eng.events.empty():
            self.log(eng.events.get())
        data=eng.latest
        active=not eng.stop.is_set()
        self.toggle_button.configure(text='停止垂钓     空格' if active else '开始垂钓     空格')
        status=(data[1] if data else '接管游戏中') if active else '已暂停'
        self.status.configure(text=status)
        r=data[0] if data else None
        stats=tuple(eng.stats.values())
        vals=[str(r.focus)+' / 10' if r and r.focus is not None else '—',*stats]
        mode=self.mode.get()
        if mode!='off' and '--self-test' not in sys.argv:
            try:
                if self.overlay is None:
                    self.overlay=GameOverlay(self.root)
                self.overlay.refresh(status,r,bool(data and data[2]),active,stats,
                                     panel=eng.panel if mode=='main' else None)
            except (OSError,tk.TclError) as exc:
                self.mode.set('off')
                self.change_mode(remember=False)
                self.log(f'观察窗暂时无法显示，可在顶部菜单重新开启。{exc}')
        for lbl,value in zip(self.values,vals):
            lbl.configure(text=value)
        c=self.canvas
        c.delete('all')
        width=c.winfo_width()
        c.create_line(14,40,width-14,40,fill='#384952',width=5)
        if r and r.bar:
            def coord(v):
                return 16+(width-32)*max(0,min(1,(v-300)/360))
            x=coord(r.circle)
            radius=max(10,(width-32)*32/360)
            c.create_oval(x-radius,20,x+radius,60,outline=GOLD,width=2)
            if r.fish is not None:
                x=coord(r.fish)
                c.create_oval(x-9,35,x+8,45,fill=INK,outline='')
                c.create_polygon(x+6,40,x+15,33,x+15,47,fill=INK)
            self.hint.configure(text=f'{"按住左键 · 向右" if data[2] else "松开左键 · 向左"}     处理耗时 {data[3]:.0f} ms')
        else:
            c.create_text(width/2,24,text='等待搏鱼条',fill=DIM,font=(FONT,10))
            self.hint.configure(text='金圈为控制位置，白鱼为目标位置')
        self.root.after(100,self.refresh)

    def close(self):
        self.engine.quit.set()
        self.engine.pause()
        self.root.destroy()

if __name__=='__main__':
    try:
        U.SetProcessDpiAwarenessContext(-4)
    except AttributeError:
        U.SetProcessDPIAware()
    window=tk.Tk()
    window.withdraw()
    if '--self-test' not in sys.argv:
        StartupNotice(window,'赏金远航 · 启动公告')
        window.deiconify()
    app=App(window)
    if '--self-test' in sys.argv:
        # Initialize both views and assets without capturing a window or sending input.
        from vision import Vision
        import numpy as np
        detector=Vision().occluded_fight
        empty=np.zeros((535,960,3),np.uint8)
        assert detector.locate(empty,empty[:,:,0]) is None and not detector.unavailable
        assert Path(__file__).with_name('guide.png').is_file()
        app.show(1)
        window.update_idletasks()
        app.show(0)
        app.close()
    else:
        window.mainloop()
