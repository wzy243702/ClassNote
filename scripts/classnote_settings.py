"""Small Tkinter settings/model wizard, sharing the existing transcription GUI."""
from copy import deepcopy
import gc
import os
from pathlib import Path
import queue
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import webbrowser

import classnote_runtime as product

HELP = '''只需三步，开始本地课堂转写

1. 选择课堂资料位置
默认建议 Windows 文档目录中的 ClassNoteData。CourseAudio 与各课程文件夹同级。修改位置后重启生效，软件不会移动、合并或删除旧资料。当前电脑会继续使用已有资料位置。

2. 自行下载并导入模型
点击下方的官方来源，在浏览器中自行下载完整 Faster-Whisper / CTranslate2 模型目录，再点击“导入本地目录”。软件不会下载模型。不要下载 PyTorch 的 .pt / .safetensors 权重。

目录至少包含：model.bin、config.json、tokenizer.json、preprocessor_config.json、vocabulary.json。不要只下载网页或 Git LFS 指针。

large-v3-turbo：开发电脑已完成本地推理验证，安装包不附带模型。
medium / small：支持导入相同的 CTranslate2 格式；本机没有这两个模型，尚未验证，导入后请运行性能测试。英语专用 .en 模型不支持。

3. 检测硬件并测试
普通模式默认 CPU INT8 和平衡模式。选择清晰的中文短音频，测试最多前 30 秒。测试会加载模型并实际推理，显示用时、实时率与内存峰值；语音和识别文本不写入测试报告。确认保存后配置才会生效。

NVIDIA 加速是可选项。本机版本只检查现有驱动和运行库；GPU 必须先通过性能测试。当前没有可靠的 GPU 自动安装流程，因此此按钮不会下载或安装组件。CPU 基础运行环境保持独立。

隐私：录音、转写和课程资料都在本机处理，无账号、遥测和云端语音识别。只有主动打开模型官方页面等操作会访问网络。

ClassNote 处理已有录音文件；1.0 不含麦克风录制功能。
'''


