"""Map a dataset performance to the MIDI edition of its score."""

from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from statistics import median

import mido
import numpy as np


@dataclass(frozen=True)
class MidiNote:
    beat: float
    pitch: int
    start: float
    end: float
    velocity: int


@dataclass(frozen=True)
class MidiScore:
    notes: list[MidiNote]
    tempo_ticks: list[int]
    tempo_seconds: list[float]
    tempos: list[int]
    ticks_per_beat: int
    duration: float

    def beat_at(self, seconds: float) -> float:
        index = max(0, bisect_right(self.tempo_seconds, seconds) - 1)
        ticks = self.tempo_ticks[index] + mido.second2tick(
            seconds - self.tempo_seconds[index], self.ticks_per_beat, self.tempos[index]
        )
        return ticks / self.ticks_per_beat


def read_midi(path: Path) -> MidiScore:
    midi = mido.MidiFile(path)
    if midi.type == 2 or midi.ticks_per_beat <= 0:
        raise ValueError('Expected synchronous MIDI with quarter-note ticks.')

    tempo_changes = {0: 500000}
    note_ticks = []
    last_tick = 0
    for track in midi.tracks:
        tick = 0
        active = defaultdict(deque)
        for message in track:
            tick += message.time
            if message.type == 'set_tempo':
                tempo_changes[tick] = message.tempo
            elif message.type in {'note_on', 'note_off'} and message.channel != 9:
                key = (message.channel, message.note)
                if message.type == 'note_on' and message.velocity:
                    active[key].append((tick, message.velocity))
                elif active[key]:
                    start, velocity = active[key].popleft()
                    note_ticks.append((start, message.note, tick, velocity))
        last_tick = max(last_tick, tick)

    tempo_ticks = sorted(tempo_changes)
    tempos = [tempo_changes[tick] for tick in tempo_ticks]
    tempo_seconds = [0.0]
    for previous, current, tempo in zip(tempo_ticks, tempo_ticks[1:], tempos):
        tempo_seconds.append(
            tempo_seconds[-1] + mido.tick2second(current - previous, midi.ticks_per_beat, tempo)
        )

    def seconds_at(tick: int) -> float:
        index = bisect_right(tempo_ticks, tick) - 1
        return tempo_seconds[index] + mido.tick2second(
            tick - tempo_ticks[index], midi.ticks_per_beat, tempos[index]
        )

    # PianoCoRe uses onset, pitch, end, velocity to index simultaneous notes.
    notes = [
        MidiNote(start / midi.ticks_per_beat, pitch, seconds_at(start), seconds_at(end), velocity)
        for start, pitch, end, velocity in sorted(note_ticks)
    ]
    return MidiScore(notes, tempo_ticks, tempo_seconds, tempos, midi.ticks_per_beat, seconds_at(last_tick))


def notes_by_pitch(notes: list[MidiNote]) -> dict[int, list[tuple[int, MidiNote]]]:
    result = defaultdict(list)
    for index, note in enumerate(notes):
        result[note.pitch].append((index, note))
    return result


def pianocore_notes(
    path: Path, score: list[MidiNote], performance: list[MidiNote]
) -> list[tuple[float, int, float, int]]:
    by_pitch = notes_by_pitch(performance)
    result = []
    used = set()
    with np.load(path, allow_pickle=False) as archive:
        rows = zip(
            archive['score_idx'], archive['score_pitch'], archive['score_times'],
            archive['perf_idx'], archive['perf_pitch'], archive['perf_times'],
            strict=True,
        )
        for score_index, score_pitch, score_range, perf_index, perf_pitch, perf_range in rows:
            if not 0 <= score_index < len(score) or perf_index < 0:
                continue
            score_note = score[score_index]
            if score_note.pitch != score_pitch or perf_pitch != score_pitch:
                continue
            if not isfinite(score_range[0]) or abs(score_note.start - score_range[0]) > .002:
                continue
            start, end = float(perf_range[0]), float(perf_range[1])
            if not isfinite(start) or not isfinite(end) or start < 0 or end < start:
                continue
            # The stored indices can count overlapping notes differently from
            # the MIDI parser. Look up the original note by pitch and onset.
            candidates = by_pitch.get(int(perf_pitch), [])
            first = bisect_left(candidates, start - .002, key=lambda item: item[1].start)
            last = bisect_right(candidates, start + .002, key=lambda item: item[1].start)
            match = min(
                (item for item in candidates[first:last] if item[0] not in used),
                key=lambda item: (abs(item[1].start - start), abs(item[1].end - end)),
                default=None,
            )
            if match:
                index, performance_note = match
                used.add(index)
                result.append((performance_note.start, int(score_index), performance_note.end, performance_note.velocity))
    return sorted(result)


