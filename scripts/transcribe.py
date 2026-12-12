"""Offline classroom transcription. ClassNote supplies paths; archive rules are unchanged."""
import contextlib
import hashlib
import json
import logging
import msvcrt
import os
import re
import secrets
import shutil
import threading
from pathlib import Path
import time
import traceback
import uuid
from datetime import datetime

import classnote_runtime as product
ROOT = product.ROOT
_settings = product.load_settings()
globals().update(product.data_paths(_settings))
for key, value in {
    'HF_HOME': product.WORK / 'cache', 'HF_HUB_CACHE': product.WORK / 'cache' / 'hub',
    'HUGGINGFACE_HUB_CACHE': product.WORK / 'cache' / 'hub',
    'XDG_CACHE_HOME': product.WORK / 'cache', 'PIP_CACHE_DIR': product.WORK / 'pip_cache',
    'TEMP': product.WORK / 'tmp', 'TMP': product.WORK / 'tmp',
}.items():
    os.environ[key] = str(value)
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['DO_NOT_TRACK'] = '1'
import av
import numpy as np
from faster_whisper import WhisperModel
from transcript_text import recognized_segment,simplified

FORMATS = {'.aac', '.m4a', '.mp3', '.wav', '.flac', '.mp4'}

save_json = product.atomic_json

def stamp(seconds, srt=False):
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d}' + (f',{ms:03d}' if srt else '')

def file_hash(path,progress=None,stop_event=None):
    digest = hashlib.sha256()
    total=path.stat().st_size if progress else 0
    position=0;last_update=0
    with path.open('rb') as src:
        while block := src.read(8 * 1024 * 1024):
            if stop_event is not None and stop_event.is_set():raise JobCancelled()
            digest.update(block)
            position+=len(block)
            now=time.perf_counter()
            if progress and now-last_update>=.2:
                progress(position,total);last_update=now
    if progress:progress(position,total)
    return digest.hexdigest()

def probe(path):
    with av.open(str(path), mode='r') as container:
        if not container.streams.audio:
            raise ValueError('文件中没有音轨')
        stream = container.streams.audio[0]
        duration = float(stream.duration * stream.time_base) if stream.duration else None
        if not duration and container.duration:
            duration = container.duration / av.time_base
        return {'container_duration_seconds': duration, 'metadata': {**container.metadata, **stream.metadata}, 'codec': stream.codec_context.name,
                'sample_rate': stream.codec_context.sample_rate,
                'channels': stream.codec_context.channels}

