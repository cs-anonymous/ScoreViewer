// Track rhythmic spines on a shared timeline, using fractions of a whole note.
function validateKernRhythm(source) {
  const lines = source.replace(/^\uFEFF/, "").split(/\r\n?|\n/);
  const issues = [];
  const zero = [0n, 1n];
  let onset = zero;
  let measureStart = 0;
  let measureNumber = "";
  let spines = [];
  let firstConflict = false;

  function fraction(n, d) {
    let a = n < 0n ? -n : n;
    let b = d;
    while (b) [a, b] = [b, a % b];
    return [n / a, d / a];
  }
  const add = ([a, b], [c, d]) => fraction(a * d + c * b, b * d);
  const subtract = ([a, b], [c, d]) => fraction(a * d - c * b, b * d);
  const compare = ([a, b], [c, d]) => a * d - c * b;
  const format = ([n, d]) => d === 1n ? String(n) : n + "/" + d;

  function duration(token) {
    const match = token.match(/(\d{1,32})(?:%(\d{1,32}))?(\.*)/);
    if (!match) return null;
    const [, reciprocal, numerator, dots] = match;
    const denominator = BigInt(reciprocal);
    const base = denominator ? BigInt(numerator ?? 1) : 2n ** BigInt(reciprocal.length);
    const scale = 2n ** BigInt(dots.length);
    return fraction(base * (2n * scale - 1n), (denominator || 1n) * scale);
  }

  function report(line, field, message) {
    issues.push({ line, field, measure: measureNumber, measureStart, message });
  }

  function checkEnds(voices, line, boundary) {
    const active = voices.filter(({ spine }) => spine && (spine.line || spine.primary));
    if (active.length < 2 || !active.some(({ spine }) => spine.line)) return;
    const reference = active.reduce((latest, voice) =>
      compare(voice.spine.end, latest.spine.end) > 0 ? voice : latest);
    for (const { spine, field } of active) {
      if (compare(spine.end, reference.spine.end) === 0n) continue;
      const difference = format(subtract(reference.spine.end, spine.end));
      const lastEvent = spine.line ? ` (last event on line ${spine.line})` : "";
      report(line, field, `${boundary} · Spine ${field} ends at ${format(spine.end)}${lastEvent}, ` +
        `but spine ${reference.field} ends at ${format(reference.spine.end)} (line ${reference.spine.line}). ` +
        `Spine ${field} is short by ${difference} of a whole note.`);
    }
  }

  function interpret(fields) {
    const exchanges = fields.flatMap((field, index) => field === "*x" ? [index] : []);
    for (let i = 1; i < exchanges.length; i += 2) {
      const left = exchanges[i - 1], right = exchanges[i];
      [spines[left], spines[right]] = [spines[right], spines[left]];
    }
    const next = [];
    for (let index = 0; index < fields.length; index++) {
      const field = fields[index];
      const spine = spines[index];
      if (field === "*-") continue;
      if (field === "*^") {
        next.push(spine, spine && { ...spine, primary: false });
      } else if (field === "*v") {
        // Only the first branch continues after a join. Other branches may
        // legitimately end earlier, such as measured ornaments in a split.
        next.push(spine);
        while (fields[index + 1] === "*v") index++;
      } else if (field.startsWith("**")) {
        next.push(["**kern", "**recip"].includes(field) ? { end: onset, line: 0, primary: !spines.length } : null);
      } else {
        next.push(spine);
        if (field === "*+") next.push(null);
      }
    }
    spines = next;
  }

  function closeMeasure(line) {
    checkEnds(spines.map((spine, index) => ({ spine, field: index + 1 })), line, "Measure end");
    for (const spine of spines) {
      if (spine) Object.assign(spine, { end: zero, line: 0 });
    }
    onset = zero;
    firstConflict = false;
  }

  for (const [row, record] of lines.entries()) {
    if (!record.trim() || record.startsWith("!")) continue;
    const line = row + 1;
    const fields = record.split("\t");
    if (spines.length && fields.length !== spines.length) break;
    if (record.startsWith("*")) {
      if (fields.every(field => field === "*-")) closeMeasure(line);
      interpret(fields);
      continue;
    }
    if (record.startsWith("=")) {
      closeMeasure(line);
      measureStart = line;
      measureNumber = record.match(/^=+(\d+[a-z]?)/i)?.[1] ?? "";
      continue;
    }
    const events = fields.flatMap((field, index) => {
      const spine = spines[index];
      const token = field.trimStart().split(" ", 1)[0];
      if (!spine || !token || token === "." || /[qQ]/.test(token)) return [];
      const length = duration(token);
      return length ? [{ spine, length, token: field, field: index + 1 }] : [];
    });
    if (!events.length) continue;

    for (const { spine, length, token, field } of events) {
      const delta = compare(spine.end, onset);
      if (delta && !firstConflict) {
        const timing = delta > 0n
          ? `starts ${format(subtract(spine.end, onset))} of a whole note early. The previous event (line ${spine.line}) still has that much time left.`
          : `starts after a gap of ${format(subtract(onset, spine.end))} of a whole note. ` +
            (spine.line ? `Check the duration or a missing rest after line ${spine.line}.` : "Check for a missing opening rest.");
        report(line, field, `Spine ${field} (${token}) ${timing}`);
        firstConflict = true;
      }
      // Keep the independent endpoint when a note starts early, so the
      // closing barline can report the duration discrepancy as well.
      spine.end = add(delta > 0n ? spine.end : onset, length);
      spine.line = line;
    }

    const following = spines.reduce((next, spine) =>
      spine?.end && compare(spine.end, onset) > 0n && (!next || compare(spine.end, next) < 0n)
        ? spine.end : next, null);
    if (following) onset = following;
  }
  if (spines.some(spine => spine?.line)) {
    const end = lines.findLastIndex(line => line.trim() && !line.startsWith("!!")) + 1;
    closeMeasure(end);
  }
  return issues;
}

if (typeof module !== "undefined") module.exports = validateKernRhythm;
