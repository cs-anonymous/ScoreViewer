// Transcoda notation adapter from the local Humdrum Score Viewer.
const ScoreViewerTranscoda = (() => {
  const pitchPattern = /^([a-gA-G])\1*[#n-]*[<>]?/;
  const durationPattern = /^\d+(?:%\d+)?\.*/;
  const gracePattern = /^(qq|[qQPp])/;

  function expandChord(field) {
    if (!field.includes(' ')) return field;
    const duration = field.match(durationPattern)?.[0];
    if (!duration) return field;
    const grace = field.slice(duration.length).match(gracePattern)?.[0] ?? '';

    return field.replace(/[^ ]+/g, (note, offset) => {
      if (offset === 0 || /^\d/.test(note)) return note;
      const ownGrace = note.match(gracePattern)?.[0] ?? '';
      return pitchPattern.test(note.slice(ownGrace.length))
        ? duration + (ownGrace || grace) + note.slice(ownGrace.length)
        : note;
    });
  }

  function isSpineOperation(line) {
    return line.split('\t').every(field => /^(\*|\*\^|\*v|\*\+|\*x|\*-)$/.test(field));
  }

  function followSpines(fields, values, added) {
    const next = [];
    for (let i = 0; i < fields.length; i++) {
      const value = values[i];
      switch (fields[i]) {
        case '*^':
          next.push(value, value);
          break;
        case '*v':
          next.push(value);
          while (fields[i + 1] === '*v') i++;
          break;
        case '*+':
          next.push(value, added);
          break;
        case '*x':
          next.push(values[i + 1], value);
          i++;
          break;
        case '*-':
          break;
        default:
          next.push(value);
      }
    }
    return next;
  }

  function compactChord(field) {
    if (!field.includes(' ')) return field;
    const duration = field.match(durationPattern)?.[0];
    if (!duration) return field;
    const grace = field.slice(duration.length).match(gracePattern)?.[0] ?? '';
    const candidates = field.replace(/[^ ]+/g, (note, offset) => {
      if (!offset || note.match(durationPattern)?.[0] !== duration) return note;
      let body = note.slice(duration.length);
      if (grace && body.match(gracePattern)?.[0] === grace) body = body.slice(grace.length);
      return pitchPattern.test(body.slice(body.match(gracePattern)?.[0].length ?? 0)) ? body : note;
    });
    return expandChord(candidates) === field ? candidates : field;
  }

  // Use Transcoda's data-token abbreviations while keeping Humdrum's spine and row structure.
  // Other spines may contain text or dynamics, where identical spellings can mean something else.
  function transformNotation(source, compact) {
    let spines = [];
    return source.split('\n').map(line => {
      if (!line.trim() || line.startsWith('!!')) return line;
      const fields = line.split('\t');
      if (line.startsWith('*')) {
        if (fields.some(field => field.startsWith('**'))) {
          spines = fields.map((field, i) => field.startsWith('**') ? field : spines[i]);
        } else if (fields.length === spines.length && isSpineOperation(line)) {
          spines = followSpines(fields, spines, null);
        }
        return line;
      }
      if (line.startsWith('!') || line.startsWith('=') || fields.length !== spines.length) return line;
      const abbreviated = fields.map((field, i) => {
        if (spines[i] !== '**kern') return field;
        if (compact) return field === '.' ? '' : compactChord(field);
        return field === '' ? '.' : expandChord(field);
      }).join('\t');
      return abbreviated.trim() ? abbreviated : line;
    }).join('\n');
  }

  function compactNotation(source) {
    return transformNotation(source, true);
  }

  function expandNotation(source) {
    return transformNotation(source, false);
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
          meters = followSpines(fields, meters, '4/4');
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
  return { prepareHumdrum, compactNotation, expandNotation };
})();
