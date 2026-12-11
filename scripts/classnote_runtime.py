"""ClassNote's local settings and model/hardware adapter. No network requests."""
from copy import deepcopy
import ctypes
import gc
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
import winreg

VERSION = '1.0.1'
FROZEN = bool(getattr(sys, 'frozen', False))
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RESOURCES = Path(getattr(sys, '_MEIPASS', ROOT))
RELEASE_REPO = 'wzy243702/ClassNote'
STATE = Path(os.environ.get('CLASSNOTE_STATE_DIR') or
             (str(Path(os.environ.get('APPDATA', Path.home())) / 'ClassNote') if FROZEN else str(ROOT / 'config')))
SETTINGS = STATE / 'classnote.json'
WORK = Path(os.environ['CLASSNOTE_WORK_DIR']) if os.environ.get('CLASSNOTE_WORK_DIR') else (
    Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'ClassNote' if FROZEN else ROOT / 'workplace')
DEFAULT_CONFIG = {
    'model_name': '', 'model_path': '', 'device': 'cpu', 'compute_type': 'int8',
    'cpu_threads': 4, 'language': 'zh', 'beam_size': 5, 'chunk_seconds': 300,
    'paragraph_seconds': 75, 'vad_parameters': {'min_silence_duration_ms': 700, 'speech_pad_ms': 400},
    'initial_prompt': '以下是中文大学课堂录音。可能涉及专业术语、法律条文编号、数字、日期、章节名称、考试题型和重点提示。仅转写实际听到的内容，保留重复和原话，不补充未出现的内容。',
}
MODEL_SOURCES = {
    'large-v3-turbo': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo',
    'medium': 'https://huggingface.co/Systran/faster-whisper-medium',
    'small': 'https://huggingface.co/Systran/faster-whisper-small',
}


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def documents_dir():
    # SHGetFolderPath respects the user's relocated Windows Documents folder.
    buffer = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
        return Path(buffer.value)
    return Path.home() / 'Documents'


def load_settings():
    if SETTINGS.exists():
        data = json.loads(SETTINGS.read_text(encoding='utf-8-sig'))
        if data.get('schema') != 1:
            raise ValueError('配置版本不兼容；原配置已保留，请联系维护者。')
        return data
    return {'schema': 1, 'setup_complete': False, 'data_root': str(documents_dir() / 'ClassNoteData'),
            'model_home': str(Path.home() / 'ClassNoteModels'), 'models': [], 'active_model': None,
            'preset': '平衡模式', 'advanced': False, 'runtime': deepcopy(DEFAULT_CONFIG)}


def check_release():
    """Called only by the user's update button. No local data is sent."""
    import urllib.error
    import urllib.request
    request = urllib.request.Request('https://api.github.com/repos/'+RELEASE_REPO+'/releases/latest',
                                     headers={'Accept':'application/vnd.github+json','User-Agent':'ClassNote/'+VERSION})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            raw=response.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            raise ValueError('更新说明过大，请直接查看 GitHub Releases。')
        data=json.loads(raw)
        return {'tag':str(data.get('tag_name','未知版本')), 'notes':str(data.get('body') or '暂无更新说明')[:12000],
                'url':'https://github.com/'+RELEASE_REPO+'/releases/latest'}
    except urllib.error.HTTPError as exc:
        if exc.code==404:return None
        raise


def runtime_config(settings):
    cfg = deepcopy(DEFAULT_CONFIG)
    cfg.update(settings['runtime'])
    model = next((m for m in settings['models'] if m['id'] == settings.get('active_model')), None)
    if model:
        cfg.update(model_name=model['name'], model_path=model['path'])
    else:
        cfg.update(model_name='', model_path='')
    cfg['language'] = 'zh'
    return cfg


def data_paths(settings):
    data = Path(settings['data_root']).expanduser().resolve() / 'CourseAudio'
    system = data / '系统数据'
    return {'DATA': data, 'RAW': data / '原始录音', 'SYSTEM': system,
            'CHECK': system / '断点续传', 'INDEX': system / '去重记录',
            'LOG': system / '运行日志', 'COURSES': system / '课程列表.json'}


def readable_size(size):
    return f'{size / 1024**3:.2f} GB' if size >= 1024**3 else f'{size / 1024**2:.1f} MB'


