"""Run INSPIRE on saved score snapshots and store performances in the private library."""

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import HTTPException

from .omr import expand_pages
from .recording_alignment import note_anchors, read_midi, serialize_alignment
from .recordings import Recording


LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT = Path.home() / 'EPR' / 'PianistTransformer'
V1_CHECKPOINT = Path('training/t5/checkpoint_15284.pt')


def configuration(model='published'):
    checkout = Path(os.environ.get('SCOREVIEWER_INSPIRE_DIR', DEFAULT_PROJECT / 'INSPIRE2')).expanduser()
    local_python = Path.home() / 'anaconda3/bin/python'
    python = os.environ.get('SCOREVIEWER_INSPIRE_PYTHON', str(local_python) if local_python.is_file() else sys.executable)
    if model == 'v1':
        experiment = Path(os.environ.get('SCOREVIEWER_INSPIRE_V1_DIR', checkout / 'results/exp1202_e_test_valid')).expanduser()
        checkpoint = experiment / V1_CHECKPOINT
        device = os.environ.get('SCOREVIEWER_INSPIRE_V1_DEVICE', 'auto')
        available = (checkout / 'src/model/dinr_chord_expression.py').is_file() and (
            checkpoint.is_file() and (experiment / 'metadata.json').is_file())
    else:
        checkpoint = Path(os.environ.get('SCOREVIEWER_INSPIRE_CHECKPOINT',
                                         DEFAULT_PROJECT / 'models/official_redownload_20260711/pianist-transformer-rendering')).expanduser()
        device = os.environ.get('SCOREVIEWER_INSPIRE_DEVICE', 'cpu')
        available = (checkout / 'src/model/generate.py').is_file() and (checkpoint / 'model.safetensors').is_file()
    if available and shutil.which(python):
        return checkout.resolve(), checkpoint.resolve(), python, device
    return None


def render(text, directory, config, model, labels):
    checkout, checkpoint, python, device = config
    kern = expand_pages([text])[0]
    source = directory / 'score.mid'
    output = directory / 'performance.mid'
    notation = directory / 'notation.json'
    converter = ['node', str(ROOT / 'tools/kern-to-midi.mjs')]
    if model == 'v1':
        converter.append(str(notation))
    with source.open('wb') as midi:
        subprocess.run(converter, input=kern.encode(),
                       stdout=midi, stderr=subprocess.PIPE, timeout=60, check=True)
    score = read_midi(source)
    if not score.notes:
        raise ValueError('The score has no playable notes.')
    device_env = {**os.environ, 'PYTHONPATH': str(checkout)}
    device_env.pop('SCOREVIEWER_OMR_AI_KEY', None)
    args = [str(checkpoint), str(source), str(output), device]
    if model == 'v1':
        labels_path = directory / 'labels.json'
        labels_path.write_text(json.dumps(labels), encoding='utf-8')
        renderer = 'inspire_v1.py'
        args += [str(notation), str(labels_path)]
    else:
        renderer = 'inspire_render.py'
    subprocess.run([python, str(ROOT / 'server' / renderer), *args], cwd=checkout, env=device_env,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800, check=True)
    performance = read_midi(output)
    if not performance.notes:
        raise ValueError('INSPIRE produced a MIDI file without playable notes.')
    notes = []
    if [note.pitch for note in score.notes] == [note.pitch for note in performance.notes]:
        notes = [(note.start, index, note.end, note.velocity) for index, note in enumerate(performance.notes)]
        alignment = serialize_alignment('note', score, performance, notes, note_anchors(score.notes, notes))
        (directory / 'alignment.json').write_text(json.dumps(alignment), encoding='utf-8')
    source.unlink()
    if model == 'v1':
        notation.unlink()
        labels_path.unlink()
    return performance.duration


def saved_performances(score):
    if not score.writable:
        return
    saved = [path for path in score.path.parent.glob('performances/*/metadata.json')
             if not path.parent.name.startswith('.')]
    for metadata in sorted(saved, key=lambda path: path.stat().st_mtime_ns, reverse=True):
        midi = metadata.with_name('performance.mid')
        if not midi.is_file():
            continue
        data = json.loads(metadata.read_text(encoding='utf-8'))
        performer = 'INSPIRE V1' if data.get('model') == 'v1' else 'INSPIRE'
        created = datetime.fromtimestamp(metadata.stat().st_mtime, timezone.utc).isoformat()
        yield Recording(metadata.parent.name, data['label'], performer, 'INSPIRE', 'Generated performance',
                        data['duration'], midi, None, None, None, created_at=created)


def saved_alignment(recording, revision, *, read=True):
    path = recording.midi.with_name('alignment.json')
    if not path.is_file():
        return None
    data = json.loads(recording.midi.with_name('metadata.json').read_text(encoding='utf-8'))
    if data['revision'] == revision:
        return json.loads(path.read_text(encoding='utf-8')) if read else True
    return None


class InspireJobs:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='inspire')
        self.lock = Lock()
        self.jobs = {}

    def start(self, owner, text, save, *, model, labels):
        config = configuration(model)
        if not config:
            raise HTTPException(503, 'INSPIRE is unavailable on this server.')
        with self.lock:
            if any(job['status'] in ('queued', 'running') for job in self.jobs.values() if job['owner'] == owner):
                raise HTTPException(409, 'An INSPIRE performance is already queued or running for your account.')
            self.jobs = {key: job for key, job in self.jobs.items() if job['owner'] != owner}
            key = uuid4().hex
            self.jobs[key] = {'owner': owner, 'status': 'queued'}
            self.executor.submit(self.run, key, text, config, save, model, labels)
            return {'id': key, 'status': 'queued'}

    def status(self, key, owner):
        with self.lock:
            job = self.jobs.get(key)
            if not job or job['owner'] != owner:
                raise HTTPException(404, 'INSPIRE task not found.')
            return {name: value for name, value in job.items() if name != 'owner'}

    def run(self, key, text, config, save, model, labels):
        with self.lock:
            self.jobs[key]['status'] = 'running'
        try:
            with tempfile.TemporaryDirectory(prefix='notadance-inspire-') as temporary:
                directory = Path(temporary)
                duration = render(text, directory, config, model, labels)
                label = 'INSPIRE V1' if model == 'v1' else 'INSPIRE'
                metadata = {'label': f'{label} performance', 'model': model, 'duration': duration,
                            'revision': hashlib.sha256(text.encode()).hexdigest()}
                (directory / 'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                target = save(key, directory)
            result = {'status': 'ready', 'score_id': target, 'recording_id': key}
        except HTTPException as exc:
            result = {'status': 'failed', 'error': str(exc.detail)}
        except subprocess.TimeoutExpired:
            result = {'status': 'failed', 'error': 'INSPIRE timed out while preparing or rendering the score.'}
        except subprocess.CalledProcessError as exc:
            stage = 'Kern conversion' if exc.cmd[0] == 'node' else 'model inference'
            LOG.warning('INSPIRE task %s (%s): %s exited with code %d', key, model, stage, exc.returncode)
            result = {'status': 'failed', 'error': f'INSPIRE could not complete {stage} for this score.'}
        except (ValueError, OSError) as exc:
            LOG.warning('INSPIRE task %s (%s) failed: %s', key, model, type(exc).__name__)
            result = {'status': 'failed', 'error': str(exc) if isinstance(exc, ValueError)
                      else 'INSPIRE could not render this score. See the server log.'}
        except Exception:
            LOG.exception('INSPIRE task %s failed', key)
            result = {'status': 'failed', 'error': 'INSPIRE could not complete the performance.'}
        with self.lock:
            self.jobs[key].update(result)
