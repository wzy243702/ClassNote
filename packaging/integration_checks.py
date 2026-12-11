"""Release-only integration checks using synthetic audio and isolated data."""
from pathlib import Path
import hashlib
import threading
import wave


def engine_checks(b, audio, directory, get_model):
    directory.mkdir(parents=True,exist_ok=True)
    with wave.open(str(audio),'rb') as source:
        params=source.getparams()
        voice=source.readframes(params.nframes)
    def fixture(name):
        target=directory/name
        prefix=int.from_bytes(hashlib.sha256(name.encode()).digest()[:2],'little')%6000
        with wave.open(str(target),'wb') as output:
            output.setparams(params)
            output.writeframes(bytes(prefix*params.sampwidth)+voice)
        return target
    def no_model():raise AssertionError('Dedup or saved checkpoint unexpectedly invoked inference')
    def raises(kind,action):
        try:action()
        except kind:return
        raise AssertionError('Expected '+kind.__name__)
    b.setup()
    course=b.add_course('离线打包验收')
    original=fixture('中文 空格&录音_20261210_090000.wav')
    original_hash=b.file_hash(original)
    entries,day=b.prepare([original],course=course)
    single=b.run_job(course,day,entries,get_model)
    assert single['complete'] and Path(single['output']).name=='离线打包验收_2026-12-10.md'
    assert (b.RAW/'离线打包验收_2026-12-10.wav').exists()
    assert b.file_hash(original)==original_hash
    assert b.run_job(course,day,entries,no_model)['skipped']
    first=fixture('20261211_090000.wav')
    second=fixture('20261211_091000.wav')
    entries,day=b.prepare([second,first],course=course)
    assert entries[0]['original_name']==first.name
    merged=b.run_job(course,day,entries,get_model)
    assert merged['complete'] and '## 录音 2' in Path(merged['output']).read_text(encoding='utf8')
    assert '累计起点 '+b.stamp(entries[0]['duration']) in Path(merged['output']).read_text(encoding='utf8')
    assert (b.RAW/'离线打包验收_2026-12-11_01.wav').is_file()
    assert (b.RAW/'离线打包验收_2026-12-11_02.wav').is_file()
    conflict=fixture('20261211_100000.wav')
    collision_entries,collision_day=b.prepare([conflict],course=course)
    raises(FileExistsError,lambda:b.run_job(course,collision_day,collision_entries,get_model))
    cancelled=fixture('20261212_090000.wav')
    entries,day=b.prepare([cancelled],course=course)
    stop=threading.Event()
    def notified(event):
        if event['type']=='checkpoint_saved':stop.set()
    raises(b.JobCancelled,lambda:b.run_job(course,day,entries,get_model,notify=notified,stop_event=stop))
    assert list(b.CHECK.glob('*.json'))
    assert b.run_job(course,day,entries,no_model)['complete']
    assert not list(b.CHECK.glob('*.json'))
    failed=fixture('20261213_090000.wav')
    entries,day=b.prepare([failed],course=course)
    def failure():raise RuntimeError('Synthetic release verification failure')
    partial=b.run_job(course,day,entries,failure)
    assert not partial['complete'] and '[待核对]' in Path(partial['output']).read_text(encoding='utf8')
    assert list(b.LOG.glob('*.errors.json'))
    assert b.run_job(course,day,entries,get_model)['complete']
    assert not list(b.LOG.glob('*.errors.json'))
    assert not Path(partial['output']).exists()
    lock=b.acquire_session()
    try:raises(BlockingIOError,b.acquire_session)
    finally:b.release_session(lock)
    return {'single_cpu':True,'multiple_cpu':True,'archive_names':True,'dedup':True,
            'cumulative_timestamps':True,'collision_no_overwrite':True,'checkpoint_resume':True,
            'failure_recovery':True,'source_preserved':True,'session_lock':True}


def gui_job(app,b,audio,root):
    """Actual GUI worker and Tk event loop; native gestures are tested separately."""
    import time
    import shutil
    from tkinter import messagebox
    course=b.add_course('GUI打包验收')
    app.refresh_courses(course)
    app.day_var.set('2026-12-15')
    opened=[]
    app.open_output=lambda:opened.append(True)
    messagebox.askyesno=lambda *a,**k:True
    ticks=0
    def spin_until(condition):
        nonlocal ticks
        deadline=time.monotonic()+600
        while not condition():
            root.update()
            time.sleep(.01)
            ticks+=1
            if time.monotonic()>deadline:raise TimeoutError('GUI integration timed out')
        root.update()
    dated=audio.parent/'20261215_090000.wav'
    shutil.copy2(audio,dated)
    app.load_files([str(dated)])
    spin_until(lambda:not app.busy)
    app.review()
    spin_until(lambda:bool(opened))
    assert app.result_frame.winfo_ismapped()
    assert app.result_title.cget('text')=='转写完成'
    return {'background_inference':True,'event_loop_ticks':ticks,'completion_page':True,
            'folder_open_callback':True,'native_gestures':False}