def inspect_model(folder, name=None):
    path = Path(folder).expanduser().resolve(strict=True)
    if not path.is_dir():
        raise ValueError('请选择完整的 Faster-Whisper / CTranslate2 模型文件夹。')
    for filename in ('model.bin', 'config.json', 'tokenizer.json', 'preprocessor_config.json', 'vocabulary.json'):
        file = path / filename
        if not file.is_file() or file.stat().st_size == 0:
            raise ValueError('模型缺少或文件为空：' + filename + '\n请下载完整目录；不能导入 PyTorch 权重或单独的 model.bin。')
        if filename == 'model.bin':
            with file.open('rb') as stream:
                if b'git-lfs.github.com/spec' in stream.read(200):
                    raise ValueError('model.bin 是 Git LFS 指针；请下载实际模型权重。')
    cfg = json.loads((path / 'config.json').read_text(encoding='utf-8'))
    if not all(key in cfg for key in ('lang_ids', 'suppress_ids', 'suppress_ids_begin')):
        raise ValueError('模型 config.json 不是兼容的 CTranslate2 Whisper 配置。')
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(path / 'tokenizer.json'))
    if tokenizer.token_to_id('<|zh|>') not in cfg['lang_ids']:
        raise ValueError('该模型不包含中文识别能力。请勿导入 .en 英语专用模型。')
    pre = json.loads((path / 'preprocessor_config.json').read_text(encoding='utf-8'))
    if pre.get('sampling_rate', 16000) != 16000 or pre.get('feature_size', 80) not in (80, 128):
        raise ValueError('不支持此模型的音频特征配置。')
    vocab = json.loads((path / 'vocabulary.json').read_text(encoding='utf-8'))
    if not isinstance(vocab, (dict, list)) or not vocab:
        raise ValueError('vocabulary.json 无效。')
    import ctranslate2
    if not ctranslate2.contains_model(str(path)):
        raise ValueError('CTranslate2 未识别出有效模型。')
    size = sum(f.stat().st_size for f in path.rglob('*') if f.is_file())
    return {'id': uuid.uuid4().hex, 'name': name or path.name, 'path': str(path),
            'bytes': size, 'validation': '文件检查通过，待推理测试', 'benchmarks': []}


def register_model(settings, model):
    if any(Path(m['path']).resolve() == Path(model['path']).resolve() for m in settings['models']):
        raise ValueError('这个模型目录已经导入。')
    settings['models'].append(model)
    if not settings.get('active_model'):
        settings['active_model'] = model['id']


def delete_model_files(model, settings):
    """Called only after two explicit UI confirmations; registry removal is separate."""
    path = Path(model['path']).resolve(strict=True)
    protected = [Path(settings['data_root']).resolve(), ROOT.resolve(), STATE.resolve()]
    # Existing models within the deployment tree can be unregistered but not erased here.
    if (path == Path(path.anchor) or path == Path.home().resolve() or path in Path.home().resolve().parents
            or any(path == p or path in p.parents or p in path.parents for p in protected)):
        raise ValueError('此目录与程序、资料或用户主目录重叠。只能移出列表；请自行管理本地文件。')
    for other in settings['models']:
        other_path = Path(other['path']).resolve()
        if other['id'] != model['id'] and (path == other_path or path in other_path.parents or other_path in path.parents):
            raise ValueError('此目录与其他已导入模型重叠，禁止删除。')
    if path.is_symlink() or any(f.is_symlink() or f.is_junction() for f in [path, *path.rglob('*')]):
        raise ValueError('模型目录包含链接或目录联接，禁止自动删除。')
    inspect_model(path)
    shutil.rmtree(path)