class SettingsDialog(tk.Toplevel):
    def __init__(self, app, wizard=False):
        super().__init__(app.root)
        self.withdraw()
        self.app = app
        self.data = deepcopy(app.settings)
        self.wizard = wizard
        self.busy = False
        self.machine = None
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.timer = None
        self.title('首次设置 · 课记 ClassNote' if wizard else '模型与设置 · 课记 ClassNote')
        self.transient(app.root)
        self.protocol('WM_DELETE_WINDOW', self.close)
        scale = max(1, self.winfo_fpixels('1i') / 96)
        width = min(round(920*scale), self.winfo_screenwidth()-120)
        height = min(round(650*scale), self.winfo_screenheight()-160)
        self.geometry(f'{width}x{height}')
        self.minsize(min(round(820*scale), width), min(round(540*scale), height))
        container = ttk.Frame(self, padding=20)
        container.pack(fill='both', expand=True)
        ttk.Label(container, text='开始使用课记' if wizard else '模型与设置',
                  font=('Microsoft YaHei UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(container, text='本地模型 · 本地资料 · 无需账号', foreground='#64748b').pack(anchor='w', pady=(4, 14))
        self.tabs = ttk.Notebook(container)
        self.tabs.pack(fill='both', expand=True)
        self.guide_tab = ttk.Frame(self.tabs, padding=16)
        self.model_tab = ttk.Frame(self.tabs, padding=16)
        self.hardware_tab = ttk.Frame(self.tabs, padding=16)
        self.storage_tab = ttk.Frame(self.tabs, padding=16)
        for tab, title in [(self.guide_tab, '使用引导'), (self.model_tab, '本地模型'),
                           (self.hardware_tab, '运行配置'), (self.storage_tab, '资料与软件')]:
            self.tabs.add(tab, text=title)
        self.build_guide()
        self.build_models()
        self.build_hardware()
        self.build_storage()
        self.status = tk.StringVar(value='正在检测硬件…')
        status_label=ttk.Label(container, textvariable=self.status, foreground='#526174', wraplength=width-80)
        # Reserve the footer before allowing the notebook to consume remaining space.
        status_label.pack(side='bottom',fill='x',pady=(12,6),before=self.tabs)
        footer = ttk.Frame(container)
        footer.pack(side='bottom',fill='x',before=status_label)
        if wizard:
            self.next_button = ttk.Button(footer, text='下一步：资料位置', command=self.next_step)
            self.next_button.pack(side='left')
        self.save_button = ttk.Button(footer, text='完成设置' if wizard else '保存设置', style='Primary.TButton', command=self.save)
        self.save_button.pack(side='right')
        ttk.Button(footer, text='稍后配置' if wizard else '取消', command=self.close).pack(side='right', padx=12)
        if not wizard:
            self.tabs.select(self.model_tab)
        self.refresh_models()
        self.update_idletasks()
        self.geometry(f'+{max(10, (self.winfo_screenwidth()-width)//2)}+{max(10, (self.winfo_screenheight()-height)//2-30)}')
        self.deiconify()
        self.grab_set()
        self.timer = self.after(100, self.poll)
        self.run_async(lambda: product.hardware(self.data['data_root']), self.hardware_done)

    def build_guide(self):
        body = ttk.Frame(self.guide_tab)
        body.pack(fill='both', expand=True)
        text = tk.Text(body, wrap='word', font=('Microsoft YaHei UI', 10), relief='flat', padx=10, pady=10)
        scroll = ttk.Scrollbar(body, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        text.insert('1.0', HELP)
        text.configure(state='disabled')
        row = ttk.Frame(self.guide_tab)
        row.pack(fill='x', pady=(12, 0))
        for name, url in product.MODEL_SOURCES.items():
            ttk.Button(row, text=name+' 官方来源 ↗', command=lambda link=url: webbrowser.open(link)).pack(side='left', padx=(0, 8))

    def build_models(self):
        ttk.Label(self.model_tab, text='导入只登记目录，不复制或下载模型。支持在不同磁盘保存多个模型。').pack(anchor='w', pady=(0, 10))
        self.models = ttk.Treeview(self.model_tab, columns=('name', 'size', 'status'), show='headings', height=6)
        for key, label, width in [('name', '模型名称', 240), ('size', '占用空间', 120), ('status', '本地验证状态', 300)]:
            self.models.heading(key, text=label)
            self.models.column(key, width=width, stretch=(key=='status'))
        self.models.pack(fill='both', expand=True)
        self.models.bind('<<TreeviewSelect>>', lambda _: self.model_selected())
        self.model_path = tk.StringVar(value='请选择模型')
        ttk.Label(self.model_tab, textvariable=self.model_path, wraplength=1000, foreground='#64748b').pack(fill='x', pady=10)
        self.model_buttons = []
        row = ttk.Frame(self.model_tab)
        row.pack(fill='x')
        for label, command in [('导入本地目录…', self.import_model), ('设为当前模型', self.activate_model),
                               ('移出列表', self.unregister), ('删除本地模型文件…', self.erase_model)]:
            button = ttk.Button(row, text=label, command=command)
            button.pack(side='left', padx=(0, 8))
            self.model_buttons.append(button)

    def build_hardware(self):
        self.machine_text = tk.StringVar(value='正在检查 CPU、内存、NVIDIA 环境与可用磁盘空间…')
        ttk.Label(self.hardware_tab, textvariable=self.machine_text, justify='left', wraplength=1050).pack(anchor='w', fill='x')
        row = ttk.Frame(self.hardware_tab)
        row.pack(fill='x', pady=12)
        ttk.Button(row, text='重新检测', command=self.detect).pack(side='left')
        ttk.Button(row, text='GPU 加速说明', command=self.gpu_help).pack(side='left', padx=8)
        cfg = self.data['runtime']
        self.preset = tk.StringVar(value=self.data.get('preset', '平衡模式'))
        self.advanced = tk.BooleanVar(value=self.data.get('advanced', False))
        self.device = tk.StringVar(value='NVIDIA GPU' if cfg['device']=='cuda' else 'CPU')
        self.precision = tk.StringVar(value=cfg['compute_type'])
        self.threads = tk.StringVar(value=str(cfg['cpu_threads']))
        self.beam = tk.StringVar(value=str(cfg['beam_size']))
        presets = ttk.Frame(self.hardware_tab)
        presets.pack(fill='x', pady=6)
        ttk.Label(presets, text='普通模式').pack(side='left', padx=(0, 12))
        preset_combo=ttk.Combobox(presets, textvariable=self.preset, values=['平衡模式', '准确率优先', '速度优先'], state='readonly', width=14)
        preset_combo.pack(side='left')
        preset_combo.bind('<<ComboboxSelected>>',lambda _:self.apply_recommendation())
        ttk.Button(presets, text='应用硬件推荐', command=self.apply_recommendation).pack(side='left', padx=10)
        ttk.Checkbutton(presets, text='高级模式', variable=self.advanced, command=self.toggle_advanced).pack(side='right')
        self.advanced_frame = ttk.LabelFrame(self.hardware_tab, text='高级参数', padding=10)
        self.advanced_frame.pack(fill='x', pady=8)
        self.advanced_widgets = []
        for label, variable, values, width in [('运行方式', self.device, ['CPU', 'NVIDIA GPU'], 14),
                ('精度', self.precision, ['int8', 'float32', 'int8_float32', 'float16', 'int8_float16'], 16),
                ('线程', self.threads, [str(i) for i in range(1, (os.cpu_count() or 1)+1)], 5),
                ('搜索宽度', self.beam, ['1', '5'], 5)]:
            ttk.Label(self.advanced_frame, text=label).pack(side='left', padx=(0, 4))
            widget = ttk.Combobox(self.advanced_frame, textvariable=variable, values=values, width=width, state='readonly')
            widget.pack(side='left', padx=(0, 12))
            self.advanced_widgets.append(widget)
        self.recommendation = tk.StringVar(value='当前配置保持不变。切换模型或参数后，建议先做短音频测试。')
        self.recommendation_label = ttk.Label(self.hardware_tab, textvariable=self.recommendation, wraplength=1050, foreground='#64748b')
        self.recommendation_label.pack(fill='x', pady=6)
        row = ttk.Frame(self.hardware_tab)
        row.pack(fill='x', pady=8)
        self.test_button = ttk.Button(row, text='选择短音频并测试…', command=self.test_model)
        self.test_button.pack(side='left')
        self.test_result = tk.StringVar(value='未测试；测试结果只保存在本地配置中。')
        ttk.Label(self.hardware_tab, textvariable=self.test_result, wraplength=1050, foreground='#2563a6').pack(fill='x')
        self.toggle_advanced()

    def build_storage(self):
        self.data_root = tk.StringVar(value=self.data['data_root'])
        self.model_home = tk.StringVar(value=self.data['model_home'])
        for label, variable in [('课堂资料位置', self.data_root), ('模型存储建议位置', self.model_home)]:
            ttk.Label(self.storage_tab, text=label, font=('Microsoft YaHei UI', 11, 'bold')).pack(anchor='w', pady=(10, 6))
            row = ttk.Frame(self.storage_tab)
            row.pack(fill='x')
            ttk.Entry(row, textvariable=variable).pack(side='left', fill='x', expand=True)
            ttk.Button(row, text='选择…', command=lambda v=variable:self.choose_directory(v)).pack(side='left', padx=(8, 0))
        ttk.Label(self.storage_tab, text='修改资料位置后重启生效。旧资料、课程列表和模型保留在原处，不会自动移动或合并。\n模型存储位置只用于打开目录的默认建议；已导入模型可保留在任意本地目录。',
                  wraplength=1000, foreground='#64748b').pack(fill='x', pady=14)
        ttk.Separator(self.storage_tab).pack(fill='x', pady=12)
        ttk.Label(self.storage_tab, text='课记 · ClassNote '+product.VERSION+'\n本地 AI 课堂录音转写工具\nWindows 10/11 64 位 · 简体中文\n'+('安装版：包含 CPU 运行环境。' if product.FROZEN else '本机部署版：使用现有 Python 与 Faster-Whisper 环境。'), justify='left').pack(anchor='w')
        ttk.Button(self.storage_tab, text='检查 GitHub 更新…', command=self.check_updates).pack(anchor='w', pady=14)
        ttk.Label(self.storage_tab, text='音频处理使用 FFmpeg；许可和对应源码获取方式见第三方声明。',
                  foreground='#64748b',wraplength=1000).pack(anchor='w')
        ttk.Button(self.storage_tab, text='查看第三方许可', command=self.show_licenses).pack(anchor='w',pady=8)

    def show_licenses(self):
        path=product.RESOURCES/'THIRD_PARTY_NOTICES.md'
        if not path.is_file():
            messagebox.showerror('声明文件缺失','请从官方 Releases 重新安装完整程序。',parent=self)
            return
        window=tk.Toplevel(self)
        window.title('第三方许可 · ClassNote')
        window.geometry('760x540')
        frame=ttk.Frame(window,padding=12)
        frame.pack(fill='both',expand=True)
        scroll=ttk.Scrollbar(frame)
        scroll.pack(side='right',fill='y')
        text=tk.Text(frame,wrap='word',font=('Microsoft YaHei UI',10),yscrollcommand=scroll.set)
        text.pack(fill='both',expand=True)
        scroll.configure(command=text.yview)
        text.insert('1.0',path.read_text(encoding='utf-8'))
        text.configure(state='disabled')
        licenses=product.RESOURCES/'licenses' if product.FROZEN else product.ROOT/'docs/licenses'
        ttk.Button(window,text='打开许可文件夹',command=lambda:os.startfile(str(licenses))).pack(side='left',padx=12,pady=10)
        ttk.Button(window,text='获取对应第三方源码',command=lambda:webbrowser.open(
            'https://github.com/'+product.RELEASE_REPO+'/releases/tag/v1.0')).pack(side='left',pady=10)

    def check_updates(self):
        if self.busy:return
        self.status.set('正在查询 GitHub 最新版本…')
        def checked(release):
            self.status.set('更新查询完成。')
            if release is None:
                messagebox.showinfo('尚无正式版本','GitHub 当前尚无正式 Release，可能只有预发布版本。\n可通过 README 的 Releases 入口下载；不会自动下载或安装更新。',parent=self)
                return
            text=f"当前版本：{product.VERSION}\nGitHub 最新版本：{release['tag']}\n\n{release['notes']}\n\n是否打开 GitHub Releases 下载页面？"
            if messagebox.askyesno('手动检查更新',text,parent=self):webbrowser.open(release['url'])
        self.run_async(product.check_release,checked)

    def choose_directory(self, variable):
        if self.busy:
            return
        value = filedialog.askdirectory(parent=self, initialdir=variable.get() if Path(variable.get()).exists() else str(Path.home()))
        if value:
            variable.set(value)

    def refresh_models(self, selected=None):
        self.models.delete(*self.models.get_children())
        for model in self.data['models']:
            current = ' · 当前' if model['id']==self.data.get('active_model') else ''
            self.models.insert('', 'end', iid=model['id'], values=(model['name']+current, product.readable_size(model['bytes']), model['validation']))
        ids = self.models.get_children()
        selected = selected if selected in ids else (self.data.get('active_model') if self.data.get('active_model') in ids else (ids[0] if ids else None))
        if selected:
            self.models.selection_set(selected)
        self.model_selected()

    def selected(self):
        selection = self.models.selection()
        return next((m for m in self.data['models'] if selection and m['id']==selection[0]), None)

    def model_selected(self):
        model = self.selected()
        self.model_path.set(model['path'] if model else '尚未导入模型；请先阅读使用引导。')

    def import_model(self):
        if self.busy:
            return
        folder = filedialog.askdirectory(parent=self, title='选择完整的本地 CTranslate2 模型目录',
                                         initialdir=self.data['model_home'] if Path(self.data['model_home']).exists() else str(Path.home()))
        if folder:
            self.status.set('检查模型目录和中文兼容性…')
            def imported(model):
                product.register_model(self.data, model)
                self.refresh_models(model['id'])
                self.status.set('模型文件检查通过；请前往运行配置，执行短音频测试。')
            self.run_async(lambda: product.inspect_model(folder), imported)

    def activate_model(self):
        if self.busy:
            return
        model = self.selected()
        if model:
            self.data['active_model'] = model['id']
            self.refresh_models(model['id'])
            self.status.set('已选择 ' + model['name'] + '；保存后生效。')

    def unregister(self):
        if self.busy:
            return
        model = self.selected()
        if model and messagebox.askyesno('移出模型列表', f"移出“{model['name']}”？\n本地模型文件保留。保存设置后生效。", parent=self):
            self.data['models'].remove(model)
            if self.data.get('active_model') == model['id']:
                self.data['active_model'] = self.data['models'][0]['id'] if self.data['models'] else None
            self.refresh_models()

    def erase_model(self):
        if self.busy:
            return
        model = self.selected()
        if not model:
            return
        if not messagebox.askyesno('永久删除模型文件', f"将永久删除下列完整目录及其中所有文件：\n\n{model['path']}\n\n占用 {product.readable_size(model['bytes'])}。此操作无法撤销。\n是否继续？", parent=self):
            return
        from gui import ask_text
        value = ask_text(self, '再次确认删除', '请输入模型名称确认永久删除：'+model['name'], confirm='永久删除')
        if value != model['name']:
            return
        self.app.model = None
        gc.collect()
        def erased(_):
            self.data['models'].remove(model)
            if self.data.get('active_model') == model['id']:
                self.data['active_model'] = self.data['models'][0]['id'] if self.data['models'] else None
            # Physical deletion is immediate, so commit only this removal even if the dialog is cancelled later.
            self.app.settings['models'] = [m for m in self.app.settings['models'] if m['id'] != model['id']]
            if self.app.settings.get('active_model') == model['id']:
                self.app.settings['active_model'] = self.app.settings['models'][0]['id'] if self.app.settings['models'] else None
            product.atomic_json(product.SETTINGS, self.app.settings)
            self.app.apply_product_settings()
            self.refresh_models()
            self.status.set('本地模型目录已删除。')
        self.run_async(lambda: product.delete_model_files(model, self.data), erased)

    def toggle_advanced(self):
        if self.advanced.get():
            self.advanced_frame.pack(fill='x', pady=8, before=self.recommendation_label)
        else:
            self.advanced_frame.pack_forget()

    def next_step(self):
        order=[self.guide_tab,self.storage_tab,self.model_tab,self.hardware_tab]
        current=next((i for i,tab in enumerate(order) if str(tab)==self.tabs.select()),0)
        index=min(current+1,len(order)-1)
        self.tabs.select(order[index])
        self.next_button.configure(text=['下一步：资料位置','下一步：导入模型','下一步：硬件与测试','请测试并确认保存'][index])

    def detect(self):
        if not self.busy:
            self.status.set('正在检测硬件…')
            self.run_async(lambda: product.hardware(self.data_root.get()), self.hardware_done)

    def hardware_done(self, machine):
        self.machine = machine
        gpu = '；'.join(f'{g[0]} / {g[1]} MB / 驱动 {g[2]}' for g in machine['gpus']) or '未检测到 NVIDIA GPU'
        self.machine_text.set(f"CPU：{machine['cpu']} · {machine['physical_cores']} 核 / {machine['logical_cores']} 线程\n内存：{product.readable_size(machine['ram_bytes'])} · 当前可用 {product.readable_size(machine['available_ram_bytes'])}\n资料盘可用：{product.readable_size(machine['free_disk_bytes'])}\nNVIDIA：{gpu}\nCTranslate2 {machine['ctranslate2']} · {machine['gpu_status']}")
        self.status.set('硬件检测完成；当前设置尚未更改。')

    def gpu_help(self):
        messagebox.showinfo('NVIDIA 可选加速', '本机环境没有经过 NVIDIA 实机推理验收。\n\n当前依赖 CTranslate2 4.9.2；检测 cuBLAS 12 与 cuDNN 9，以及驱动能否枚举 CUDA 设备。检测成功仍须短音频 GPU 测试通过后才能保存。初始化失败会提示并回退 CPU INT8。\n\n自动下载和安装 GPU 组件尚未实现；此版本不会修改驱动、CUDA 或现有 Python 环境。', parent=self)

    def apply_recommendation(self):
        if self.busy or not self.machine:
            return
        try:
            result = product.recommend(self.data, self.machine, self.preset.get())
            self.data['active_model'] = result['active_model']
            self.device.set('CPU')
            self.precision.set(result['compute_type'])
            self.threads.set(str(result['cpu_threads']))
            self.beam.set(str(result['beam_size']))
            self.recommendation.set(result['reason'])
            self.refresh_models()
        except Exception as exc:
            messagebox.showwarning('需要模型', str(exc), parent=self)

    def edited_config(self):
        cfg = product.runtime_config(self.data)
        cfg.update(device='cuda' if self.device.get()=='NVIDIA GPU' else 'cpu', compute_type=self.precision.get(),
                   cpu_threads=int(self.threads.get()), beam_size=int(self.beam.get()))
        if not cfg['model_path']:
            raise ValueError('请先导入并选择一个本地模型。')
        product.validate_runtime(cfg, self.machine)
        return cfg

    def test_model(self):
        if self.busy or not self.machine:
            return
        try:
            cfg = self.edited_config()
            product.inspect_model(cfg['model_path'])
        except Exception as exc:
            messagebox.showwarning('无法测试', str(exc), parent=self)
            return
        path = filedialog.askopenfilename(parent=self, title='选择清晰的中文音频或 MP4 视频（最多测试前30秒）',
                                          filetypes=[('音频和 MP4 视频', '*.aac *.m4a *.mp3 *.wav *.flac *.mp4')])
        if not path:
            return
        self.app.model = None
        gc.collect()
        self.run_async(lambda: product.benchmark(cfg, path, self.stop, lambda text:self.events.put(('status',text))),
                       lambda result:self.test_done(cfg, result))

    def test_done(self, cfg, result):
        model = next(m for m in self.data['models'] if m['path']==cfg['model_path'])
        model['benchmarks'] = [*model.get('benchmarks', []), result][-10:]
        model['validation'] = '本地 '+result['device']+' 推理通过'
        self.refresh_models(model['id'])
        gpu = f" · GPU 总占用采样峰值 {result['gpu_used_mb']:.0f} MB" if result['gpu_used_mb'] is not None else ''
        self.test_result.set(f"加载 {result['load_seconds']:.1f}s · 音频 {result['audio_seconds']:.1f}s · 推理 {result['inference_seconds']:.1f}s · 实时率 {result['realtime_factor']:.2f}（越低越快）\n本进程内存采样峰值 {product.readable_size(result['rss_bytes'])}{gpu}。点击保存后保留测试结果与配置。")
        self.status.set('性能测试完成；测试文本未保存。请确认配置后保存。')

    def run_async(self, action, callback):
        if self.busy:
            return
        self.busy = True
        self.stop.clear()
        self.save_button.configure(state='disabled')
        self.test_button.configure(state='disabled')
        for button in self.model_buttons:
            button.configure(state='disabled')
        def worker():
            try:
                self.events.put(('result', (callback, action())))
            except Exception as exc:
                self.events.put(('error', (exc, traceback.format_exc())))
        threading.Thread(target=worker, name='classnote-settings', daemon=False).start()

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'status':
                    self.status.set(value)
                    continue
                self.busy = False
                self.save_button.configure(state='normal')
                self.test_button.configure(state='normal')
                for button in self.model_buttons:
                    button.configure(state='normal')
                if kind == 'result':
                    try:
                        value[0](value[1])
                    except Exception as exc:
                        messagebox.showerror('未完成', str(exc), parent=self)
                else:
                    if self.device.get() == 'NVIDIA GPU':
                        self.device.set('CPU')
                        self.precision.set('int8')
                    self.status.set('操作未完成；请检查提示。')
                    from gui import error_log
                    log = error_log(value[1])
                    messagebox.showerror('操作未完成', str(value[0])+'\n\n本地日志：'+str(log), parent=self)
        except queue.Empty:
            pass
        self.timer = self.after(100, self.poll)

    def save(self):
        if self.busy or not self.machine:
            return
        try:
            cfg = self.edited_config() if self.data['models'] else product.runtime_config(self.data)
            if cfg['device'] == 'cuda':
                active = next(m for m in self.data['models'] if m['id']==self.data['active_model'])
                if not any(all(test.get(key)==cfg[key] for key in ('device','compute_type','cpu_threads','beam_size')) for test in active.get('benchmarks', [])):
                    raise ValueError('请先使用当前 GPU 参数完成一次短音频测试，再保存 GPU 配置。')
            data_root = Path(self.data_root.get()).expanduser().resolve()
            model_home = Path(self.model_home.get()).expanduser().resolve()
            if data_root.name.casefold() == 'courseaudio':
                raise ValueError('请选择 CourseAudio 与课程文件夹共同所在的上级目录。')
            if data_root == product.ROOT or product.ROOT in data_root.parents:
                raise ValueError('资料应保存在程序目录外。')
            changed = data_root != Path(self.app.settings['data_root']).resolve()
            if changed and not messagebox.askyesno('更改资料位置', f'重启后使用：\n{data_root}\n\n旧资料与原课程列表保留在原处，不会移动或合并。\n确认保存新的位置？', parent=self):
                return
            data_root.mkdir(parents=True, exist_ok=True)
            model_home.mkdir(parents=True, exist_ok=True)
            self.data.update(data_root=str(data_root), model_home=str(model_home), setup_complete=True,
                             runtime=cfg, preset=self.preset.get(), advanced=self.advanced.get())
            product.atomic_json(product.SETTINGS, self.data)
            self.app.settings = deepcopy(self.data)
            self.app.apply_product_settings()
            if changed:
                messagebox.showinfo('重启后生效', '资料位置已保存。请退出后重新打开课记，使用新位置。\n当前窗口仍使用原资料位置。', parent=self)
            self.destroy_dialog()
        except Exception as exc:
            messagebox.showwarning('尚未保存', str(exc), parent=self)

    def close(self):
        if self.busy:
            messagebox.showinfo('操作正在运行', '请等待当前检测或测试完成后再关闭。\n所有处理均在本机进行。', parent=self)
            return
        self.destroy_dialog()

    def destroy_dialog(self):
        self.grab_release()
        self.destroy()

    def destroy(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer=None
        super().destroy()
