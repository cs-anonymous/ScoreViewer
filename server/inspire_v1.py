"""Render the original Exp1202 E + DLM checkpoint from a Reader score."""

from collections import defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import re
from secrets import randbelow
import sys
from xml.etree import ElementTree as ET

from miditoolkit import MidiFile
import numpy as np
import torch

from script.evaluate_exp1125_chord import write_chord_prediction
from script.prepare_exp1125_chord import score_chords
from script.prepare_exp1130_velocity import identity, work_fields
from src.data_process.build_dinr_beat_sidecars import score_notes
from src.data_process.dinr_chord_dataset import ChordBatches, nonoverlapping_windows
from src.data_process.exp1130_batches import ExpressionBatchFeatures, filter_expression_events
from src.data_process.exp1130_expression import (
    ACCENT, ACCENTS, CHARACTER, FERMATA, LEVEL, LEVELS, RESTORE, TEMPO_POINT,
    VALUE_IDS, WEDGE_END, WEDGE_START, character_words, tempo_word,
)
from src.model.dinr_chord_ar_pedal import PEDAL_NOT_APPLICABLE, TIMING_BINS, decode_score_span_tokens
from src.model.dinr_chord_expression import DINRChordExpressionE


CHECKPOINT_SHA256 = '378c9b515376d52f8a19abeada66196204ff9b7c4419cf26dad63753ca53c67f'
METADATA_SHA256 = '6dd43b474c4cc38c65af49f2c7ff8dfcb17f22d8adcf4853bd417e0b02a19e4f'
MEI = '{http://www.music-encoding.org/ns/mei}'
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'


def score_inputs(midi, timeline):
    notes = score_notes(midi)
    if not notes:
        raise ValueError('The score has no playable notes.')
    starts = np.array([note.start for note in notes])
    pitches = np.array([note.pitch for note in notes])
    ticks, groups = np.unique(starts, return_index=True)
    measure_ticks = [round(row['qstamp'] * midi.ticks_per_beat) for row in timeline if 'measureOn' in row]
    measure = np.searchsorted(measure_ticks, starts, side='right')
    time_ms = np.asarray(midi.get_tick_to_time_mapping()) * 1000
    times = time_ms[starts]
    edges = np.flatnonzero(np.r_[True, np.diff(measure) != 0])
    ids = np.searchsorted(edges, np.arange(len(notes)), side='right') - 1
    # score_chords recovers onset times as cumulative measure time plus within-measure time.
    bar_ms = times[edges]
    lengths = np.diff(bar_ms, append=max(times[-1] + 1, time_ms[-1]))
    grid = dict(ids=ids, score_ms=lengths, time_ratio=(times - bar_ms[ids]) / lengths[ids])
    # Exp1202 uses milliseconds for IOI and note duration (its normalized MIDI has one tick per ms).
    duration = (time_ms[[note.end for note in notes]] - times).round().clip(1)
    fields = np.column_stack((np.ones(len(notes)), pitches, duration, grid['time_ratio'],
                              [note.velocity for note in notes], np.full(len(notes), -1)))
    layout, eligible, arrays = score_chords(
        (pitches, np.arange(len(notes)), grid, ticks, groups, fields), np.ones(len(notes), dtype=bool))
    eligible[np.flatnonzero(eligible)[-1]] = False
    payload = dict(arrays, pitch=pitches, membership=layout.membership, ticks=starts,
                   spans=np.asarray(list(nonoverlapping_windows(layout.boundaries))))
    return {key: torch.from_numpy(value) for key, value in payload.items()}, torch.from_numpy(eligible), ticks[layout.onsets]