def _nvidia_query(fields):
    executable = shutil.which('nvidia-smi')
    if not executable:
        return []
    result = subprocess.run([executable, '--query-gpu=' + fields, '--format=csv,noheader,nounits'],
                            capture_output=True, text=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        return []
    return [line.strip().split(', ') for line in result.stdout.splitlines() if line.strip()]


def hardware(data_root):
    import psutil
    import ctranslate2
    cpu = '未知 CPU'
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            cpu = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
    except OSError:
        pass
    target = Path(data_root).resolve()
    while not target.exists() and target != target.parent:
        target = target.parent
    memory = psutil.virtual_memory()
    result = {'cpu': cpu, 'physical_cores': psutil.cpu_count(logical=False) or 1,
              'logical_cores': os.cpu_count() or 1, 'ram_bytes': memory.total,
              'available_ram_bytes': memory.available, 'free_disk_bytes': shutil.disk_usage(target).free,
              'ctranslate2': ctranslate2.__version__, 'gpus': [], 'cuda_ready': False,
              'gpu_status': '未检测到兼容 NVIDIA 环境；使用 CPU INT8。', 'cuda_types': []}
    try:
        result['gpus'] = _nvidia_query('name,memory.total,driver_version')
        if ctranslate2.get_cuda_device_count() and result['gpus']:
            result['cuda_types'] = sorted(ctranslate2.get_supported_compute_types('cuda'))
            # Check the actual linked runtime major versions, not just an installed toolkit label.
            cublas = ctypes.WinDLL('cublas64_12.dll')
            cudnn = ctypes.WinDLL('cudnn64_9.dll')
            cudnn.cudnnGetVersion.restype = ctypes.c_size_t
            result['cudnn_version'] = int(cudnn.cudnnGetVersion())
            if result['cudnn_version'] < 90000:
                raise ValueError('cuDNN 版本不兼容')
            result['cuda_ready'] = 'float16' in result['cuda_types']
            result['gpu_status'] = '驱动可枚举设备，cuBLAS 12 / cuDNN 9 已加载；需性能测试通过后启用 GPU。'
    except Exception as exc:
        result['gpu_status'] = 'GPU 运行库检查未通过，保留 CPU：' + str(exc)
    return result


def recommend(settings, machine, preset='平衡模式'):
    if not settings['models']:
        raise ValueError('请先导入一个本地模型。')
    models = settings['models']
    # Memory heuristics are deliberately conservative, and remain subject to local benchmarking.
    budget = machine['available_ram_bytes'] * 0.60
    eligible = [m for m in models if m['bytes'] * 2.5 < budget] or [min(models, key=lambda m: m['bytes'])]
    if preset == '速度优先':
        chosen = min(eligible, key=lambda m: m['bytes'])
    elif preset == '准确率优先':
        chosen = max(eligible, key=lambda m: m['bytes'])
    else:
        chosen = next((m for m in eligible if m['id'] == settings.get('active_model')), eligible[0])
    return {'active_model': chosen['id'], 'device': 'cpu', 'compute_type': 'int8',
            'cpu_threads': min(8, machine['physical_cores']), 'beam_size': 1 if preset == '速度优先' else 5,
            'reason': '按可用内存估算模型容量；CPU INT8 为通用方案。速度优先使用 beam=1，其余保留 beam=5。实际适用性请以短音频测试为准。'}


def validate_runtime(cfg, machine):
    if not 1 <= int(cfg['cpu_threads']) <= machine['logical_cores']:
        raise ValueError('线程数应在 1 到逻辑核心数之间。')
    if cfg['device'] not in ('cpu', 'cuda'):
        raise ValueError('请选择 CPU 或 NVIDIA GPU。')
    if cfg['device'] == 'cuda' and not machine['cuda_ready']:
        raise ValueError('NVIDIA 环境未通过兼容检查，请使用 CPU INT8。')
    import ctranslate2
    types = ctranslate2.get_supported_compute_types(cfg['device'])
    if cfg['compute_type'] not in types:
        raise ValueError('该硬件不支持所选计算精度。')
    if cfg['beam_size'] not in (1, 5):
        raise ValueError('第一版仅验证 beam=1 和 beam=5。')


def benchmark(cfg, audio_path, stop, notify=lambda text: None):
    """Load + real inference on up to 30 seconds. Audio and recognized text are never saved."""
    from faster_whisper import WhisperModel
    import psutil
    import numpy as np
    process = psutil.Process()
    peaks = {'rss_bytes': process.memory_info().rss, 'gpu_used_mb': None}
    finished = threading.Event()
    def sample():
        while not finished.wait(.25):
            peaks['rss_bytes'] = max(peaks['rss_bytes'], process.memory_info().rss)
    watcher = threading.Thread(target=sample, daemon=True)
    watcher.start()
    model = None
    try:
        notify('解码短测试音频（最多 30 秒）')
        # Stream a bounded prefix rather than decoding an entire classroom recording.
        import av
        pieces = []
        count = 0
        with av.open(str(audio_path)) as container:
            resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    values = converted.to_ndarray().reshape(-1)[:max(0, 480000-count)]
                    pieces.append(values.astype(np.float32) / 32768.0)
                    count += len(values)
                if count >= 480000:
                    break
            if count < 480000:
                for converted in resampler.resample(None):
                    values = converted.to_ndarray().reshape(-1)[:480000-count]
                    pieces.append(values.astype(np.float32) / 32768.0)
                    count += len(values)
        audio = np.concatenate(pieces) if pieces else np.array([], dtype=np.float32)
        if len(audio) < 16000:
            raise ValueError('请使用至少 1 秒、包含中文语音的音频。')
        if stop.is_set():
            raise InterruptedError('已取消性能测试')
        notify('离线加载 ' + cfg['model_name'])
        started = time.perf_counter()
        model = WhisperModel(cfg['model_path'], device=cfg['device'], compute_type=cfg['compute_type'],
                             cpu_threads=cfg['cpu_threads'], num_workers=1, local_files_only=True)
        loaded = time.perf_counter()
        notify('实际推理测试中，请稍候')
        segments, _ = model.transcribe(audio, language='zh', beam_size=cfg['beam_size'], vad_filter=True,
                                       vad_parameters=cfg['vad_parameters'], initial_prompt=cfg['initial_prompt'])
        segment_count = 0
        for segment in segments:
            if stop.is_set():
                raise InterruptedError('已取消性能测试')
            segment_count += bool(segment.text.strip())
            peaks['rss_bytes'] = max(peaks['rss_bytes'], process.memory_info().rss)
            if cfg['device'] == 'cuda':
                try:
                    rows = _nvidia_query('memory.used')
                    if rows:
                        value = float(rows[0][0])
                        peaks['gpu_used_mb'] = max(peaks['gpu_used_mb'] or 0, value)
                except Exception:
                    pass
        if not segment_count:
            raise ValueError('模型已加载，但测试音频未识别出语音；请换用清晰中文语音重新测试。')
        elapsed = time.perf_counter() - loaded
        return {'tested_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'device': cfg['device'],
                'compute_type': cfg['compute_type'], 'cpu_threads': cfg['cpu_threads'], 'beam_size': cfg['beam_size'],
                'load_seconds': loaded-started, 'inference_seconds': elapsed, 'audio_seconds': len(audio)/16000,
                'realtime_factor': elapsed/(len(audio)/16000), 'segments': segment_count, **peaks}
    finally:
        finished.set()
        watcher.join()
        del model
        gc.collect()
