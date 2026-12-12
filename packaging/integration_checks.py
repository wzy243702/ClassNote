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
    reads=[]
    entries,day=b.prepare([original],course=course,notify=reads.append)
    assert reads and all(e['type']=='read_progress' for e in reads)
    assert any(e['stage']=='解码检查音轨' and 0<e['fraction']<1 for e in reads)
    assert reads[-1]['fraction']==1 and reads[-1]['count']==1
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
    # A declined optional date gets a stable numeric name, including after restart.
    undated=fixture('未识别日期.wav')
    questions=[]
    def skip_date(prompt):
        questions.append(prompt)
        return ''
    entries,number=b.prepare([undated],ask=skip_date,course=course)
    assert len(questions)==1 and '可选' in questions[0]
    assert number.isdecimal() and len(number)==10 and entries[0]['date'] is None
    stop.clear()
    raises(b.JobCancelled,lambda:b.run_job(course,number,entries,get_model,notify=notified,stop_event=stop))
    restored,restored_number=b.prepare([undated],ask=skip_date,course=course)
    assert restored_number==number
    result=b.run_job(course,restored_number,restored,no_model)
    assert result['complete'] and Path(result['output']).name==f'离线打包验收_{number}.md'
    assert (b.RAW/f'离线打包验收_{number}.wav').is_file()
    assert '- 上课日期：未填写' in Path(result['output']).read_text(encoding='utf8')
    meta=b.read_meta(Path(result['output']))
    assert meta['date'] is None and meta['naming_id']==number
    repeated,repeated_number=b.prepare([undated],ask=skip_date,course=course)
    assert repeated_number==number and b.run_job(course,number,repeated,no_model)['skipped']
    manual=fixture('手动指定日期.wav')
    entries,manual_day=b.prepare([manual],ask=lambda _: '2026-12-16',course=course)
    assert manual_day=='2026-12-16' and entries[0]['date']==manual_day
    detected=fixture('20261217_090000.wav')
    unknown=fixture('日期缺失的第二段.wav')
    def order_only(prompt):
        assert '上课日期' not in prompt, 'A recognized batch date should not be requested again'
        return '1 2'
    entries,detected_day=b.prepare([detected,unknown],ask=order_only,course=course)
    assert detected_day=='2026-12-17' and all(e['date']==detected_day for e in entries)
    raises(ValueError,lambda:b.prepare([manual],ask=lambda _: 'invalid date',course=course))
    raises(ValueError,lambda:b.prepare([first,detected],ask=order_only,course=course))
    # The desktop accepts a batch spanning different days and unknown dates.
    batch_questions=[]
    def no_batch_date(prompt):
        batch_questions.append(prompt)
        return ''
    jobs=b.prepare_batch([first,detected,unknown],ask=no_batch_date,course=course)
    assert len(jobs)==3 and len(batch_questions)==1
    assert jobs[0]['day']=='2026-12-11' and jobs[1]['day']=='2026-12-17'
    assert jobs[2]['day'].isdecimal() and jobs[2]['entries'][0]['date'] is None
    batch_events=[]
    batch=b.run_batch(course,jobs,get_model,notify=batch_events.append)
    assert batch['complete'] and len(batch['outputs'])>=2
    assert len([e for e in batch_events if e['type']=='batch_job_done'])==3
    assert set(batch['successful_recordings']+batch['skipped_recordings'])=={first.name,detected.name,unknown.name}
    return {'single_cpu':True,'multiple_cpu':True,'archive_names':True,'dedup':True,
            'cumulative_timestamps':True,'collision_no_overwrite':True,'checkpoint_resume':True,
            'failure_recovery':True,'source_preserved':True,'session_lock':True,
            'optional_date':True,'random_number_resume':True,'random_number_dedup':True,
            'manual_date':True,'partly_detected_date':True,'mixed_date_batch':True}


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
    second=audio.parent/'20261215_091000.wav'
    shutil.copy2(audio,dated)
    with wave.open(str(audio),'rb') as source:
        params=source.getparams();voice=source.readframes(params.nframes)
    with wave.open(str(second),'wb') as output:
        output.setparams(params);output.writeframes(bytes(params.sampwidth*1000)+voice)
    completed=[];read_values=[]
    backend_event=app.backend_event
    def observe(event):
        if event['type']=='checkpoint_saved':
            assert not opened and not app.result_frame.winfo_ismapped()
            completed.append(event['file'])
        backend_event(event)
        if event['type']=='read_progress':
            assert not opened and not app.result_frame.winfo_ismapped()
            expected='indeterminate' if event.get('fraction') is None else 'determinate'
            assert str(app.progress.cget('mode'))==expected
            if event.get('fraction') is not None:read_values.append(app.percent.get())
    app.backend_event=observe
    app.load_files([str(second),str(dated)])
    spin_until(lambda:not app.busy)
    app.review()
    spin_until(lambda:bool(opened))
    assert app.result_frame.winfo_ismapped()
    assert app.result_title.cget('text')=='转写完成'
    assert len(opened)==1 and completed==[dated.name,second.name]
    assert any(0<value<100 for value in read_values) and read_values[-1]==100
    assert (b.RAW/'GUI打包验收_2026-12-15_01.wav').is_file()
    assert (b.RAW/'GUI打包验收_2026-12-15_02.wav').is_file()
    app.backend_event=backend_event
    return {'background_inference':True,'event_loop_ticks':ticks,'completion_page':True,
            'folder_open_callback':True,'batch_completion_opens_once':True,
            'read_progress_visible':True,'native_gestures':False}