def marking_events(root, timeline, resolution):
    note_onsets = defaultdict(list)
    played_measures = []
    for row in timeline:
        if 'measureOn' in row:
            played_measures.append((row['measureOn'], row['qstamp']))
        for note_id in row.get('on', []) + row.get('restsOn', []):
            note_onsets[note_id].append((len(played_measures) - 1, row['qstamp']))

    playback = defaultdict(list)
    for index, (measure_id, start) in enumerate(played_measures):
        playback[measure_id].append((index, start))

    measures = list(root.iter(MEI + 'measure'))
    units = []
    unit = 4
    for node in root.iter():
        if node.tag == MEI + 'meterSig' and node.get('unit', '').isdigit():
            unit = max(1, int(node.get('unit')))
        elif node.tag == MEI + 'measure':
            units.append(unit)

    def stamp(beat, start, measure_index):
        return start + (float(beat) - 1) * 4 / units[measure_index]

    events = set()
    for index, measure in enumerate(measures):
        measure_id = measure.get(XML_ID)
        for mark in measure:
            kind = mark.tag.removeprefix(MEI)
            if kind not in ('dynam', 'dir', 'tempo', 'hairpin', 'fermata'):
                continue
            staff = mark.get('staff', '').split()
            layer = mark.get('layer', '')
            scope = (1, int(staff[0]) if staff and staff[0].isdigit() else 0, int(layer) if layer.isdigit() else 0)
            words = ' '.join(''.join(mark.itertext()).casefold().split()).strip(' ()')
            values = []
            if kind == 'hairpin':
                form = mark.get('form')
                if form in ('cres', 'dim'):
                    values.append((WEDGE_START, 'up' if form == 'cres' else 'down'))
            elif kind == 'fermata':
                values.append((FERMATA, ''))
            elif kind == 'dynam' and words in (*LEVELS, *ACCENTS):
                values.append((LEVEL if words in LEVELS else ACCENT, words))
            else:
                values.extend((CHARACTER, term) for term in character_words(words))
                word = tempo_word(words)
                if word in ('up', 'down'):
                    values.append((WEDGE_START, word))
                elif word:
                    values.append((RESTORE if word in ('a tempo', 'tempo i') else TEMPO_POINT, word))

            start_id = mark.get('startid', '').removeprefix('#')
            end_id = mark.get('endid', '').removeprefix('#')
            end_stamp = re.fullmatch(r'(\d+)m\+([\d.]+)', mark.get('tstamp2', ''))
            for occurrence, start in playback[measure_id]:
                position = next((beat for n, beat in note_onsets[start_id] if n == occurrence), None)
                if position is None and mark.get('tstamp'):
                    position = stamp(mark.get('tstamp'), start, index)
                if position is None:
                    continue
                end = None
                if kind == 'hairpin':
                    end = next((beat for n, beat in note_onsets[end_id] if n >= occurrence and beat > position), None)
                    if end is None and end_stamp:
                        offset, beat = end_stamp.groups()
                        offset = int(offset)
                        if index + offset < len(measures) and occurrence + offset < len(played_measures):
                            target, anchor = played_measures[occurrence + offset]
                            if target == measures[index + offset].get(XML_ID):
                                end = stamp(beat, anchor, index + offset)
                number = 1 if end is not None else 0
                for event, value in values:
                    events.add((position * resolution, event, VALUE_IDS[value], *scope, number, 0.))
                if end is not None and values:
                    events.add((end * resolution, WEDGE_END, 0, *scope, number, 0.))
    return filter_expression_events(torch.tensor(sorted(events), dtype=torch.float64).reshape(-1, 8))


def metadata_ids(root, labels, vocabulary):
    composer = root.findtext(f'.//{MEI}composer/{MEI}persName') or labels['composer']
    title = root.findtext(f'.//{MEI}titlePart') or labels['title']
    composer_id, style, form = work_fields(composer, title)
    composers = vocabulary['composer']
    if composer_id and composer_id not in composers:
        name = composer_id.split(',')[0]
        candidates = [candidate for candidate in composers[1:]
                      if name == candidate.split(',')[0] or composer_id == identity(' '.join(reversed(candidate.split(','))))]
        if name == 'bach':
            candidates = [candidate for candidate in candidates if 'johann sebastian' in candidate]
        if len(candidates) == 1:
            composer_id, style, _ = work_fields(candidates[0], title)
    style = next((value for value in vocabulary['style'][1:] if identity(value) == identity(labels['style'])), style)
    fields = zip(('composer', 'style', 'form'), (composer_id, style, form), strict=True)
    return [vocabulary[key].index(value) if value in vocabulary[key] else 0 for key, value in fields]


