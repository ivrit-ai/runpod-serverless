import dataclasses
import queue
import sys
import threading
import runpod
import ivrit
import logging

_SENTINEL = object()
MAX_BATCH_SIZE = 20

# Global variables to track the currently loaded model
current_model = None

def transcribe(job):
    engine = job['input'].get('engine', 'faster-whisper')
    model_name = job['input'].get('model', None)
    is_streaming = job['input'].get('streaming', False)

    if not engine in ['faster-whisper', 'stable-whisper']:
        yield [{ "type": "error", "data": f"engine should be 'faster-whisper' or 'stable-whisper', but is {engine} instead." }]
        return

    if not model_name:
        yield [{ "type": "error", "data": "Model not provided." }]
        return

    # Get the API key from the job input
    api_key = job['input'].get('api_key', None)

    # Extract transcribe_args from job input
    transcribe_args = job['input'].get('transcribe_args', None)

    # Validate that transcribe_args contains either blob or url
    if not transcribe_args:
        yield [{ "type": "error", "data": "transcribe_args field not provided." }]
        return

    if not ('blob' in transcribe_args or 'url' in transcribe_args):
        yield [{ "type": "error", "data": "transcribe_args must contain either 'blob' or 'url' field." }]
        return

    if 'blob' in transcribe_args and 'url' in transcribe_args:
        yield [{ "type": "error", "data": "transcribe_args must contain only one of 'blob' or 'url', not both." }]
        return

    src_key = 'url' if 'url' in transcribe_args else 'blob'
    src_val = transcribe_args[src_key]
    is_batch = isinstance(src_val, list)

    if is_batch:
        if not is_streaming:
            yield [{ "type": "error", "data": "batch transcription requires streaming=True" }]
            return

        if len(src_val) == 0:
            yield [{ "type": "error", "data": "batch transcription requires at least one source." }]
            return

    shared_args = {k: v for k, v in transcribe_args.items() if k != src_key}
    sources = src_val if is_batch else [src_val]
    core = _transcribe_stream(engine, model_name, src_key, sources, shared_args)

    if is_batch:
        for entry in core:
            yield [entry]
    elif is_streaming:
        for entry in core:
            yield [_strip_index(entry)]
    else:
        result = [_strip_index(entry) for entry in core]
        yield { 'result' : result }

def _strip_index(entry):
    return {k: v for k, v in entry.items() if k != "index"}

def _transcribe_stream(engine, model_name, src_key, sources, shared_args):
    for i, source in enumerate(sources):
        item_args = {**shared_args, src_key: source}
        try:
            for batch_list in transcribe_core(engine, model_name, item_args):
                for entry in batch_list:
                    yield {**entry, "index": i}
        except Exception as e:
            yield { "type": "error", "index": i, "data": str(e) }

def transcribe_core(engine, model_name, transcribe_args):
    print('Transcribing...')

    global current_model

    different_model = (not current_model) or (current_model.engine != engine or current_model.model != model_name)

    if different_model:
        print(f'Loading new model: {engine} with {model_name}')
        current_model = ivrit.load_model(engine=engine, model=model_name, local_files_only=True)
    else:
        print(f'Reusing existing model: {engine} with {model_name}')

    q = queue.Queue()

    def on_progress(event):
        q.put({"type": "progress", "data": event})

    transcribe_args['on_progress'] = on_progress
    diarize = transcribe_args.get('diarize', False)

    def producer():
        try:
            if diarize:
                res = current_model.transcribe(**transcribe_args)
                segs = res['segments']
            else:
                transcribe_args['stream'] = True
                segs = current_model.transcribe(**transcribe_args)
            for s in segs:
                q.put({"type": "segments", "data": [dataclasses.asdict(s)]})
        except Exception as e:
            q.put(e)
        finally:
            q.put(_SENTINEL)

    thread = threading.Thread(target=producer, daemon=True)
    thread.start()

    try:
        while True:
            item = q.get()
            if item is _SENTINEL:
                break
            if isinstance(item, Exception):
                raise item

            batch = [item]
            while len(batch) < MAX_BATCH_SIZE and not q.empty():
                try:
                    more = q.get_nowait()
                    if more is _SENTINEL:
                        yield batch
                        return
                    if isinstance(more, Exception):
                        yield batch
                        raise more
                    batch.append(more)
                except queue.Empty:
                    break
            yield batch
    finally:
        thread.join()

import torch
if not torch.cuda.is_available():
    print("GPU health check failed: CUDA not available", flush=True)
    sys.exit(1)

runpod.serverless.start({"handler": transcribe, "return_aggregate_stream": True})