def chunks(path, seconds,progress=None,stop_event=None):
    """Continuous resampling, bounded buffer, disjoint sample intervals, no input loss.

    Prefer a low-energy boundary in the last 20 seconds. If no silence exists,
    select the quietest 400 ms interval. ASR itself may still misrecognize words.
    """
    rate = 16000
    size = int(seconds * rate)
    pending = []
    buffered = 0
    offset = 0
    decoded=0;last_update=0
    def boundary(samples):
        window = 6400
        lower = max(size - 20 * rate, size // 2)
        starts = np.arange(lower, size - window + 1, 1600)
        rms = np.array([np.mean(samples[s:s+window] ** 2) for s in starts])
        quiet = np.flatnonzero(rms < 0.000025)
        index = quiet[-1] if len(quiet) else int(np.argmin(rms))
        return int(starts[index] + window // 2)
    with av.open(str(path), mode='r') as container:
        resampler = av.AudioResampler(format='s16', layout='mono', rate=rate)
        for frame in container.decode(audio=0):
            if stop_event is not None and stop_event.is_set():raise JobCancelled()
            for converted in resampler.resample(frame):
                samples = converted.to_ndarray().reshape(-1).astype(np.float32) / 32768.0
                decoded+=len(samples)
                now=time.perf_counter()
                if progress and now-last_update>=.2:
                    progress(decoded/rate);last_update=now
                pending.append(samples)
                buffered += len(samples)
                while buffered >= size:
                    combined = np.concatenate(pending)
                    cut = boundary(combined)
                    yield offset / rate, combined[:cut].copy()
                    pending = [combined[cut:].copy()]
                    buffered -= cut
                    offset += cut
        for converted in resampler.resample(None):
            samples = converted.to_ndarray().reshape(-1).astype(np.float32) / 32768.0
            decoded+=len(samples)
            pending.append(samples)
            buffered += len(samples)
        if progress:progress(decoded/rate)
        if buffered:
            yield offset / rate, np.concatenate(pending)


class JobCancelled(KeyboardInterrupt):
    """Cooperative GUI close: raised only at safe checkpoint boundaries."""

class Progress:
    def __init__(self, source, total, index, count, restored, notify=None):
        self.source, self.total, self.index, self.count = source, total, index, count
        self.position = restored
        self.restored = restored
        self.chunk_index = 0
        self.started = time.perf_counter()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.notify = notify

    def emit(self):
        if self.notify:
            elapsed=time.perf_counter()-self.started
            fresh=max(0,self.position-self.restored)
            self.notify({'type':'progress','file':self.source.name,'index':self.index,'count':self.count,
                'total':self.total,'position':self.position,'chunk':self.chunk_index,
                'elapsed':elapsed,'remaining':max(0,self.total-self.position)*elapsed/fresh if fresh else None})

    def show(self):
        self.emit()
        elapsed = time.perf_counter() - self.started
        done = max(0, self.position - self.restored)
        fraction = min(1, self.position / self.total) if self.total else 0
        remaining = max(0, self.total - self.position) * elapsed / done if self.total and done > 0 else None
        logging.info('文件 %s/%s：%s | 总时长 %s | 位置 %s | 分段 %s | 文件 %.1f%% / 队列 %.1f%% | 已耗时 %s | 预计剩余 %s',
            self.index, self.count, self.source.name, stamp(self.total) if self.total else '未知（解码后确定）',
            stamp(self.position), self.chunk_index or '准备中', fraction * 100,
            ((self.index - 1 + fraction) / self.count) * 100, stamp(elapsed),
            stamp(remaining) if remaining is not None else '估算中')

    def watch(self):
        while not self.stop.wait(10): self.show()

    def __enter__(self):
        self.show(); self.thread.start(); return self

    def __exit__(self, *args):
        self.stop.set(); self.thread.join()

def setup():
    for directory in (RAW, CHECK, INDEX, LOG, product.WORK/'tmp'):
        directory.mkdir(parents=True, exist_ok=True)
    if not COURSES.exists(): save_json(COURSES, [])

def course_name(name):
    name = name.strip()
    if (not name or name in ('.','..') or name.casefold()=='courseaudio' or
        re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith(('.', ' ')) or
        re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', name, re.I)):
        raise ValueError('课程名称包含 Windows 不允许的名称或字符')
    return name

def course_folder(course):
    return DATA.parent / course_name(course['name'])

def add_course(name):
    name = course_name(name)
    courses = json.loads(COURSES.read_text(encoding='utf-8-sig'))
    if any(c['name'].casefold()==name.casefold() for c in courses): raise ValueError('课程已在列表中')
    course = {'id':uuid.uuid4().hex, 'name':name}
    root = course_folder(course)
    for sub in ('课堂转写','课件','习题'):
        (root/sub).mkdir(parents=True, exist_ok=True)
    save_json(COURSES, [*courses,course])
    return course

def rename_course(course, name):
    name = course_name(name)
    courses = json.loads(COURSES.read_text(encoding='utf-8-sig'))
    if any(c['id']!=course['id'] and c['name'].casefold()==name.casefold() for c in courses):
        raise ValueError('课程列表中已有此名称')
    old, new = course_folder(course), DATA.parent/name
    if old == new: return course
    if new.exists(): raise FileExistsError('目标课程文件夹已存在，停止改名')
    # Persist the small recovery mapping before moving an entire course folder.
    mapping = INDEX/'课程改名.json'
    save_json(mapping, {'id':course['id'],'old':course['name'],'new':name})
    if old.exists(): old.rename(new)
    for entry in courses:
        if entry['id']==course['id']: entry['name']=name
    save_json(COURSES,courses)
    for checkpoint in CHECK.glob('*.json'):
        state=json.loads(checkpoint.read_text(encoding='utf-8'))
        if state.get('course_id')==course['id']:
            state['course_name']=name; save_json(checkpoint,state)
    mapping.unlink()
    return {'id':course['id'],'name':name}

def delete_course(course):
    courses=json.loads(COURSES.read_text(encoding='utf-8-sig'))
    save_json(COURSES,[c for c in courses if c['id']!=course['id']])

def recover_rename():
    mapping=INDEX/'课程改名.json'
    if not mapping.exists(): return
    data=json.loads(mapping.read_text(encoding='utf-8'))
    old,new=DATA.parent/data['old'],DATA.parent/data['new']
    if old.exists() and new.exists(): raise RuntimeError('课程改名中断且两边均有目录，请先检查')
    if old.exists(): old.rename(new)
    courses=json.loads(COURSES.read_text(encoding='utf-8-sig'))
    for entry in courses:
        if entry['id']==data['id']: entry['name']=data['new']
    save_json(COURSES,courses); mapping.unlink()

def copy_audio(source,course=None,progress=None,stop_event=None):
    def report(stage,fraction):
        if stop_event is not None and stop_event.is_set():raise JobCancelled()
        if progress:progress(stage,fraction)
    def hashed(path,stage,start=0,end=1):
        return file_hash(path,lambda done,total:report(stage,start+(end-start)*done/max(1,total)),stop_event)
    source=Path(source).resolve()
    if not source.is_file() or source.suffix.lower() not in FORMATS: raise ValueError('不是支持的音频或视频文件：'+str(source))
    report('读取文件并计算摘要',0)
    before=source.stat(); digest=hashed(source,'读取文件并计算摘要',0,.25)
    if course:
        known=completed_recordings(course)
        if digest in known:
            for entry in read_meta(known[digest])['files']:
                if Path(entry['archived']).name!=entry['archived']: continue
                existing=RAW/entry['archived']
                if entry['sha256']==digest and existing.is_file() and hashed(existing,'核对已有录音',.25,1)==digest: return existing,digest
    if source.parent == RAW:
        report('录音副本已就绪',1);return source,digest
    target=RAW/source.name
    if target.exists():
        if hashed(target,'核对已有副本',.25,1)==digest: return target,digest
        target=RAW/(source.stem+'_副本_'+digest[:8]+source.suffix)
        if target.exists():
            if hashed(target,'核对已有副本',.25,1)==digest: return target,digest
            raise FileExistsError('录音副本名称冲突，未覆盖：'+str(target))
    temporary=INDEX/(digest+'.copying')
    if temporary.exists():
        if temporary.stat().st_size==before.st_size and hashed(temporary,'核对暂存副本',.25,1)==digest:
            temporary.rename(target);return target,digest
        temporary.unlink()  # Reserved internal copy scratch file, never an original recording.
    try:
        with source.open('rb') as src, temporary.open('xb') as dest:
            copied=0;last_update=0
            while block:=src.read(8*1024*1024):
                if stop_event is not None and stop_event.is_set():raise JobCancelled()
                dest.write(block);copied+=len(block)
                now=time.perf_counter()
                if now-last_update>=.2:
                    report('复制录音',.25+.5*copied/max(1,before.st_size));last_update=now
            dest.flush(); os.fsync(dest.fileno())
        after=source.stat()
        if (before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns or
            temporary.stat().st_size!=before.st_size or hashed(temporary,'校验录音副本',.75,1)!=digest):
            raise ValueError('复制不完整或来源录音发生变化')
        temporary.rename(target)
        return target,digest
    except BaseException:
        if temporary.exists(): temporary.unlink()
        raise

def date_from_text(value):
    match=re.search(r'(?<!\d)(20\d{2})(?:[-年._/](\d{1,2})[-月._/](\d{1,2})日?|(\d{2})(\d{2}))(?!\d)',value)
    if not match: return None,None,None
    try: day=datetime(int(match[1]),int(match[2] or match[4]),int(match[3] or match[5])).strftime('%Y-%m-%d')
    except ValueError: return None,None,None
    tail=value[match.end():]
    clock=re.match(r'[ T_\-]*(\d{2})[:.\-]?(\d{2})[:.\-]?(\d{2})(?!\d)',tail)
    seconds=None
    if clock:
        h,m,s=map(int,clock.groups())
        if h<24 and m<60 and s<60: seconds=h*3600+m*60+s
    return day,seconds,match.end()

def recording_date(path, metadata):
    # Do not mistake generic file/container export creation_time for a proven recording date.
    for key in ('recording_date','date_recorded','origination_date','com.apple.quicktime.creationdate'):
        if metadata.get(key):
            value=metadata[key]
            if key=='origination_date': value+=' '+metadata.get('origination_time','')
            try:
                moment=datetime.fromisoformat(value.replace('Z','+00:00'))
                if moment.tzinfo: value=moment.astimezone().strftime('%Y-%m-%d %H:%M:%S')
            except ValueError: pass
            day,seconds,_=date_from_text(value)
            if day:
                _,_,end=date_from_text(path.stem)
                suffix=path.stem[end:] if end else path.stem
                number=re.search(r'(?:第|分段|part|[_\- ])(\d{1,3})(?:段|部分|节)?$',suffix,re.I)
                return day,seconds,'音频录制标记 '+key,int(number[1]) if number else None
    day,seconds,end=date_from_text(path.stem)
    suffix=path.stem[end:] if end else path.stem
    sequence=re.search(r'(?:第|分段|part|[_\- ])(\d{1,3})(?:段|部分|节)?$',suffix,re.I)
    return day,seconds,('文件名' if day else '未识别'), int(sequence[1]) if sequence else None

def retry(action, label):
    for attempt in range(3):
        try: return action()
        except (Exception,) as exc:
            logging.warning('%s：第 %s/3 次失败：%s',label,attempt+1,exc)
            if attempt==2: raise

def inspect_recordings(paths,ask=input,course=None,notify=None,stop_event=None):
    paths=list(paths);started=time.perf_counter()
    entries=[]
    for file_index,source in enumerate(paths,1):
        def report(stage,fraction=None,position=None,total=None):
            if stop_event is not None and stop_event.is_set():raise JobCancelled()
            if notify:notify({'type':'read_progress','stage':stage,'file':Path(source).name,
                'index':file_index,'count':len(paths),'fraction':fraction,
                'position':position,'total':total,'elapsed':time.perf_counter()-started})
        try:
            path,digest=copy_audio(source,course,progress=lambda stage,fraction:report(stage,.25*fraction),stop_event=stop_event)
        except Exception as exc:
            logging.error('复制失败，不转写该文件：%s；%s',source,exc)
            report('复制失败，继续检查其余文件',1);continue
        info={}; error=None; schedule=[]
        try:
            report('读取音轨信息',.25)
            info=retry(lambda:probe(path),'音轨读取 '+path.name)
            def decoded(position):
                total=info.get('container_duration_seconds')
                fraction=.25+.75*min(1,position/total) if total else None
                report('解码检查音轨',fraction,position,total)
            def scan():
                return [{'start':offset,'end':offset+len(a)/16000}
                        for offset,a in chunks(path,CONFIG['chunk_seconds'],progress=decoded,stop_event=stop_event)]
            schedule=retry(scan,'音频解码 '+path.name)
            if not schedule: raise ValueError('音轨为空')
            duration=schedule[-1]['end']
        except Exception as exc:
            error=str(exc); duration=info.get('container_duration_seconds')
            if not duration:
                print(path.name,'无法读取录音时长；请输入手机显示的总时长，以便标注缺失位置。')
                answer=ask('录音时长（分钟:秒，取消请输入 q）：').strip()
                if answer.lower()=='q': raise ValueError('已取消')
                fields=[int(x) for x in answer.split(':')]
                if len(fields)!=2 or not 0<=fields[1]<60: raise ValueError('时长格式错误')
                duration=fields[0]*60+fields[1]
        date_info=recording_date(path,info.get('metadata',{}))
        day,clock,origin=date_info[:3]
        sequence=date_info[3] if len(date_info)>3 else None
        entries.append({'path':str(path),'original_name':Path(source).name,'sha256':digest,'date':day,
            'clock':clock,'sequence':sequence,'date_source':origin,'duration':duration,
            'schedule':schedule,'decode_error':error})
        report('文件检查完成',1,duration,duration)
    if not entries: raise ValueError('没有能够安全复制的录音')
    return entries


def prepare(paths,ask=input,course=None,notify=None,stop_event=None):
    entries=inspect_recordings(paths,ask,course,notify,stop_event)
    dates={e['date'] for e in entries if e['date']}
    if len(dates)>1: raise ValueError('录音包含多个不同日期，请重新选择同一上课日期的录音')
    if dates: day=next(iter(dates))
    else:
        value=ask('请输入本次上课日期 YYYY-MM-DD（可选，留空使用随机数字编号）：').strip()
        day=datetime.strptime(value,'%Y-%m-%d').strftime('%Y-%m-%d') if value else None
    return organize_recordings(entries,day,ask,course)


def organize_recordings(entries,day,ask,course):
    if len(entries)>1:
        if all(e['clock'] is not None for e in entries) and len({e['clock'] for e in entries})==len(entries):
            entries.sort(key=lambda e:e['clock'])
        elif all(e['sequence'] is not None for e in entries) and len({e['sequence'] for e in entries})==len(entries):
            entries.sort(key=lambda e:e['sequence'])
        else:
            print('无法可靠判断顺序：')
            for i,e in enumerate(entries,1): print(i,e['original_name'])
            listing='\n'.join(f"{i}. {e['original_name']}" for i,e in enumerate(entries,1))
            numbers=[int(x)-1 for x in ask(listing+'\n请按顺序输入编号，用空格分隔：').split()]
            if sorted(numbers)!=list(range(len(entries))): raise ValueError('必须包含每个编号且不能重复')
            entries=[entries[i] for i in numbers]
    seen=set()
    for entry in entries:
        if entry['sha256'] in seen: raise ValueError('同批录音中含相同音频，请只选择一次')
        seen.add(entry['sha256']);entry['date']=day
    if day is None: day=random_number(course,entries)
    return entries,day


def prepare_batch(paths,ask=input,course=None,notify=None,stop_event=None):
    """Keep recognized dates; undated recordings may each use their own number."""
    entries=inspect_recordings(paths,ask,course,notify,stop_event)
    hashes=[e['sha256'] for e in entries]
    if len(set(hashes))!=len(hashes):raise ValueError('同批录音中含相同音频，请只选择一次')
    if any(not e['date'] for e in entries):
        value=ask('部分录音未识别到上课日期。请输入 YYYY-MM-DD（可选，留空使用随机数字编号）：').strip()
        manual=datetime.strptime(value,'%Y-%m-%d').strftime('%Y-%m-%d') if value else None
        if manual:
            for entry in entries:
                if not entry['date']:entry['date']=manual
    groups={}
    for index,entry in enumerate(entries):
        key=entry['date'] or ('undated',index)
        groups.setdefault(key,[]).append(entry)
    jobs=[];numbers=set()
    for group in groups.values():
        organized,label=organize_recordings(group,group[0]['date'],ask,course)
        if label.isdecimal():
            while label in numbers:label=random_number(course,organized)
            numbers.add(label)
        jobs.append({'entries':organized,'day':label})
    return jobs


def run_batch(course,jobs,get_model,notify=None,stop_event=None):
    """Complete all date/number groups before the GUI opens the output folder."""
    results=[];outputs=[];successful=[];failed=[];skipped=[];errors=[]
    count=sum(len(job['entries']) for job in jobs)
    total=sum(e['duration'] for job in jobs for e in job['entries'])
    completed=0;offset=0;elapsed=0
    for job in jobs:
        if stop_event is not None and stop_event.is_set():raise JobCancelled()
        def forward(event):
            if event['type']=='progress':event={**event,'index':event['index']+offset,'count':count}
            if notify:notify(event)
        try:
            result=run_job(course,job['day'],job['entries'],get_model,notify=forward,stop_event=stop_event)
        except Exception as exc:
            names=[e['original_name'] for e in job['entries']]
            failed.extend(names);errors.append('、'.join(names)+'：'+str(exc))
            results.append({'complete':False,'skipped':False})
        else:
            results.append(result);outputs.append(result['output'])
            successful.extend(result.get('successful_recordings',[]))
            failed.extend(result.get('failed_recordings',[]))
            if result.get('skipped'):skipped.extend(e['original_name'] for e in job['entries'])
        offset+=len(job['entries']);completed+=1
        elapsed+=sum(e['duration'] for e in job['entries'])
        if notify:notify({'type':'batch_job_done','completed':completed,'count':len(jobs),
                          'position':elapsed,'total':total})
    folder=course_folder(course)/'课堂转写'
    return {'complete':all(r['complete'] for r in results),'skipped':all(r.get('skipped') for r in results),
            'output':str(folder),'outputs':list(dict.fromkeys(outputs)),
            'successful_recordings':successful,'failed_recordings':failed,'skipped_recordings':skipped,
            'failed_chunks':sum(r.get('failed_chunks',0) for r in results),
            'failed_files':len(failed),'errors':errors}

def config_id():
    return hashlib.sha256(json.dumps(CONFIG,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def read_meta(path):
    try:
        with path.open('r',encoding='utf-8-sig') as source: line=source.readline()
        if line.startswith('<!-- faster-whisper:') and line.rstrip().endswith('-->'):
            return json.loads(line[len('<!-- faster-whisper:'):].rstrip()[:-3].strip())
    except (OSError,ValueError): pass
    return None

def completed_recordings(course):
    found={}
    for path in (course_folder(course)/'课堂转写').glob('*.md'):
        meta=read_meta(path)
        if meta and meta.get('complete') and meta.get('course_id')==course['id'] and meta.get('config_id')==config_id():
            for entry in meta['files']: found[entry['sha256']]=path
    return found

def random_number(course,entries):
    """Reuse a saved job's number so dateless retries keep their checkpoints."""
    reserved=set()
    hashes=[e['sha256'] for e in entries]
    paths=list(CHECK.glob('*.json'))
    if course: paths.extend(set(completed_recordings(course).values()))
    for path in paths:
        try:
            state=read_meta(path) if path.suffix=='.md' else json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError): continue
        if not state: continue
        number=state.get('naming_id','')
        if not re.fullmatch(r'\d{10}',number): continue
        reserved.add(number)
        if (course and state.get('course_id')==course['id'] and state.get('config_id')==config_id()
            and state.get('date') is None and [e['sha256'] for e in state['files']]==hashes):
            return number
    for _ in range(100):
        number=str(secrets.randbelow(9000000000)+1000000000)
        if number in reserved: continue
        if course:
            prefix=f"{course['name']}_{number}"
            if any(p.name.startswith(prefix) for p in RAW.iterdir()): continue
            folder=course_folder(course)/'课堂转写'
            if folder.exists() and any(p.name.startswith(prefix) for p in folder.iterdir()): continue
        return number
    raise RuntimeError('未能生成可用的随机编号，请重试。')


def job_key(course,day,entries):
    payload=[course['id'],day,config_id(),[e['sha256'] for e in entries]]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()[:24]

def rename_plan(course,day,entries):
    for i,entry in enumerate(entries,1):
        suffix=Path(entry['path']).suffix.lower()
        middle=f'_{i:02d}' if len(entries)>1 else ''
        entry['archived']=f"{course['name']}_{day}{middle}{suffix}"

def locate(entry):
    if Path(entry['archived']).name!=entry['archived']: raise ValueError('非法归档名称')
    for path in (Path(entry['path']),RAW/entry['archived']):
        if path.resolve().parent!=RAW.resolve(): raise ValueError('仅操作原始录音目录中的副本')
        if path.is_file() and file_hash(path)==entry['sha256']: return path
    raise FileNotFoundError('原始录音副本缺失或发生变化：'+entry['original_name'])

def check_targets(entries):
    for entry in entries:
        source=locate(entry);target=RAW/entry['archived']
        if target.exists() and target!=source:
            raise FileExistsError('归档文件名冲突，禁止覆盖：'+str(target))

def render_md(state,complete):
    files=state['files']
    metadata={'schema':1,'job':state['key'],'course_id':state['course_id'],'date':state['date'],
              'naming_id':state.get('naming_id',state['date']),
              'config_id':state['config_id'],'complete':complete,
              'text_format':2,
              'files':[{k:e[k] for k in ('sha256','original_name','archived','duration')} for e in files]}
    parts=['<!-- faster-whisper:'+json.dumps(metadata,ensure_ascii=False,separators=(',',':'))+' -->\n',
           '# 课堂录音转写\n\n',f"- 课程名称：{state['course_name']}\n- 上课日期：{state['date'] or '未填写'}\n",
           (f"- 随机编号：{state['naming_id']}\n" if not state['date'] else ''),
           '- 原始录音文件名：'+'；'.join(e['original_name'] for e in files)+'\n',
           f"- 录音总时长：{stamp(sum(e['duration'] for e in files))}\n",
           f"- 识别模型及配置：{CONFIG['model_name']}；{CONFIG['device']} {CONFIG['compute_type']}；{CONFIG['cpu_threads']}线程；zh；beam={CONFIG['beam_size']}；VAD启用\n\n"]
    offset=0
    for number,entry in enumerate(files,1):
        parts.append(f"## 录音 {number}：{entry['original_name']}\n\n来源归档：{entry['archived']}；累计起点 {stamp(offset)}\n\n")
        chunks_by_index=entry.get('done',{})
        events=[]
        if entry.get('decode_error'):
            events.append({'start':0,'end':entry['duration'],'text':'[待核对] 此录音解码失败，整段缺失。','missing':True})
        for index,interval in enumerate(entry['schedule']):
            record=chunks_by_index.get(str(index))
            if record and record['status']=='success': events.extend(record['segments'])
            else: events.append({'start':interval['start'],'end':interval['end'],
                'text':'[待核对] 本时间段识别失败，内容缺失。','missing':True})
        group=[]
        def flush():
            if group:
                parts.append(f"### {stamp(offset+group[0]['start'])}\n\n"+''.join(simplified(s['text']) for s in group)+'\n\n')
                group.clear()
        for event in events:
            if event.get('missing'):
                flush();parts.append(f"### {stamp(offset+event['start'])} - {stamp(offset+event['end'])}\n\n{event['text']}\n\n")
            elif event.get('needs_review'):
                flush();parts.append(f"### {stamp(offset+event['start'])} - {stamp(offset+event['end'])}\n\n"
                    +simplified(event['text'])+'【待核对】\n\n')
            elif event['text']=='[待核对]':
                flush();parts.append(f"### {stamp(offset+event['start'])} - {stamp(offset+event['end'])}\n\n"
                    '【待核对：旧版未保存此段识别文字，需要重新识别对应音频。】\n\n')
            else:
                if group and (event['end']-group[0]['start']>CONFIG['paragraph_seconds'] or event['start']-group[-1]['end']>3): flush()
                group.append(event)
        flush();offset+=entry['duration']
    return ''.join(parts)

def publish(state,target,complete,checkpoint):
    content=render_md(state,complete).encode('utf-8');digest=hashlib.sha256(content).hexdigest()
    if target.exists():
        if state.get('published')=={'path':str(target),'sha256':digest} and file_hash(target)==digest: return target
        if complete: raise FileExistsError('同名 Markdown 已存在且内容不同，禁止覆盖：'+str(target))
        target=target.with_name(target.stem+'_'+datetime.now().strftime('%H%M%S')+'_'+uuid.uuid4().hex[:4]+'.md')
    temporary=LOG/(state['key']+'.md.pending')
    # Only this job can own this pending file under the global queue lock.
    with temporary.open('wb') as output:
        output.write(content);output.flush();os.fsync(output.fileno())
    state['published']={'path':str(target),'sha256':digest}
    if not complete: state.setdefault('partial_outputs',[]).append(state['published'].copy())
    save_json(checkpoint,state)
    temporary.rename(target)
    return target

def recognize_audio(audio,offset,end,get_model,on_segment=None,vad_filter=True):
    generator,_=get_model().transcribe(audio,language=CONFIG['language'],task='transcribe',beam_size=CONFIG['beam_size'],
        vad_filter=vad_filter,vad_parameters=CONFIG['vad_parameters'],initial_prompt=CONFIG['initial_prompt'],
        condition_on_previous_text=True,word_timestamps=False)
    segments=[]
    for segment in generator:
        record=recognized_segment(segment,offset,end)
        if record is None:continue
        segments.append(record)
        if on_segment:on_segment(record)
    return segments


def recover_legacy_segments(previous,audio,offset,get_model,stop_event=None):
    """Re-recognize only words discarded by old checkpoints, retaining the rest."""
    recovered=[]
    for segment in previous['segments']:
        if stop_event is not None and stop_event.is_set():raise JobCancelled()
        if segment['text']!='[待核对]':
            recovered.append(segment);continue
        start=max(0,round((segment['start']-offset)*16000))
        stop=min(len(audio),round((segment['end']-offset)*16000))
        if stop<=start:
            recovered.append(segment);continue
        restored=recognize_audio(audio[start:stop],offset+start/16000,offset+stop/16000,get_model)
        for record in restored:
            record['needs_review']=True
            record['review_reason']='此段为旧版缺失文字的补识别结果，已保留识别文字。'
        recovered.extend(restored or [segment])
    return {**previous,'segments':recovered}


def run_job(course,day,entries,get_model,notify=None,stop_event=None):
    def report(kind,**data):
        if notify: notify({'type':kind,**data})
    def check_stop():
        if stop_event is not None and stop_event.is_set():
            raise JobCancelled('已在安全分段边界停止；检查点已保留。')
    key=job_key(course,day,entries);checkpoint=CHECK/(key+'.json');log_path=LOG/(key+'.log')
    target=course_folder(course)/'课堂转写'/f"{course['name']}_{day}.md"
    state=json.loads(checkpoint.read_text(encoding='utf-8')) if checkpoint.exists() else None
    if state and (state.get('key')!=key or state.get('course_id')!=course['id'] or state.get('config_id')!=config_id()):
        raise ValueError('检查点与当前任务不匹配，已停止')
    known=completed_recordings(course)
    if not state and all(e['sha256'] in known for e in entries):
        report('skipped',files=[e['original_name'] for e in entries])
        print('相同录音及配置已成功转写，自动跳过。');return {'complete':True,'skipped':True,'output':str(known[entries[0]['sha256']])}
    if target.exists() and not (state and state.get('published',{}).get('path')==str(target) and file_hash(target)==state['published']['sha256']):
        raise FileExistsError('同名 MD 已存在，禁止覆盖：'+str(target))
    rename_plan(course,day,entries)
    if not state:
        state={'key':key,'course_id':course['id'],'course_name':course['name'],
               'date':None if day.isdecimal() else day,'naming_id':day,'config_id':config_id(),
               'files':[{**e,'done':{}} for e in entries],'partial_outputs':[]}
    else:
        state['course_name']=course['name']
        for old,fresh in zip(state['files'],entries):
            if old.get('decode_error') and not fresh.get('decode_error'):
                old.update({k:fresh[k] for k in ('duration','schedule','decode_error')})
    check_targets(state['files'])
    save_json(checkpoint,state)
    handler=logging.FileHandler(log_path,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logging.getLogger().addHandler(handler)
    success=False
    try:
        for file_index,entry in enumerate(state['files']):
            check_stop()
            path=locate(entry)
            report('phase',stage='处理录音',file=entry['original_name'])
            if entry.get('decode_error'):
                report('file_failed',file=entry['original_name'],error=entry['decode_error'])
                logging.error('录音缺失：%s；%s',entry['original_name'],entry['decode_error']);continue
            restored=max((v['end'] for v in entry['done'].values() if v['status']=='success'),default=0)
            with Progress(path,entry['duration'],file_index+1,len(entries),restored,notify) as progress, contextlib.closing(chunks(path,CONFIG['chunk_seconds'])) as iterator:
                for index in range(len(entry['schedule'])):
                    check_stop()
                    try:
                        offset,audio=next(iterator)
                    except Exception as exc:
                        updated=json.loads(json.dumps(state,ensure_ascii=False))
                        for remaining in range(index,len(entry['schedule'])):
                            if entry['done'].get(str(remaining),{}).get('status')=='success': continue
                            interval=entry['schedule'][remaining]
                            updated['files'][file_index]['done'][str(remaining)]={
                                'status':'failed','start':interval['start'],'end':interval['end'],'segments':[],'error':str(exc)}
                        save_json(checkpoint,updated);state=updated
                        logging.exception('本录音后续解码失败，标记缺失并继续下一文件');break
                    interval=entry['schedule'][index];end=offset+len(audio)/16000
                    if abs(offset-interval['start'])>1/16000 or abs(end-interval['end'])>1/16000:
                        raise ValueError('解码边界变化，请保留录音并检查')
                    previous=entry['done'].get(str(index))
                    if previous and previous['status']=='success':
                        if any(s['text']=='[待核对]' for s in previous['segments']):
                            report('phase',stage='补识别旧版未保存的文字',file=entry['original_name'])
                            repaired=retry(lambda:recover_legacy_segments(previous,audio,offset,get_model,stop_event),
                                           '补识别旧版缺失文字 '+path.name)
                            updated=json.loads(json.dumps(state,ensure_ascii=False))
                            updated['files'][file_index]['done'][str(index)]=repaired
                            save_json(checkpoint,updated);state=updated;entry=state['files'][file_index]
                        report('checkpoint_reused',file=entry['original_name'],chunk=index+1)
                        logging.info('恢复检查点：文件 %s 第 %s 段，不重复识别',file_index+1,index+1);continue
                    progress.chunk_index=f"{index+1}/{len(entry['schedule'])}";progress.position=offset
                    def infer():
                        def shown(record):
                            progress.position=record['end']
                            progress.emit()
                        return recognize_audio(audio,offset,end,get_model,on_segment=shown)
                    try:
                        segments=retry(infer,f'{path.name} 第{index+1}段')
                        result={'status':'success','start':offset,'end':end,'segments':segments}
                    except Exception as exc:
                        report('chunk_failed',file=entry['original_name'],chunk=index+1,error=str(exc))
                        result={'status':'failed','start':offset,'end':end,'segments':[],'error':str(exc)}
                        logging.exception('该分段失败，继续后续分段')
                    # Atomic checkpoint: never save segments without the matching completed boundary.
                    updated=json.loads(json.dumps(state,ensure_ascii=False))
                    updated['files'][file_index]['done'][str(index)]=result
                    save_json(checkpoint,updated);state=updated;entry=state['files'][file_index]
                    report('checkpoint_saved',file=entry['original_name'],chunk=index+1,status=result['status'])
                    progress.position=end;progress.show()
        check_stop()
        complete=all(not e.get('decode_error') and len(e['done'])==len(e['schedule']) and
                     all(v['status']=='success' for v in e['done'].values()) for e in state['files'])
        if not complete:
            target=target.with_name(target.stem+'_部分转写.md')
        check_targets(state['files'])
        for entry in state['files']: locate(entry)
        output=publish(state,target,complete,checkpoint)
        if complete:
            report('phase',stage='归档录音并清理临时记录')
            for entry in state['files']:
                source=locate(entry);dest=RAW/entry['archived']
                if source!=dest: source.rename(dest)
            # Partial results are explicitly temporary and deleted only if still byte-for-byte ours.
            for partial in state['partial_outputs']:
                path=Path(partial['path'])
                meta=read_meta(path) if path.is_file() else None
                if (path.parent==target.parent and meta and meta.get('job')==key and not meta.get('complete')
                    and file_hash(path)==partial['sha256']): path.unlink()
            success=True
        else:
            save_json(LOG/(key+'.errors.json'),{'job':key,'missing':[
                {'source':e['original_name'],'decode_error':e.get('decode_error'),
                 'chunks':[v for v in e['done'].values() if v['status']=='failed']}
                for e in state['files'] if e.get('decode_error') or any(v['status']=='failed' for v in e['done'].values())]})
        failed_names=[e['original_name'] for e in state['files'] if e.get('decode_error') or any(v['status']=='failed' for v in e['done'].values())]
        return {'complete':complete,'skipped':False,'output':str(output),
                'successful_recordings':[e['original_name'] for e in state['files'] if not e.get('decode_error') and all(v['status']=='success' for v in e['done'].values())],
                'failed_recordings':failed_names,
                'failed_chunks':sum(v['status']=='failed' for e in state['files'] for v in e['done'].values()),
                'failed_files':sum(bool(e.get('decode_error')) for e in state['files'])}
    except BaseException as exc:
        logging.exception('任务中断或失败，检查点已保留')
        save_json(LOG/(key+'.errors.json'),{'job':key,'error':str(exc) or type(exc).__name__,'traceback':traceback.format_exc()})
        raise
    finally:
        logging.getLogger().removeHandler(handler);handler.close()
        if success:
            for path in (checkpoint,log_path,LOG/(key+'.errors.json'),LOG/(key+'.md.pending'),INDEX/(key+'.json'),
                         *CHECK.glob(key+'.json.*.tmp'),*LOG.glob(key+'.*.tmp')):
                if path.exists(): path.unlink()


CONFIG=product.runtime_config(_settings)

def acquire_session():
    lock=(INDEX/'运行锁').open('a+b')
    try:
        # Reading byte 0 would itself fail when another Windows process holds the lock.
        if os.fstat(lock.fileno()).st_size==0: lock.write(b'0');lock.flush()
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        lock.close();raise BlockingIOError('另一个转写窗口已在运行，请先完成或退出该窗口。')
    return lock

def release_session(lock):
    lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1);lock.close()
    try: (INDEX/'运行锁').unlink()
    except OSError: pass
