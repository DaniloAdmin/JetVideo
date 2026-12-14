from pathlib import Path
from threading import Event

import pytest

import subtitles as s


def test_cuda_runtime_is_separate_and_optional(tmp_path):
    cpu = tmp_path / 'whisper' / 'whisper-cli.exe'
    gpu = tmp_path / 'whisper-cuda' / 'Release'
    gpu.mkdir(parents=True)
    for dll in ('whisper-cli.exe', 'whisper.dll', 'ggml.dll', 'ggml-base.dll', 'ggml-cuda.dll',
                'cublas64_12.dll', 'cublasLt64_12.dll', 'cudart64_12.dll'):
        (gpu / dll).touch()
    assert s.cuda_whisper(cpu) is None
    (gpu / 'ggml-cpu-x64.dll').touch()
    assert s.cuda_whisper(cpu) == gpu / 'whisper-cli.exe'


@pytest.mark.parametrize('vad', [None, Path(s.VAD_MODEL_NAME)])
def test_only_gpu_flag_changes_and_silently_using_cpu_is_detected(tmp_path, monkeypatch, vad):
    calls = []
    def run(args, directory, cancel, progress):
        calls.append(args)
        (directory / 'captions.json').write_text('{"result":{"language":"ru"},"transcription":[]}')
        (directory / 'process.log').write_bytes(
            b'whisper_model_load: CUDA0 total size = 3094 MB\nwhisper_backend_init_gpu: no GPU found\n'
            if len(calls) == 2 else b'whisper_model_load: CPU total size = 3094 MB\n')
        return True
    monkeypatch.setattr(s, '_wait_process', run)
    args = (tmp_path, 'whisper', s.LARGE_MODEL_NAME, 'auto', Event(), vad, None)
    assert s._recognize_audio(*args) == s._recognize_audio(*args, cuda=True)
    assert '-ng' in calls[0] and [a for a in calls[0] if a != '-ng'] == calls[1]
    with pytest.raises(RuntimeError):
        s._recognize_audio(*args, cuda=True)


def test_auto_retries_current_window_and_keeps_progress(monkeypatch, tmp_path):
    checkpoint = tmp_path / 'checkpoint.json'
    args = [tmp_path / name for name in ('ffmpeg', 'video', 'cpu', 'model')]
    for file in args:
        file.touch()
    calls, windows, devices = [], [], []
    cancel = Event()
    monkeypatch.setattr(s, '_TRANSCRIPTION_CHUNK_MS', 10_000)
    monkeypatch.setattr(s, 'cuda_whisper', lambda _: 'gpu')
    def extract(ffmpeg, source, directory, stop, start, end):
        windows.append(start)
        return end - start
    def recognize(directory, exe, *args, cuda=False):
        calls.append((exe, cuda))
        if cuda and len(windows) == 2:
            raise RuntimeError('out of memory')
        return [s.Cue(5000, 5500, 'Тест.')], 'ru'
    def progress(status):
        if len(devices) == 2:
            cancel.set()
    monkeypatch.setattr(s, '_extract_transcription_audio', extract)
    monkeypatch.setattr(s, '_recognize_audio', recognize)
    def run(notify):
        return s.transcribe(*args, 'ru', cancel, notify, duration=30, device='auto',
                            checkpoint=checkpoint, on_device=devices.append)
    assert run(progress) is None
    assert calls == [('gpu', True), ('gpu', True), (args[2], False)]
    assert devices == ['NVIDIA CUDA', 'CPU']
    cancel.clear()
    assert run(lambda _: None)
    assert len(windows) == 3 and len(calls) == 4
    assert devices[-1] == 'NVIDIA CUDA'


@pytest.mark.parametrize('mode', ['cuda', 'auto'])
def test_strict_error_or_cancellation_never_retries_on_cpu(monkeypatch, mode):
    cancel = Event()
    monkeypatch.setattr(s, 'cuda_whisper', lambda _: 'gpu')
    monkeypatch.setattr(s, '_extract_transcription_audio', lambda *_: 7000)
    def recognize(*args, cuda=False):
        assert cuda
        if mode == 'auto':
            cancel.set()
        raise RuntimeError('no CUDA device')
    monkeypatch.setattr(s, '_recognize_audio', recognize)
    def run():
        return s.transcribe('ffmpeg', 'clip', 'cpu', 'model', 'ru', cancel, lambda _: None, device=mode)
    if mode == 'cuda':
        with pytest.raises(RuntimeError, match='no CUDA device'):
            run()
    else:
        assert run() is None
