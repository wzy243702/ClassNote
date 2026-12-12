"""Tk/ttk front end. All transcription and archive rules remain in transcribe.py."""
import calendar
from collections import Counter
import ctypes
import json
import logging
import os
from pathlib import Path
import queue
import sys
import threading
import time
import traceback
from datetime import date, datetime
import classnote_runtime as product

try:ERROR_DIR=product.data_paths(product.load_settings())['LOG']
except Exception:ERROR_DIR=product.WORK/'启动日志'

def error_log(details):
    filename='GUI_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.log'
    try:
        ERROR_DIR.mkdir(parents=True,exist_ok=True)
        path=ERROR_DIR/filename;path.write_text(details,encoding='utf-8')
    except OSError:
        fallback=product.WORK/'启动日志';fallback.mkdir(parents=True,exist_ok=True)
        path=fallback/filename;path.write_text(details,encoding='utf-8')
    return path

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import transcribe as backend
    from windows_drop import NativeFileDrop, import_items
except Exception:
    path=error_log(traceback.format_exc())
    ctypes.windll.user32.MessageBoxW(None,'无法启动课记 ClassNote。\n错误日志：'+str(path),'启动错误',0x10)
    raise SystemExit(1)

def center_dialog(dialog,parent,min_width=0):
    dialog.update_idletasks()
    width=max(min_width,dialog.winfo_reqwidth());height=dialog.winfo_reqheight()
    x=max(12,min(parent.winfo_rootx()+(parent.winfo_width()-width)//2,dialog.winfo_screenwidth()-width-20))
    y=max(12,min(parent.winfo_rooty()+(parent.winfo_height()-height)//2,dialog.winfo_screenheight()-height-80))
    dialog.geometry(f'{width}x{height}+{x}+{y}');dialog.deiconify()

class TextInputDialog(tk.Toplevel):
    def __init__(self,parent,title,prompt,initial='',confirm='确定'):
        super().__init__(parent);self.withdraw();self.title(title);self.transient(parent);self.resizable(False,False)
        self.result=None;scale=max(1,self.winfo_fpixels('1i')/96);px=lambda n:round(n*scale)
        body=ttk.Frame(self,padding=(px(24),px(20)));body.pack(fill='both',expand=True)
        ttk.Label(body,text=title,font=('Microsoft YaHei UI',14,'bold')).pack(anchor='w',pady=(0,px(16)))
        ttk.Label(body,text=prompt,style='Dialog.TLabel',wraplength=px(432)).pack(anchor='w',pady=(0,px(8)))
        self.entry=ttk.Entry(body,font=('Microsoft YaHei UI',11),style='Dialog.TEntry',width=32)
        self.entry.pack(fill='x');self.entry.insert(0,initial);self.entry.selection_range(0,'end')
        buttons=ttk.Frame(body);buttons.pack(fill='x',pady=(px(20),0))
        ttk.Button(buttons,text=confirm,style='Dialog.Primary.TButton',width=8,command=self.accept).pack(side='right')
        ttk.Button(buttons,text='取消',style='Dialog.TButton',width=8,command=self.destroy).pack(side='right',padx=(0,px(10)))
        self.bind('<Return>',lambda _:self.accept());self.bind('<Escape>',lambda _:self.destroy())
        center_dialog(self,parent,px(480));self.wait_visibility();self.grab_set();self.entry.focus_set()

    def accept(self):
        value=self.entry.get().strip()
        if not value:self.entry.focus_set();return
        self.result=value;self.destroy()

def ask_text(parent,title,prompt,initial='',confirm='确定'):
    dialog=TextInputDialog(parent,title,prompt,initial,confirm);parent.wait_window(dialog)
    return dialog.result

class DatePicker(tk.Toplevel):
    def __init__(self,parent,initial=''):
        super().__init__(parent);self.withdraw();self.title('选择上课日期');self.resizable(False,False)
        self.transient(parent);self.result=None
        try:self.current=date.fromisoformat(initial)
        except ValueError:self.current=date.today()
        self.body=ttk.Frame(self,padding=20);self.body.pack()
        self.draw();center_dialog(self,parent);self.wait_visibility();self.grab_set()
        self.bind('<Escape>',lambda _:self.destroy())

    def move(self,delta):
        month=self.current.year*12+self.current.month-1+delta
        year,month=divmod(month,12);self.current=date(year,month+1,1);self.draw()

    def draw(self):
        for child in self.body.winfo_children():child.destroy()
        ttk.Button(self.body,text='‹',width=4,command=lambda:self.move(-1)).grid(row=0,column=0)
        ttk.Label(self.body,text=f'{self.current.year}年 {self.current.month}月',anchor='center').grid(row=0,column=1,columnspan=5,sticky='ew')
        ttk.Button(self.body,text='›',width=4,command=lambda:self.move(1)).grid(row=0,column=6)
        for i,day in enumerate('一二三四五六日'):ttk.Label(self.body,text=day,anchor='center').grid(row=1,column=i,pady=8)
        for row,week in enumerate(calendar.monthcalendar(self.current.year,self.current.month),2):
            for col,day in enumerate(week):
                if day:ttk.Button(self.body,text=str(day),width=4,command=lambda d=day:self.select(d)).grid(row=row,column=col,padx=2,pady=2)

    def select(self,day):
        self.result=date(self.current.year,self.current.month,day).isoformat();self.destroy()

class QueueLog(logging.Handler):
    def __init__(self,events):super().__init__();self.events=events
    def emit(self,record):self.events.put(('log',(record.levelno,record.getMessage())))

class App:
    def __init__(self,root,paths=()):
        self.root=root;backend.setup();backend.recover_rename();self.lock=backend.acquire_session()
        self.settings=product.load_settings();self.model_checked=False;self.settings_open=False
        self.events=queue.Queue();self.worker=None;self.busy=False;self.closed=False
        self.stop=threading.Event();self.close_requested=False;self.model=None
        self.paths=[];self.info={};self.entries=[];self.active_course=None;self.manual_day=False;self.random_id='';self.skip_date=False
        self.failed_names=set();self.saved=0;self.reused=0;self.copy_failures=[]
        self.handler=QueueLog(self.events);logging.getLogger().addHandler(self.handler);logging.getLogger().setLevel(logging.INFO)
        self.root.title('课记 · ClassNote '+product.VERSION)
        icon=product.RESOURCES/'assets'/'classnote.ico'
        if icon.exists():self.root.iconbitmap(default=str(icon))
        scale=max(1,self.root.winfo_fpixels('1i')/96)
        px=lambda n:round(n*scale)
        width=min(round(1040*scale),self.root.winfo_screenwidth()-80)
        height=min(round(780*scale),self.root.winfo_screenheight()-100)
        left=max(12,(self.root.winfo_screenwidth()-width)//2)
        top=max(12,(self.root.winfo_screenheight()-height-80)//2)
        self.root.geometry(f'{width}x{height}+{left}+{top}')
        self.root.minsize(min(round(900*scale),width),min(round(690*scale),height))
        self.root.configure(background='#eef2f6')
        style=ttk.Style(root)
        style.theme_use('clam')
        style.configure('.',font=('Microsoft YaHei UI',10),background='white',foreground='#242a32')
        style.configure('TFrame',background='white')
        style.configure('TLabelframe',background='white',bordercolor='#e7ebef',relief='solid',borderwidth=1)
        style.configure('TLabelframe.Label',font=('Microsoft YaHei UI',11,'bold'),background='white')
        style.configure('TButton',background='#f0f2f5',borderwidth=0,padding=(px(12),px(7)))
        style.map('TButton',background=[('active','#e3eaf2'),('disabled','#f4f5f7')])
        style.configure('Primary.TButton',background='#2476cf',foreground='white',font=('Microsoft YaHei UI',11,'bold'),padding=11)
        style.map('Primary.TButton',background=[('active','#1a66b6'),('disabled','#a3bddb')],foreground=[('disabled','#edf3fa')])
        style.configure('Treeview',rowheight=round(26*scale),background='#f7f8fa',fieldbackground='#f7f8fa',borderwidth=0)
        style.configure('Treeview.Heading',font=('Microsoft YaHei UI',10,'bold'),background='#f2f4f7',relief='flat')
        style.configure('TEntry',padding=(px(10),px(7)),fieldbackground='white',bordercolor='#cbd5e1')
        style.configure('TCombobox',padding=(px(10),px(7)),arrowsize=px(18),fieldbackground='white',
            background='#edf3f9',bordercolor='#cbd5e1',arrowcolor='#42556b')
        style.map('TCombobox',fieldbackground=[('readonly','white'),('disabled','#f0f2f5')])
        root.option_add('*TCombobox*Listbox.font',('Microsoft YaHei UI',11))
        root.option_add('*TCombobox*Listbox.selectBorderWidth',px(4))
        root.option_add('*TCombobox*Listbox.selectBackground','#2476cf')
        root.option_add('*TCombobox*Listbox.selectForeground','white')
        style.configure('Dialog.TLabel',font=('Microsoft YaHei UI',11))
        style.configure('Dialog.TEntry',padding=(px(12),px(9)))
        style.configure('Dialog.TButton',font=('Microsoft YaHei UI',11),padding=(px(14),px(9)))
        style.configure('Dialog.Primary.TButton',font=('Microsoft YaHei UI',11),padding=(px(14),px(9)))
        style.configure('Horizontal.TProgressbar',background='#287bd1',troughcolor='#edf0f4',borderwidth=0)
        self.course_var=tk.StringVar();self.day_var=tk.StringVar();self.summary_var=tk.StringVar(value='请选择课程和录音文件')
        self.stage_var=tk.StringVar(value='就绪');self.current_var=tk.StringVar(value='尚未开始')
        self.position_var=tk.StringVar(value='位置 —  ·  分段 —  ·  已耗时 —')
        self.count_var=tk.StringVar(value='已保存分段 0  ·  失败 0  ·  跳过 0');self.percent=tk.DoubleVar(value=0)
        self.output_var=tk.StringVar();self.manage=[]
        header=tk.Frame(root,bg='#1e2b3e',padx=24,pady=18);header.pack(fill='x')
        branding=tk.Frame(header,bg='#1e2b3e');branding.pack(side='left')
        tk.Label(branding,text='▥  课记 · ClassNote',font=('Microsoft YaHei UI',17,'bold'),fg='white',bg='#1e2b3e').pack(anchor='w')
        tk.Label(branding,text='本地 AI 课堂录音转写工具',font=('Microsoft YaHei UI',10),fg='#bdcadd',bg='#1e2b3e').pack(anchor='w',padx=(31,0))
        self.settings_button=ttk.Button(header,text='模型与设置',command=self.open_settings)
        self.settings_button.pack(side='right',padx=(12,0));self.manage.append(self.settings_button)
        tk.Label(header,text='  本地运行  ',font=('Microsoft YaHei UI',10),fg='#63d39d',bg='#173f42',padx=8,pady=4).pack(side='right')
        self.config_var=tk.StringVar()
        self.config_bar=ttk.Label(root,textvariable=self.config_var,padding=(24,8),foreground='#526174')
        self.config_bar.pack(fill='x')
        self.main=ttk.Frame(root,padding=(24,15,24,18));self.main.pack(fill='both',expand=True)
        course_box=ttk.LabelFrame(self.main,text=' 01 选择课程 ',padding=12);course_box.pack(fill='x',pady=(0,12))
        self.combo=ttk.Combobox(course_box,textvariable=self.course_var,font=('Microsoft YaHei UI',11),state='readonly',width=32)
        self.combo.pack(side='left',fill='x',expand=True)
        self.combo.bind('<<ComboboxSelected>>',lambda _:self.preview())
        for text,command in [('新增',self.add_course),('修改',self.rename_course),('删除',self.delete_course)]:
            button=ttk.Button(course_box,text=text,command=command);button.pack(side='left',padx=(8,0));self.manage.append(button)
        files=ttk.LabelFrame(self.main,text=' 02 添加课堂录音 ',padding=12);files.pack(fill='both',expand=True)
        self.drop_zone=tk.Canvas(files,height=round(86*scale),background='white',highlightthickness=0,cursor='hand2')
        self.drop_zone.pack(fill='x',pady=(0,8))
        self.drop_zone.bind('<Configure>',lambda _:self.draw_drop())
        self.drop_zone.bind('<Button-1>',lambda _:self.choose_files() if not self.busy else None)
        bar=ttk.Frame(files);bar.pack(fill='x',pady=(0,8))
        for text,command in [('浏览文件…',self.choose_files),('读取原始录音目录',self.scan_raw),('移除所选',self.remove_files),('清空',self.clear_files)]:
            button=ttk.Button(bar,text=text,command=command);button.pack(side='left',padx=(0,8));self.manage.append(button)
        listing=ttk.Frame(files);listing.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(listing,columns=('order','file','day','duration','status'),show='headings',selectmode='extended',height=3)
        for key,label,column_width in [('order','顺序',48),('file','文件名',380),('day','录音日期',110),('duration','时长',90),('status','读取状态',130)]:
            self.tree.heading(key,text=label);self.tree.column(key,width=round(column_width*scale),minwidth=round(40*scale),stretch=(key=='file'))
        self.tree.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(listing,orient='vertical',command=self.tree.yview);scroll.pack(side='right',fill='y');self.tree.configure(yscrollcommand=scroll.set)
        confirm=ttk.LabelFrame(self.main,text=' 03 转写任务确认 ',padding=12);confirm.pack(fill='x',pady=12)
        facts=ttk.Frame(confirm);facts.pack(fill='x')
        ttk.Label(facts,text='上课日期（可选）').pack(side='left')
        self.day_entry=ttk.Entry(facts,textvariable=self.day_var,width=14,state='readonly');self.day_entry.pack(side='left',padx=8)
        self.date_button=ttk.Button(facts,text='选择日期…',command=self.pick_date);self.date_button.pack(side='left');self.manage.append(self.date_button)
        self.skip_date_button=ttk.Button(facts,text='跳过日期',command=self.omit_date);self.skip_date_button.pack(side='left',padx=(8,0));self.manage.append(self.skip_date_button)
        ttk.Label(facts,textvariable=self.summary_var).pack(side='right')
        self.path_label=ttk.Label(confirm,textvariable=self.output_var,foreground='#607083',wraplength=1200);self.path_label.pack(fill='x',pady=8)
        self.start_button=ttk.Button(confirm,text='▶  开始转写',style='Primary.TButton',command=self.review);self.start_button.pack(fill='x')
        run=ttk.LabelFrame(self.main,text=' 04 运行状态 ',padding=12);run.pack(fill='x')
        ttk.Label(run,textvariable=self.stage_var,font=('Microsoft YaHei UI',11,'bold')).pack(anchor='w')
        ttk.Label(run,textvariable=self.current_var).pack(anchor='w',pady=4)
        self.progress=ttk.Progressbar(run,variable=self.percent,maximum=100);self.progress.pack(fill='x',pady=5)
        ttk.Label(run,textvariable=self.position_var).pack(anchor='w')
        ttk.Label(run,textvariable=self.count_var,foreground='#526174').pack(anchor='w',pady=(4,0))
        ttk.Label(self.main,text='转写完成后自动打开课程文件夹；运行中关闭窗口会先保存分段。',foreground='#708093').pack(anchor='w',pady=(8,0))
        self.result_frame=ttk.Frame(root,padding=24)
        self.result_title=ttk.Label(self.result_frame,text='',font=('Microsoft YaHei UI',18,'bold'));self.result_title.pack(anchor='w')
        self.result_text=tk.Text(self.result_frame,wrap='word',height=16,font=('Microsoft YaHei UI',11),relief='flat',padx=14,pady=14)
        self.result_text.pack(fill='both',expand=True,pady=18)
        buttons=ttk.Frame(self.result_frame);buttons.pack(fill='x')
        for text,callback in [('打开课堂转写文件夹',self.open_output),('继续处理另一门课程',lambda:self.show_main(True)),
                              ('返回主界面',lambda:self.show_main(False)),('退出',self.on_close)]:
            ttk.Button(buttons,text=text,command=callback).pack(side='left',padx=(0,10))
        self.refresh_courses();self.root.protocol('WM_DELETE_WINDOW',self.on_close)
        self.root.report_callback_exception=self.callback_error
        self.root.update_idletasks()
        minimum_height=min(self.root.winfo_reqheight(),self.root.winfo_screenheight()-100)
        height=max(height,minimum_height)
        top=max(12,(self.root.winfo_screenheight()-height-80)//2)
        self.root.minsize(min(round(900*scale),width),minimum_height)
        self.root.geometry(f'{width}x{height}+{left}+{top}')
        self.file_drop=NativeFileDrop([self.drop_zone,self.tree,self.root],self.events,lambda:not self.busy and not self.closed and not self.settings_open)
        self.root.after(100,self.poll)
        self.apply_product_settings()
        if not self.settings.get('setup_complete'):self.root.after(250,lambda:self.open_settings(True))
        if paths:self.root.after(150,lambda:self.load_files(paths))

    def apply_product_settings(self):
        self.model=None;self.model_checked=False
        backend.CONFIG=product.runtime_config(self.settings)
        cfg=backend.CONFIG
        device='NVIDIA GPU' if cfg['device']=='cuda' else 'CPU'
        self.config_var.set(f"当前模型：{cfg['model_name'] or '尚未导入'}  ·  {self.settings.get('preset','平衡模式')}  ·  {device}  ·  资料：{backend.DATA.parent}")

    def open_settings(self,wizard=False):
        if self.busy or self.settings_open:return
        from classnote_settings import SettingsDialog
        self.settings_open=True
        try:
            dialog=SettingsDialog(self,wizard)
            self.root.wait_window(dialog)
        finally:self.settings_open=False

    def draw_drop(self):
        canvas=self.drop_zone;width=canvas.winfo_width();height=canvas.winfo_height();canvas.delete('all')
        canvas.create_rectangle(2,2,width-3,height-3,outline='#4d9bec',dash=(4,3),width=1)
        canvas.create_text(width/2,height*.23,text='⇧',fill='#3385d8',font=('Segoe UI Symbol',24))
        canvas.create_text(width/2,height*.50,text='拖拽录音或 MP4 视频到这里',fill='#202b38',font=('Microsoft YaHei UI',11,'bold'))
        canvas.create_text(width/2,height*.72,text='支持 AAC、M4A、MP3、WAV、FLAC、MP4',fill='#758090',font=('Microsoft YaHei UI',9))
        canvas.create_text(width/2,height*.91,text='手机 USB 录音先复制到资料目录，手机原文件保留',fill='#607b99',font=('Microsoft YaHei UI',9))

    def selected_course(self):
        return next((c for c in self.courses if c['name']==self.course_var.get()),None)

    def refresh_courses(self,selected=None):
        self.courses=json.loads(backend.COURSES.read_text(encoding='utf-8-sig'))
        self.combo['values']=[c['name'] for c in self.courses]
        if selected:self.course_var.set(selected['name'])
        elif not self.selected_course():self.course_var.set(self.courses[0]['name'] if self.courses else '')
        self.preview()

    def add_course(self):
        name=ask_text(self.root,'新增课程','课程名称',confirm='新增')
        if name:
            try:self.refresh_courses(backend.add_course(name))
            except Exception as exc:messagebox.showerror('新增失败',str(exc),parent=self.root)

    def rename_course(self):
        course=self.selected_course()
        if not course:return
        name=ask_text(self.root,'修改课程名称','新的课程名称',initial=course['name'],confirm='保存')
        if name:
            try:self.refresh_courses(backend.rename_course(course,name))
            except Exception as exc:messagebox.showerror('改名失败',str(exc),parent=self.root)

    def delete_course(self):
        course=self.selected_course()
        if course and messagebox.askyesno('从列表删除',f"从列表删除“{course['name']}”？\n硬盘文件夹和其中资料全部保留。",parent=self.root):
            backend.delete_course(course);self.refresh_courses()

    def pick_date(self,initial=None):
        dialog=DatePicker(self.root,self.day_var.get() if initial is None else initial)
        self.root.wait_window(dialog)
        if dialog.result:self.day_var.set(dialog.result);self.manual_day=True;self.skip_date=False;self.random_id='';self.preview()
        return dialog.result

    def omit_date(self):
        self.skip_date=True;self.manual_day=False;self.day_var.set('');self.random_id='';self.preview()
        self.stage_var.set('已跳过手填日期：已识别日期仍保留，其余录音使用随机编号')

    def choose_files(self):
        paths=filedialog.askopenfilenames(parent=self.root,title='选择一个或多个课堂录音或 MP4 视频',initialdir=str(backend.RAW),
            filetypes=[('音频和 MP4 视频','*.aac *.m4a *.mp3 *.wav *.flac *.mp4'),('所有文件','*.*')])
        if paths:self.load_files(paths)

    def scan_raw(self):self.load_files(sorted(p for p in backend.RAW.iterdir() if p.is_file() and p.suffix.lower() in backend.FORMATS))

    def load_files(self,paths):
        if self.busy:return
        self.random_id=''
        for item in paths:
            path=Path(item).resolve()
            if path not in self.paths:self.paths.append(path)
        self.render_files()
        captured=list(self.paths)
        def inspect():
            data={};started=time.perf_counter()
            for index,path in enumerate(captured,1):
                if self.stop.is_set():raise backend.JobCancelled()
                self.events.put(('backend',{'type':'read_progress','stage':'读取音轨信息','file':path.name,
                    'index':index,'count':len(captured),'fraction':0,'elapsed':time.perf_counter()-started}))
                try:
                    if path.suffix.lower() not in backend.FORMATS:raise ValueError('格式不支持')
                    info=backend.probe(path);day=backend.recording_date(path,info['metadata'])[0]
                    data[str(path)]={'date':day,'duration':info['container_duration_seconds'],'status':'可读取'}
                except Exception as exc:data[str(path)]={'date':None,'duration':None,'status':'不可读取','error':str(exc)}
                self.events.put(('backend',{'type':'read_progress','stage':'文件信息读取完成','file':path.name,
                    'index':index,'count':len(captured),'fraction':1,'elapsed':time.perf_counter()-started}))
            return data
        self.spawn('inspect',inspect)

    def remove_files(self):
        selected={int(iid) for iid in self.tree.selection()}
        self.paths=[p for i,p in enumerate(self.paths) if i not in selected];self.random_id=''
        self.update_date();self.render_files();self.preview()

    def clear_files(self):
        self.paths=[];self.info={};self.manual_day=False;self.random_id='';self.skip_date=False;self.day_var.set('');self.render_files();self.preview()

    def update_date(self):
        if self.skip_date:self.day_var.set('');return
        if self.manual_day:return
        dates={self.info.get(str(p),{}).get('date') for p in self.paths}-{None,''}
        self.day_var.set(next(iter(dates)) if len(dates)==1 else '')

    def render_files(self):
        self.tree.delete(*self.tree.get_children())
        for i,path in enumerate(self.paths):
            data=self.info.get(str(path),{})
            self.tree.insert('', 'end',iid=str(i),values=(i+1,path.name,data.get('date') or '未识别',
                ('约 '+backend.stamp(data['duration'])) if data.get('duration') else '—',data.get('status','检查中')))

    def preview(self):
        course=self.selected_course() if hasattr(self,'courses') else None
        duration=sum((self.info.get(str(p),{}).get('duration') or 0) for p in self.paths)
        self.summary_var.set(f'{len(self.paths)} 个文件  ·  约 {backend.stamp(duration)}')
        label=self.day_var.get() or self.random_id or '日期或随机编号'
        if course and len(self.paths)>1:
            self.output_var.set(str(backend.course_folder(course)/'课堂转写')+'（按日期分组；未填写日期的使用随机编号）')
        else:self.output_var.set(str(backend.course_folder(course)/'课堂转写'/f"{course['name']}_{label}.md") if course else '请选择课程；课程资料保存在所选资料位置的课程文件夹。')

    def set_busy(self,value):
        self.busy=value
        self.combo.configure(state='disabled' if value else 'readonly')
        for button in [*self.manage,self.start_button]:button.configure(state='disabled' if value else 'normal')

    def spawn(self,mode,action):
        if self.busy:return
        self.stop.clear();self.set_busy(True)
        self.percent.set(0);self.progress.configure(mode='indeterminate');self.progress.start(35)
        self.current_var.set('正在准备，请稍候…');self.position_var.set('已耗时 00:00:00')
        self.stage_var.set({'inspect':'检查文件可读取性','prepare':'核对复制、日期、时长和顺序','run':'准备本地转写','import':'从手机复制录音'}[mode])
        def work():
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            try:payload=('done',{'mode':mode,'result':action()})
            except (backend.JobCancelled,KeyboardInterrupt):payload=('stopped',{'mode':mode})
            except Exception as exc:payload=('error',{'mode':mode,'exception':exc,'traceback':traceback.format_exc()})
            finally:ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            self.events.put(payload)
        self.worker=threading.Thread(target=work,name='classroom-worker',daemon=False);self.worker.start()

    def ask_worker(self,prompt,date_hint='',skip_date=False):
        if '上课日期' in prompt and skip_date:return ''
        if '上课日期' in prompt and date_hint:return date_hint
        request={'prompt':prompt,'answer':None,'ready':threading.Event()}
        self.events.put(('question',request))
        while not request['ready'].wait(.1):
            if self.stop.is_set():raise backend.JobCancelled()
        if request['answer'] is None:raise backend.JobCancelled()
        return request['answer']

    def review(self):
        if not backend.CONFIG.get('model_path'):
            messagebox.showinfo('导入本地模型','请先在“模型与设置”中导入并选择一个本地模型。',parent=self.root);self.open_settings();return
        course=self.selected_course()
        if not course:messagebox.showinfo('选择课程','请先选择或新增一门课程。',parent=self.root);return
        if not self.paths:messagebox.showinfo('添加录音','请添加一个或多个课堂录音。',parent=self.root);return
        captured=list(self.paths);date_hint=self.day_var.get() if self.manual_day else '';skip_date=self.skip_date;self.active_course=course
        def prepare():
            jobs=backend.prepare_batch(captured,ask=lambda prompt:self.ask_worker(prompt,date_hint,skip_date),course=course,
                notify=lambda payload:self.events.put(('backend',payload)),stop_event=self.stop)
            if self.stop.is_set():raise backend.JobCancelled()
            return jobs
        self.spawn('prepare',prepare)

    def confirm(self,entries,day):
        self.confirm_batch([{'entries':entries,'day':day}])

    def confirm_batch(self,jobs):
        entries=[entry for job in jobs for entry in job['entries']]
        day=jobs[0]['day'] if len(jobs)==1 else ''
        missing=Counter(p.name for p in self.paths)-Counter(e['original_name'] for e in entries)
        self.copy_failures=list(missing.elements())
        if self.copy_failures:
            messagebox.showwarning('部分文件未进入任务','以下文件复制失败，未启动它们的转写：\n'+'\n'.join(self.copy_failures),parent=self.root)
        self.entries=entries;self.random_id=day if day.isdecimal() else ''
        self.day_var.set('' if self.random_id else day)
        self.summary_var.set(f"{len(entries)} 个文件  ·  {len(jobs)} 份转写  ·  总长 {backend.stamp(sum(e['duration'] for e in entries))}")
        self.tree.delete(*self.tree.get_children())
        for i,entry in enumerate(entries):
            self.tree.insert('','end',iid=str(i),values=(i+1,entry['original_name'],entry.get('date') or '未填写',backend.stamp(entry['duration']),
                '将标注缺失' if entry.get('decode_error') else '校验完成'))
        folder=backend.course_folder(self.active_course)/'课堂转写'
        target=folder/f"{self.active_course['name']}_{day}.md" if len(jobs)==1 else folder
        self.output_var.set(str(target));self.stage_var.set('等待转写前确认')
        listing='\n'.join(f"{i}. {entry['original_name']}  [{backend.stamp(entry['duration'])}]" for i,entry in enumerate(entries,1))
        date_text=(f'未填写\n随机编号：{day}' if self.random_id else day) if len(jobs)==1 else '按文件已识别日期分组；未填写的使用随机编号'
        question=f"课程：{self.active_course['name']}\n上课日期：{date_text}\n录音数量：{len(entries)}\n转写份数：{len(jobs)}\n总时长：{backend.stamp(sum(e['duration'] for e in entries))}\n\n处理顺序：\n{listing}\n\n输出位置：\n{target}\n\n整批结束后统一打开文件夹。确认开始本地转写？"
        if messagebox.askyesno('转写前确认',question,parent=self.root):
            if len(jobs)==1:self.start_job(entries,day)
            else:self.start_jobs(jobs)
        else:self.render_files();self.stage_var.set('已返回，可调整所选文件')

    def get_model(self):
        if self.model is None:
            self.events.put(('backend',{'type':'phase','stage':'离线加载 '+backend.CONFIG['model_name']+' 模型'}))
            cfg=backend.CONFIG
            if not self.model_checked:product.inspect_model(cfg['model_path']);self.model_checked=True
            try:
                self.model=backend.WhisperModel(cfg['model_path'],device=cfg['device'],compute_type=cfg['compute_type'],
                    cpu_threads=cfg['cpu_threads'],num_workers=1,local_files_only=True)
            except Exception:
                if cfg['device']!='cuda':raise
                # CUDA is preloaded before run_job fixes the config hash and opens checkpoints.
                self.events.put(('backend',{'type':'phase','stage':'GPU 初始化失败，使用 CPU INT8 执行本次任务'}))
                self.model=backend.WhisperModel(cfg['model_path'],device='cpu',compute_type='int8',
                    cpu_threads=cfg['cpu_threads'],num_workers=1,local_files_only=True)
                cfg.update(device='cpu',compute_type='int8')
                self.events.put(('cpu_fallback',None))
        return self.model

    def start_job(self,entries,day):
        course=self.active_course;self.entries=entries;self.failed_names=set();self.saved=0;self.reused=0
        self.percent.set(0);self.update_counts()
        def execute():
            if backend.CONFIG['device']=='cuda':self.get_model()
            return backend.run_job(course,day,entries,self.get_model,
                notify=lambda payload:self.events.put(('backend',payload)),stop_event=self.stop)
        self.spawn('run',execute)

    def start_jobs(self,jobs):
        course=self.active_course;self.entries=[e for job in jobs for e in job['entries']]
        self.failed_names=set();self.saved=0;self.reused=0;self.percent.set(0);self.update_counts()
        def execute():
            if backend.CONFIG['device']=='cuda':self.get_model()
            return backend.run_batch(course,jobs,self.get_model,
                notify=lambda payload:self.events.put(('backend',payload)),stop_event=self.stop)
        self.spawn('run',execute)

    def update_counts(self):
        self.count_var.set(f'已保存分段 {self.saved}  ·  失败录音 {len(self.failed_names)}  ·  复用检查点 {self.reused}')

    def backend_event(self,event):
        kind=event['type']
        if kind=='read_progress':
            fraction=event.get('fraction')
            if fraction is None:
                if str(self.progress.cget('mode'))!='indeterminate':
                    self.progress.configure(mode='indeterminate');self.progress.start(35)
                percent='时长未知，正在读取'
            else:
                self.progress.stop();self.progress.configure(mode='determinate')
                value=100*(event['index']-1+max(0,min(1,fraction)))/event['count']
                self.percent.set(value);percent=f'读取检查 {value:.1f}%'
            self.current_var.set(f"{event['index']}/{event['count']}  {event['file']}")
            position=event.get('position');total=event.get('total')
            detail=f"  ·  音轨 {backend.stamp(position)} / {backend.stamp(total) if total else '未知'}" if position is not None else ''
            self.position_var.set(f"{percent}{detail}  ·  已耗时 {backend.stamp(event.get('elapsed',0))}")
            if not self.close_requested:self.stage_var.set(event['stage'])
        elif kind=='progress':
            self.progress.stop();self.progress.configure(mode='determinate')
            index=event['index'];position=event['position']
            total=sum(e['duration'] for e in self.entries)
            before=sum(e['duration'] for e in self.entries[:index-1])
            value=min(100,100*(before+position)/total) if total else 0
            self.percent.set(value);self.current_var.set(f"{index}/{event['count']}  {event['file']}")
            remain=backend.stamp(event['remaining']) if event['remaining'] is not None else '估算中'
            self.position_var.set(f"位置 {backend.stamp(position)} / {backend.stamp(event['total'])}  ·  分段 {event['chunk'] or '准备中'}  ·  {value:.1f}%  ·  已耗时 {backend.stamp(event['elapsed'])}  ·  当前录音剩余 {remain}")
            if not self.close_requested:self.stage_var.set('本地转写中')
        elif kind=='phase':
            if not self.close_requested:self.stage_var.set(event['stage'])
            if event.get('file'):self.current_var.set(event['file'])
        elif kind=='checkpoint_saved':
            self.saved+=1
            if event['status']=='failed':self.failed_names.add(event['file'])
            self.update_counts()
        elif kind=='checkpoint_reused':self.reused+=1;self.update_counts()
        elif kind=='batch_job_done':
            self.percent.set(100*event['position']/event['total'] if event['total'] else 0)
            if not self.close_requested:self.stage_var.set(f"批量处理：{event['completed']}/{event['count']} 份已结束")
        elif kind in ('file_failed','chunk_failed'):self.failed_names.add(event['file']);self.update_counts()
        elif kind=='skipped':self.stage_var.set('相同录音与配置已完成，跳过重复识别')

    def poll(self):
        if self.closed:return
        for _ in range(150):
            try:kind,data=self.events.get_nowait()
            except queue.Empty:break
            if kind=='backend':self.backend_event(data)
            elif kind=='cpu_fallback':
                self.settings['runtime'].update(device='cpu',compute_type='int8')
                product.atomic_json(product.SETTINGS,self.settings)
                self.config_var.set(f"当前模型：{backend.CONFIG['model_name']}  ·  CPU INT8（GPU 初始化失败已回退）  ·  资料：{backend.DATA.parent}")
                messagebox.showwarning('已回退 CPU','GPU 初始化失败，已切换为 CPU INT8。\n本次任务和后续启动均使用 CPU，任务记录使用实际配置。\n启用 GPU 前请重新验证环境。',parent=self.root)
            elif kind=='drop_items':
                if self.busy:messagebox.showinfo('任务正在运行','当前操作完成前不能更换录音；这些文件尚未加入。',parent=self.root)
                else:
                    if self.result_frame.winfo_ismapped():self.show_main(True)
                    self.spawn('import',lambda entries=data:import_items(entries,backend,
                        lambda payload:self.events.put(('backend',payload)),self.stop))
            elif kind=='drop_hover':self.drop_zone.configure(background='#eef6ff' if data else 'white')
            elif kind=='drop_error':
                path=error_log(data);messagebox.showerror('拖入失败','请使用“浏览文件”。\n错误日志：'+str(path),parent=self.root)
            elif kind=='log':
                level,message=data
                if level>=logging.WARNING and not self.close_requested:self.stage_var.set(message[:130])
            elif kind=='question':
                if self.close_requested:data['answer']=None
                elif '上课日期' in data['prompt']:
                    manual=messagebox.askyesno('日期未识别','未能识别上课日期，是否手动填写？\n\n选择“否”将使用随机数字编号命名，继续转写。',parent=self.root)
                    data['answer']=(self.pick_date() or '') if manual else ''
                else:data['answer']=ask_text(self.root,'补充录音信息',data['prompt'])
                data['ready'].set()
            elif kind=='done':
                self.progress.stop();self.progress.configure(mode='determinate');self.percent.set(100)
                self.set_busy(False)
                if self.close_requested:self.shutdown();return
                if data['mode']=='import':
                    result=data['result']
                    if result['errors']:
                        messagebox.showwarning('录音导入提示','\n\n'.join(result['errors']),parent=self.root)
                    if result['paths']:self.load_files(result['paths'])
                    else:self.stage_var.set('未加入录音，请检查手机连接后重新拖入')
                elif data['mode']=='inspect':
                    self.info=data['result'];self.update_date()
                    self.render_files();self.preview();self.stage_var.set('文件已检查，点击“开始转写”核对并继续')
                elif data['mode']=='prepare':self.confirm_batch(data['result'])
                else:self.show_result(data['result'])
            elif kind=='stopped':
                self.progress.stop();self.progress.configure(mode='determinate')
                self.set_busy(False);self.stage_var.set('已安全停止；下次选择相同录音即可从检查点恢复')
                if self.close_requested:self.shutdown();return
            elif kind=='error':
                self.progress.stop();self.progress.configure(mode='determinate')
                self.set_busy(False);exc=data['exception']
                self.stage_var.set('任务未完成，原始录音与已有 Markdown 保留')
                if isinstance(exc,(ValueError,FileExistsError)):
                    messagebox.showwarning('请检查所选内容',str(exc),parent=self.root)
                else:
                    path=error_log(data['traceback']);messagebox.showerror('运行异常',f'{exc}\n\n错误日志：{path}',parent=self.root)
                if self.close_requested:self.shutdown();return
        if not self.closed:self.root.after(100,self.poll)

    def show_result(self,result):
        self.percent.set(100);self.main.pack_forget();self.result_frame.pack(fill='both',expand=True)
        title='已跳过重复录音' if result.get('skipped') else ('转写完成' if result['complete'] else '部分转写完成')
        self.result_title.configure(text=title)
        succeeded=result.get('successful_recordings',[])
        failed=[*result.get('failed_recordings',[]),*self.copy_failures]
        skipped=result.get('skipped_recordings',[e['original_name'] for e in self.entries] if result.get('skipped') else [])
        text=f"课程：{self.active_course['name']}\n\n成功录音（{len(succeeded)}）：\n"+'\n'.join(succeeded or ['—'])
        text+=f"\n\n失败 / 缺失录音（{len(failed)}）：\n"+'\n'.join(failed or ['—'])
        text+=f"\n\n跳过录音（{len(skipped)}）：\n"+'\n'.join(skipped or ['—'])
        text+='\n\n最终 Markdown：\n'+'\n'.join(result.get('outputs') or [result['output']])
        if result.get('errors'):text+='\n\n未完成原因：\n'+'\n'.join(result['errors'])
        text+='\n\n'+('临时检查点与任务日志已清理。' if result['complete'] else '缺失位置已在 Markdown 中标记；失败记录与检查点保留，重新处理可恢复。')
        self.result_text.configure(state='normal');self.result_text.delete('1.0','end');self.result_text.insert('1.0',text);self.result_text.configure(state='disabled')
        self.open_output()

    def open_output(self):
        if self.active_course:
            try:os.startfile(str(backend.course_folder(self.active_course)/'课堂转写'))
            except OSError as exc:messagebox.showwarning('打开文件夹失败',str(exc),parent=self.root)

    def show_main(self,clear):
        self.result_frame.pack_forget();self.main.pack(fill='both',expand=True);self.refresh_courses()
        if clear or any(not p.exists() for p in self.paths):self.clear_files()
        else:self.render_files();self.preview()
        self.percent.set(0);self.stage_var.set('就绪')

    def on_close(self):
        if self.settings_open:return
        if self.busy:
            if self.close_requested:return
            if not messagebox.askyesno('安全停止并退出','当前任务正在运行。\n\n是否等待当前操作 / 分段完成并保存检查点后退出？\n这可能需要几分钟；不会强制终止模型。',parent=self.root):return
            if not self.busy:self.shutdown();return
            self.close_requested=True;self.stop.set();self.stage_var.set('正在安全停止，请等待当前操作 / 分段保存后自动退出…')
        else:self.shutdown()

    def shutdown(self):
        if self.closed:return
        if self.worker and self.worker.is_alive():self.root.after(100,self.shutdown);return
        self.closed=True;logging.getLogger().removeHandler(self.handler);self.handler.close()
        self.file_drop.close()
        backend.release_session(self.lock)
        for child in self.root.winfo_children():
            if isinstance(child,tk.Toplevel):child.destroy()
        for pending in self.root.tk.call('after','info'):
            try:self.root.after_cancel(pending)
            except tk.TclError:pass
        self.root.destroy()

    def callback_error(self,kind,value,tb):
        path=error_log(''.join(traceback.format_exception(kind,value,tb)))
        messagebox.showerror('界面异常',f'{value}\n\n错误日志：{path}',parent=self.root)

def main():
    root=None
    try:
        try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:pass
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ClassNote.Desktop.1')
        root=tk.Tk();App(root,sys.argv[1:]);root.mainloop()
    except BlockingIOError as exc:
        if root:root.withdraw()
        messagebox.showinfo('已有运行窗口',str(exc),parent=root)
        if root:root.destroy()
    except Exception:
        path=error_log(traceback.format_exc())
        ctypes.windll.user32.MessageBoxW(None,'课记 ClassNote 启动失败。\n错误日志：'+str(path),'启动错误',0x10)
        if root:
            try:root.destroy()
            except tk.TclError:pass

if __name__=='__main__':main()
