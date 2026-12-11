"""Offline diagnostics for build verification. Writes only an explicitly requested test directory."""
import argparse
import json
from pathlib import Path
import sys
import threading
import traceback


def main(argv):
    parser=argparse.ArgumentParser()
    parser.add_argument('report')
    parser.add_argument('--model')
    parser.add_argument('--audio')
    args=parser.parse_args(argv)
    report_path=Path(args.report).resolve()
    report_path.parent.mkdir(parents=True,exist_ok=True)
    import struct
    result={'frozen':bool(getattr(sys,'frozen',False)),'is_64_bit':struct.calcsize('P')==8,'checks':{}}
    app=None
    try:
        import os
        os.environ['CLASSNOTE_STATE_DIR']=str(report_path.parent/'config')
        os.environ['CLASSNOTE_WORK_DIR']=str(report_path.parent/'work')
        import classnote_runtime as p
        settings=p.load_settings()
        settings.update(data_root=str(report_path.parent/'data'),model_home=str(report_path.parent/'models'))
        if args.model:
            model=p.inspect_model(args.model)
            p.register_model(settings,model)
            settings.update(setup_complete=True)
            settings['runtime'].update(cpu_threads=8)
        p.atomic_json(p.SETTINGS,settings)
        # No network allowed during GUI, model loading or transcription diagnostics.
        import socket
        def blocked(*args,**kwargs):raise AssertionError('Unexpected network operation')
        socket.socket.connect=blocked
        socket.create_connection=blocked
        import transcribe as b
        import ctranslate2
        import av
        result['checks']['no_external_python_paths']=not any('.venv' in s or 'Python312' in s for s in sys.path)
        result['checks']['cpu_types']=sorted(ctranslate2.get_supported_compute_types('cpu'))
        result['checks']['av_versions']=av.library_versions
        import psutil
        result['checks']['loaded_libraries']=[item.path for item in psutil.Process().memory_maps()
                                             if item.path.lower().endswith(('.dll','.pyd'))]
        result['checks']['hardware']=p.hardware(settings['data_root'])
        if args.model and args.audio:
            result['checks']['benchmark']=p.benchmark(b.CONFIG,args.audio,threading.Event())
            holder=[]
            def get_model():
                if not holder:holder.append(b.WhisperModel(b.CONFIG['model_path'],device='cpu',compute_type='int8',cpu_threads=8,local_files_only=True))
                return holder[0]
            from integration_checks import engine_checks
            result['checks']['transcription']=engine_checks(b,Path(args.audio),report_path.parent/'fixtures',get_model)
            holder.clear()
        import gui
        import tkinter as tk
        from tkinter import messagebox
        errors=[]
        messagebox.showwarning=lambda *a,**k:errors.append(str(a))
        messagebox.showerror=lambda *a,**k:errors.append(str(a))
        messagebox.showinfo=lambda *a,**k:None
        root=tk.Tk()
        app=gui.App(root)
        if args.model and args.audio:
            from classnote_settings import SettingsDialog
            import time
            dialog=SettingsDialog(app)
            deadline=time.monotonic()+20
            while dialog.busy:
                root.update()
                time.sleep(.01)
                if time.monotonic()>deadline:raise TimeoutError('Settings hardware check timed out')
            footer={}
            for tab,name in [(dialog.model_tab,'models'),(dialog.hardware_tab,'hardware'),(dialog.storage_tab,'storage')]:
                dialog.tabs.select(tab)
                root.update()
                visible=bool(dialog.save_button.winfo_ismapped())
                bottom=dialog.save_button.winfo_rooty()-dialog.winfo_rooty()+dialog.save_button.winfo_height()
                assert visible and bottom<=dialog.winfo_height(),name+' settings footer is hidden'
                footer[name]=True
            dialog.close()
            result['checks']['settings_footer_visible']=footer
            from integration_checks import gui_job
            result['checks']['gui_job']=gui_job(app,b,Path(args.audio),root)
        ticks=0
        wizard_seen=False
        def tick():
            nonlocal ticks,wizard_seen
            ticks+=1
            for child in root.winfo_children():
                if isinstance(child,tk.Toplevel) and child.winfo_viewable():
                    wizard_seen=True
                    if not getattr(child,'busy',False):
                        if hasattr(child,'save_button') and not child.save_button.winfo_ismapped():
                            errors.append('Wizard footer is hidden')
                        child.close()
            if ticks<35:root.after(100,tick)
            else:app.shutdown()
        root.after(100,tick)
        root.mainloop()
        assert not errors,errors
        result['checks']['gui']={'ticks':ticks,'first_start_wizard':wizard_seen,'shutdown':True}
        result['checks']['loaded_libraries_after_run']=[item.path for item in psutil.Process().memory_maps()
                                                       if item.path.lower().endswith(('.dll','.pyd'))]
        result['success']=True
    except BaseException:
        result['success']=False
        result['error']=traceback.format_exc()
        if app and not app.closed:
            try:app.shutdown()
            except Exception:pass
    finally:
        report_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    if not result['success']:raise SystemExit(1)