@torch.inference_mode()
def main(checkpoint, source, output, device_name, notation_path, labels_path):
    torch.set_num_threads(1)
    if device_name == 'auto':
        device_name = 'cuda:0' if torch.cuda.is_available() else 'cpu'
    device = torch.device(device_name)
    checkpoint = Path(checkpoint)
    metadata = checkpoint.parents[2] / 'metadata.json'
    for path, expected in ((checkpoint, CHECKPOINT_SHA256), (metadata, METADATA_SHA256)):
        with path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != expected:
                raise ValueError(f'INSPIRE V1 file does not match Exp1202: {path.name}')

    vocabulary = json.loads(metadata.read_text())['vocabulary']
    notation = json.loads(Path(notation_path).read_text())
    labels = json.loads(Path(labels_path).read_text())
    root = ET.fromstring(notation['mei'])
    midi = MidiFile(source)
    timeline = notation['timeline']
    score, eligible, ticks = score_inputs(midi, timeline)
    events = marking_events(root, timeline, midi.ticks_per_beat)
    features = ExpressionBatchFeatures('D', {'score': dict(ticks=torch.from_numpy(ticks), events=events)},
                                       device, pack_events=True)
    metadata_row = torch.tensor(metadata_ids(root, labels, vocabulary), device=device)
    sizes = [len(vocabulary[field]) for field in ('composer', 'style', 'form')]

    model = DINRChordExpressionE('t5', sizes).to(device).eval()
    model.load_state_dict(torch.load(checkpoint, map_location='cpu', weights_only=True, mmap=True))
    seed = randbelow(2 ** 32)
    rng = torch.Generator(device=device).manual_seed(seed)
    pedal_rng = torch.Generator(device=device).manual_seed(seed + 1_000_000)
    batches = ChordBatches(score, 'log_dev', device, raw_score=True)
    pieces = []
    for indices in torch.arange(len(batches)).split(8):
        pitch, geometry, attention, _, _ = batches(indices)
        spans = batches.spans[indices]
        offsets = torch.arange(attention.shape[1])[None, :] + spans[:, :1]
        onset = eligible[offsets.masked_fill(~attention.cpu(), 0)].to(device) & attention
        event_inputs = features([('score', left, right) for left, right in spans.tolist()], attention.shape[1])
        extra = (metadata_row.expand(len(indices), -1), event_inputs)
        with torch.autocast(device.type, dtype=torch.bfloat16, enabled=device.type == 'cuda'):
            sampled = model.sample_expression(pitch, geometry, attention, onset, rng, pedal_rng, 1., .95, extra)
        pieces.append(sampled[attention].cpu())
    result = torch.cat(pieces)
    pedal = result[:, 3]
    if not torch.equal(pedal < PEDAL_NOT_APPLICABLE, eligible):
        raise ValueError('INSPIRE V1 returned invalid pedal positions.')
    times = score['score']
    values = decode_score_span_tokens(result[:, :3], times)
    span = values[:, 0].sum(dtype=torch.float64)
    if span > 0:
        values[:, :2].mul_(times[:, 0].sum(dtype=torch.float64) / span)
    values[:, 1].clamp_min_(1.)
    positive = times[:, 0] > 0
    values[positive, 0] = values[positive, 0].clamp_min(1.)
    notes = Path(output).with_name('notes.npz')
    write_chord_prediction('Reader', score, result[:, :3], 'log_dev', output, notes, TIMING_BINS,
                           pedal=pedal.numpy(), decoded_values=values)
    notes.unlink()


if __name__ == '__main__':
    main(*sys.argv[1:])
