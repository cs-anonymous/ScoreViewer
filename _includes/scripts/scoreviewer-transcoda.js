// Transcoda notation adapter from the local Humdrum Score Viewer.
const ScoreViewerTranscoda = (() => {
  const pitchPattern = /^([a-gA-G])\1*[#n-]*[<>]?/;

  function expandChord(field) {
    if (!field.includes(' ')) return field;
    const notes = field.trim().split(/ +/);
    const duration = notes[0].match(/^\d+(?:%\d+)?\.*/)?.[0];
    if (!duration) return field;
    const grace = notes[0].slice(duration.length).match(/^(qq|[qQPp])/)?.[0] ?? '';

    return notes.map((note, index) => {
      if (index === 0 || /^\d/.test(note)) return note;
      const ownGrace = note.match(/^(qq|[qQPp])/)?.[0] ?? '';
      return pitchPattern.test(note.slice(ownGrace.length))
        ? duration + (ownGrace || grace) + note.slice(ownGrace.length)
        : note;
    }).join(' ');
  }

  function isSpineOperation(line) {
    return line.split('\t').every(field => /^(\*|\*\^|\*v|\*\+|\*x|\*-)$/.test(field));
  }

  function nextMeters(fields, meters) {
    const next = [];
    for (let i = 0; i < fields.length; i++) {
      const meter = meters[i];
      switch (fields[i]) {
        case '*^':
          next.push(meter, meter);
          break;
        case '*v':
          next.push(meter);
          while (fields[i + 1] === '*v') i++;
          break;
        case '*+':
          next.push(meter, '4/4');
          break;
        case '*x':
          next.push(meters[i + 1], meter);
          i++;
          break;
        case '*-':
          break;
        default:
          next.push(meter);
      }
    }
    return next;
  }

  function wholeMeasureRest(meter) {
    const [beats, unit] = meter.split('/').map(Number);
    const divisor = (a, b) => b ? divisor(b, a % b) : a;
    const common = divisor(beats, unit);
    const numerator = unit / common;
    const denominator = beats / common;
    if (denominator === 1) return numerator + 'r';
    return numerator + '%' + denominator + 'r';
  }

  function prepareHumdrum(source, format = 'auto') {
    const lines = source.replace(/^\uFEFF/, '').split(/\r?\n/);
    const header = lines.findIndex(line => line.startsWith('*') && !line.startsWith('**'));
    const standard = lines.some(line => /^\s*\*\*\S/.test(line));
    const dialect = format === 'auto' ? (standard ? 'standard' : 'transcoda') : format;
    if (dialect === 'standard') return { text: lines.join('\n'), lineMap: lines.map((_, i) => i), dialect };
    const clefs = header < 0 ? [] : lines[header].split('\t');
    if (!clefs.length || clefs.some(clef => !/^\*clef/.test(clef))) {
      throw new Error('Transcoda scores must start with a *clef line.');
    }

    const result = [];
    const lineMap = [];
    const emit = (line, row = null) => {
      result.push(line);
      lineMap.push(row);
    };
    let meters = clefs.map(() => '4/4');
    let restCount = 0;
    if (/[a-gA-G][#n-]*>/.test(source) && !source.includes('!!!RDF**kern: >')) emit('!!!RDF**kern: > = above');
    if (/[a-gA-G][#n-]*</.test(source) && !source.includes('!!!RDF**kern: <')) emit('!!!RDF**kern: < = below');
    lines.slice(0, header).forEach((line, row) => emit(line, row));
    emit(clefs.map(() => '**kern').join('\t'));
    emit(clefs.map((_, index) => '*staff' + (clefs.length - index)).join('\t'));

    for (let row = header; row < lines.length; row++) {
      const line = lines[row];
      if (!line.trim() || line.startsWith('!!')) {
        emit(line === '!!LO:LB:g=page' ? '!!LO:PB:g=original' : line, row);
        continue;
      }
      const fields = line.split('\t');
      if (line.startsWith('=')) {
        const bar = fields.length === 1 ? meters.map(() => fields[0]).join('\t') : line;
        if (restCount > 1) {
          for (let measure = 1; measure < restCount; measure++) {
            emit(meters.map(() => '=').join('\t'), row);
            emit(meters.map(wholeMeasureRest).join('\t'), row - 1);
          }
        }
        restCount = 0;
        emit(bar, row);
        continue;
      }
      if (fields.length !== meters.length) {
        throw new Error('Line ' + (row + 1) + ' has ' + fields.length + ' fields. Expected ' + meters.length + ' tab-separated fields.');
      }
      if (line.startsWith('*')) {
        if (isSpineOperation(line)) {
          meters = nextMeters(fields, meters);
        } else {
          meters = fields.map((field, i) => field.match(/^\*M([1-9]\d*\/[1-9]\d*)$/)?.[1] ?? meters[i]);
        }
        emit(line, row);
        continue;
      }
      const counts = fields.map(field => Number(field.match(/^MM(\d+)r$/)?.[1] ?? 0));
      if (counts.some(Boolean)) {
        restCount = Math.max(...counts);
        if (restCount > 1000 || !counts.every(count => count === restCount)) {
          throw new Error('Line ' + (row + 1) + ' has inconsistent or oversized multi-measure rests.');
        }
        emit(meters.map(wholeMeasureRest).join('\t'), row);
        continue;
      }
      emit(fields.map(field => field.trim() ? expandChord(field) : '.').join('\t'), row);
    }
    if (meters.length) emit(meters.map(() => '*-').join('\t'));
    return { text: result.join('\n') + '\n', lineMap, dialect };
  }
  return { prepareHumdrum };
})();