def read_asap_beats(path: Path) -> list[float]:
    result = []
    with path.open(encoding='utf-8') as annotations:
        for line in annotations:
            fields = line.strip().split('\t')
            if len(fields) == 3 and fields[2].split(',', 1)[0] in {'b', 'db', 'bR'}:
                seconds = float(fields[0])
                if not isfinite(seconds) or (result and seconds < result[-1]):
                    raise ValueError('Invalid ASAP beat annotations.')
                if not result or seconds > result[-1]:
                    result.append(seconds)
    return result


def asap_notes(
    anchors: list[tuple[float, float]], score: list[MidiNote], performance: list[MidiNote]
) -> list[tuple[float, int, float, int]]:
    score_beats = [beat for beat, _ in anchors]
    projected = []
    for note in score:
        index = min(len(anchors) - 2, max(0, bisect_right(score_beats, note.beat) - 1))
        first_beat, first_seconds = anchors[index]
        last_beat, last_seconds = anchors[index + 1]
        beat_duration = last_seconds - first_seconds
        expected = first_seconds + (note.beat - first_beat) / (last_beat - first_beat) * beat_duration
        projected.append((expected, min(.35, max(.075, beat_duration * .33))))

    performance_pitches = notes_by_pitch(performance)
    result = []
    for pitch, score_notes in notes_by_pitch(score).items():
        candidates = performance_pitches.get(pitch, [])
        cursor = 0
        for score_index, _ in score_notes:
            expected, tolerance = projected[score_index]
            first = bisect_left(
                candidates, expected - tolerance, lo=cursor, key=lambda item: item[1].start
            )
            last = bisect_right(
                candidates, expected + tolerance, lo=first, key=lambda item: item[1].start
            )
            if first == last:
                continue
            chosen = min(range(first, last), key=lambda index: abs(candidates[index][1].start - expected))
            note = candidates[chosen][1]
            cursor = chosen + 1
            result.append((note.start, score_index, note.end, note.velocity))
    return sorted(result)


def note_anchors(
    score: list[MidiNote], notes: list[tuple[float, int, float, int]]
) -> list[tuple[float, float]]:
    changes = defaultdict(list)
    for stamp, score_index, _, _ in notes:
        changes[score[score_index].beat].append(stamp)
    candidates = sorted((beat, median(stamps)) for beat, stamps in changes.items())
    if not candidates:
        return []

    # Keep the longest increasing sequence of performance times. One late
    # note matched to an earlier beat should not discard the following beats.
    tail_indices = []
    predecessors = [None] * len(candidates)
    for index, (_, seconds) in enumerate(candidates):
        position = bisect_left(tail_indices, seconds, key=lambda tail: candidates[tail][1])
        if position:
            predecessors[index] = tail_indices[position - 1]
        if position == len(tail_indices):
            tail_indices.append(index)
        elif seconds < candidates[tail_indices[position]][1]:
            tail_indices[position] = index

    anchors = []
    index = tail_indices[-1]
    while index is not None:
        anchors.append(candidates[index])
        index = predecessors[index]
    anchors.reverse()
    return anchors


def build_alignment(
    score_path: Path,
    performance_path: Path,
    performance_alignment: Path,
    score_alignment: Path | None = None,
) -> dict:
    """Return score notes in quarters and performance note spans in seconds."""
    score = read_midi(score_path)
    performance = read_midi(performance_path)
    notes, anchors = [], []
    kind = 'unavailable'
    if performance_alignment.suffix.lower() == '.npz':
        notes = pianocore_notes(performance_alignment, score.notes, performance.notes)
        anchors = note_anchors(score.notes, notes)
        if notes:
            kind = 'note'
    elif score_alignment is not None:
        score_beats = [score.beat_at(stamp) for stamp in read_asap_beats(score_alignment)]
        performance_beats = read_asap_beats(performance_alignment)
        if len(score_beats) == len(performance_beats) >= 2 and all(
            previous < current for previous, current in zip(score_beats, score_beats[1:])
        ):
            anchors = list(zip(score_beats, performance_beats, strict=True))
            notes = asap_notes(anchors, score.notes, performance.notes)
            kind = 'inferred' if notes and len(notes) >= .55 * len(score.notes) else 'beat'

    return serialize_alignment(kind, score, performance, notes, anchors)


def serialize_alignment(kind, score, performance, notes, anchors):
    return {
        'kind': kind,
        'scoreNotes': [(note.beat, note.pitch) for note in score.notes],
        'notes': [(round(start, 6), index, round(end, 6), velocity) for start, index, end, velocity in notes]
        if kind in {'note', 'inferred'} else [],
        'anchors': [(beat, round(stamp, 6)) for beat, stamp in anchors],
        'coverage': len(notes) / len(score.notes) if score.notes else 0,
        'duration': round(performance.duration, 6),
    }
