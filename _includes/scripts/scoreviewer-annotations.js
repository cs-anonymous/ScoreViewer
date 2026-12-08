// Reader annotations use the engraving's source IDs and SVG coordinate space.
const readerAnnotationDefaults = {
  groups: [], selected: [], targets: {}, tool: "", editing: false,
  textFont: "system-ui, sans-serif", textSize: 14, fingeringSize: 14,
};
const readerAnnotationView = { ...readerAnnotationDefaults };
const readerAnnotationSelector = "g.note[id],g.chord[id],g.rest[id],g.mRest[id],g.measure[id]";
let readerAnnotationLocation = 0;

function setReaderAnnotations(options = {}) {
  Object.assign(readerAnnotationView, readerAnnotationDefaults, options);
  document.body.classList.toggle("scoreviewer-annotation-editing", readerAnnotationView.editing);
  drawReaderAnnotationPages();
}

function annotationElement(layer, type, attributes, text) {
  const node = document.createElementNS(layer.namespaceURI, type);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  layer.append(node);
  return node;
}

function annotationBounds(element, inverse) {
  const box = element.getBoundingClientRect();
  if (!box.width || !box.height) return null;
  const a = new DOMPoint(box.left, box.top).matrixTransform(inverse);
  const b = new DOMPoint(box.right, box.bottom).matrixTransform(inverse);
  return { x: a.x, y: a.y, w: b.x - a.x, h: b.y - a.y, cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2 };
}

function annotationPoint(item, drawing, inverse, element = drawing.getElementById(item.target)) {
  if (!element) return null;
  const system = element.closest(".system");
  if (element.matches(".measure")) {
    const offset = value => {
      const [a, b = 1] = value.split("/").map(Number);
      return a / b;
    };
    const staff = element.querySelectorAll(".staff")[Math.max(0, item.staff - 1)];
    const box = staff && annotationBounds(staff, inverse);
    if (!box) return null;
    const notes = Array.from(staff.querySelectorAll("g.note[id],g.rest[id]")).flatMap(note => {
      const target = readerAnnotationView.targets[note.id];
      const bounds = target?.beat && annotationBounds(note.querySelector(".notehead") ?? note, inverse);
      return bounds ? [{ beat: offset(target.beat), x: bounds.cx }] : [];
    }).sort((a, b) => a.beat - b.beat);
    const beat = offset(item.offset);
    const length = readerAnnotationView.targets[item.target]?.staves?.[item.staff];
    const start = notes.findLast(note => note.beat <= beat) ?? { beat: 0, x: box.x };
    const end = notes.find(note => note.beat > beat) ?? { beat: length ? offset(length) : beat + 1, x: box.x + box.w };
    const x = start.beat === beat ? start.x : start.x + (end.x - start.x) * (beat - start.beat) / (end.beat - start.beat);
    return { ...box, x, cx: x, w: 0, system };
  }
  const head = element.querySelector(".notehead") ?? element;
  if (element.matches(".chord")) {
    const heads = Array.from(element.querySelectorAll(".notehead"), node => annotationBounds(node, inverse)).filter(Boolean);
    if (heads.length) return { ...annotationUnion(heads), system };
  }
  const bounds = annotationBounds(head, inverse);
  return bounds ? { ...bounds, system } : null;
}

function annotationUnion(points) {
  const x = Math.min(...points.map(p => p.x));
  const y = Math.min(...points.map(p => p.y));
  const w = Math.max(...points.map(p => p.x + p.w)) - x;
  const h = Math.max(...points.map(p => p.y + p.h)) - y;
  return { x, y, w, h, cx: x + w / 2, cy: y + h / 2 };
}

function annotationCurve(points) {
  let path = "M " + points[0].cx + " " + points[0].cy;
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i];
    const midpoint = (a.cx + b.cx) / 2;
    path += " C " + [midpoint, a.cy, midpoint, b.cy, b.cx, b.cy].join(" ");
  }
  return path;
}

function drawReaderAnnotationPage(item) {
  const drawing = item.node.querySelector("svg.definition-scale");
  if (!drawing || !item.node.getBoundingClientRect().width) return;
  drawing.querySelector(":scope > .reader-annotations")?.remove();
  item.node.classList.remove("has-reader-annotations");
  item.node.style.removeProperty("margin-top");
  item.node.style.removeProperty("margin-bottom");
  const { groups, selected, textFont, textSize, fingeringSize } = readerAnnotationView;
  if (!groups.length && !selected.length) return;
  const local = drawing.getScreenCTM();
  if (!local || !local.a || !local.d) return;
  const inverse = local.inverse();
  const scale = Math.hypot(local.c, local.d);
  const chordPoints = new Map();
  const fingerings = new Map();
  const pageGroups = groups.map(group => {
    const marks = [];
    for (const entry of group.items) {
      const element = drawing.getElementById(entry.target);
      const point = annotationPoint(entry, drawing, inverse, element);
      if (!point) continue;
      const chord = group.type === "fingering" && element.closest("g.chord[id]");
      if (!chord) {
        marks.push({ entry, point });
        continue;
      }
      if (!chordPoints.has(chord)) chordPoints.set(chord, annotationPoint(entry, drawing, inverse, chord));
      const below = entry.hand === "left";
      const key = [chord.id, below, group.change === "removed"].join(":");
      if (!fingerings.has(key)) fingerings.set(key, { chord, below, point: chordPoints.get(chord), digits: [] });
      const digit = { entry, point };
      fingerings.get(key).digits.push(digit);
      marks.push({ entry, point, digit });
    }
    return { group, marks };
  });
  const selectedPoints = selected.map(target => annotationPoint(
    { target: target.id, staff: target.staff, offset: target.offset }, drawing, inverse,
  )).filter(Boolean);
  const overlay = annotationElement(drawing, "g", { class: "reader-annotations" });
  const occupied = new Map();
  // Verovio's definition-scale space uses 180 units between staff lines.
  for (const { group, marks } of pageGroups) {
    if (!marks.length) continue;
    const color = group.change === "added" ? "#197443" : group.change === "removed" ? "#aa302c" : group.color;
    const layer = annotationElement(overlay, "g", { "data-group": group.id, color, class: "reader-annotation-group" });
    if (group.change) layer.setAttribute("data-change", group.change);
    if (group.description) annotationElement(layer, "title", {}, group.description);
    if (group.type === "box" || group.type === "melody_trace") {
      const systems = new Map();
      for (const { point } of marks) {
        if (!systems.has(point.system)) systems.set(point.system, []);
        systems.get(point.system).push(point);
      }
      for (const points of systems.values()) {
        const box = annotationUnion(points);
        if (group.type === "box") annotationElement(layer, "rect", {
          x: box.x - 100, y: box.y - 105, width: box.w + 200, height: box.h + 210, rx: 90,
          fill: "none", stroke: "currentColor", "stroke-width": 34,
        });
        else if (points.length === 1) annotationElement(layer, "circle", {
          cx: box.cx, cy: box.cy, r: 140, fill: "currentColor", opacity: .38,
        });
        else annotationElement(layer, "path", {
          d: annotationCurve(points), stroke: "currentColor", opacity: .42, fill: "none",
          "stroke-width": 210, "stroke-linecap": "round",
        });
      }
      continue;
    }
    for (const { entry, point, digit } of marks) {
      if (digit) {
        digit.layer = layer;
        digit.removed = group.change === "removed";
        continue;
      }
      if (group.type === "warning" && entry.circle) annotationElement(layer, "ellipse", {
        cx: point.cx, cy: point.cy, rx: point.w / 2 + 52, ry: point.h / 2 + 55,
        fill: "none", stroke: "currentColor", "stroke-width": 29,
      });
      const value = group.type === "fingering" ? entry.digit : group.type === "text" ? entry.text : entry.accidental;
      if (!value) continue;
      const below = entry.placement === "below" || (group.type === "fingering" && entry.hand === "left");
      const key = [Math.round(point.cx / 120), Math.round(point.cy / 180), below].join(":");
      const offset = occupied.get(key) ?? 0;
      const isText = group.type === "text";
      const fontSize = isText ? textSize / scale : group.type === "fingering" ? fingeringSize / scale : 175;
      const lines = isText ? value.split(/\r\n?|\n|\\n/) : [value];
      const lineHeight = fontSize * 1.2;
      const height = (lines.length - 1) * lineHeight;
      occupied.set(key, offset + height + Math.max(230, lineHeight));
      const warning = group.type === "warning";
      const x = warning ? point.x - 135 : point.cx;
      const y = below ? point.y + point.h + Math.max(235, fontSize + 45) + offset : point.y - 120 - offset - height;
      const text = annotationElement(layer, "text", {
        x,
        y: warning ? point.cy + 55 : y,
        fill: "currentColor", "font-family": isText ? textFont : "system-ui, sans-serif", "font-size": fontSize,
        "text-anchor": "middle", "font-weight": 650, "xml:space": "preserve",
        "text-decoration": group.change === "removed" ? "line-through" : "none",
      }, lines.length === 1 ? value : undefined);
      if (lines.length > 1) {
        for (const [line, content] of lines.entries()) {
          annotationElement(text, "tspan", { x, y: y + line * lineHeight }, content);
        }
      }
    }
  }
  const fontSize = fingeringSize / scale;
  const lineHeight = fontSize * 1.1;
  const chordLanes = new Map();
  for (const { chord, below, point, digits } of fingerings.values()) {
    // Keep the digits in the same high-to-low order as the chord's noteheads.
    digits.sort((a, b) => a.point.cy - b.point.cy);
    const lane = [chord.id, below].join(":");
    const offset = chordLanes.get(lane) ?? 0;
    chordLanes.set(lane, offset + digits.length * lineHeight);
    const y = below ? point.y + point.h + fontSize + 80 + offset
      : point.y - 100 - (digits.length - 1) * lineHeight - offset;
    for (const [index, digit] of digits.entries()) {
      annotationElement(digit.layer, "text", {
        x: point.cx, y: y + index * lineHeight, "data-chord": chord.id, "data-note": digit.entry.target,
        fill: "currentColor", "font-family": "system-ui, sans-serif", "font-size": fontSize,
        "text-anchor": "middle", "font-weight": 650, "text-decoration": digit.removed ? "line-through" : "none",
      }, digit.entry.digit);
    }
  }
  if (overlay.childElementCount) {
    item.node.classList.add("has-reader-annotations");
    const pageBounds = item.node.firstElementChild.getBoundingClientRect();
    const marksBounds = overlay.getBoundingClientRect();
    item.node.style.marginTop = Math.max(0, Math.ceil(pageBounds.top - marksBounds.top)) + "px";
    item.node.style.marginBottom = Math.max(0, Math.ceil(marksBounds.bottom - pageBounds.bottom)) + "px";
  }
  const selection = annotationElement(overlay, "g", { class: "reader-annotation-selection", "pointer-events": "none" });
  for (const point of selectedPoints) {
    annotationElement(selection, "rect", {
      x: point.cx - Math.max(110, point.w / 2 + 42), y: point.y - 45, width: Math.max(220, point.w + 84),
      height: point.h + 90, rx: 55, fill: "#3b75e6", opacity: .24,
    });
  }
}

function drawReaderAnnotationPages() {
  for (const item of scoreViewport.items) if (item.node.firstElementChild) drawReaderAnnotationPage(item);
}

async function locateReaderAnnotation(target, group, removed = false) {
  const location = ++readerAnnotationLocation;
  const version = scoreViewerRenderVersion;
  const page = await withRenderedScore(() => vrvWorker.execute("annotationElementPage", [target]));
  if (!page || location !== readerAnnotationLocation || version !== scoreViewerRenderVersion) return;
  await showScoreViewportPage(page, false);
  const item = await requestScoreViewportPage(page);
  if (location !== readerAnnotationLocation || version !== scoreViewerRenderVersion) return;
  const element = Array.from(item?.node.querySelectorAll(readerAnnotationSelector) ?? []).find(node => node.id === target);
  const system = element?.closest(".system");
  if (system) centerScoreViewportSystem(system);
  const layer = Array.from(item?.node.querySelectorAll(".reader-annotation-group") ?? []).find(node =>
    node.dataset.group === group && (node.dataset.change === "removed") === removed);
  if (!layer) return;
  document.querySelectorAll(".reader-annotation-focus").forEach(node => node.remove());
  const marks = Array.from(layer.children).filter(node => node instanceof SVGGraphicsElement);
  for (const mark of marks) {
    const { x, y, width, height } = mark.getBBox();
    const halo = annotationElement(layer, "rect", {
      class: "reader-annotation-focus",
      x: x - 70, y: y - 70, width: width + 140, height: height + 140, rx: 65,
    });
    layer.prepend(halo);
    halo.addEventListener("animationend", () => halo.remove(), { once: true });
  }
}

function connectReaderAnnotations() {
  const scroller = scoreScroller();
  let drag = null;
  let ignoreClick = false;
  const selectionBox = document.createElement("div");
  selectionBox.className = "reader-annotation-drag";
  const hit = event => {
    const element = event.target.closest(readerAnnotationSelector);
    if (!element || !readerAnnotationView.targets[element.id]) return null;
    if (readerAnnotationView.tool === "text" && element.matches(".note")) {
      return element.closest("g.chord[id]") ?? element;
    }
    return element.matches(".measure") ? null : element;
  };
  scroller.addEventListener("click", event => {
    if (ignoreClick) { ignoreClick = false; return; }
    const mark = event.target.closest(".reader-annotations [data-group]");
    const target = event.target.closest(readerAnnotationSelector);
    let group = mark?.dataset.group;
    if (!group && target && !event.shiftKey) {
      const chord = target.closest("g.chord[id]");
      const measure = target.closest("g.measure[id]");
      const ids = new Set([target.id, chord?.id]);
      const direct = readerAnnotationView.groups.find(group => group.items.some(item => ids.has(item.target)));
      const chordFingering = chord && target.closest(".scoreviewer-page")
        ?.querySelector(`.reader-annotations [data-chord="${CSS.escape(chord.id)}"]`)?.closest("[data-group]");
      const address = readerAnnotationView.targets[target.id];
      const atBeat = measure && address?.beat !== undefined && readerAnnotationView.groups.find(group => group.items.some(item =>
        item.target === measure.id && item.offset === address.beat && item.staff === address.staff));
      group = direct?.id ?? chordFingering?.dataset.group ?? atBeat?.id;
    }
    const element = readerAnnotationView.editing && readerAnnotationView.tool ? hit(event) : null;
    if (!group && !element) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (group) emitScoreViewerMessage("annotation-group", { id: group });
    else emitScoreViewerMessage("annotation-pick", { ids: [element.id], toggle: true });
  }, true);

  scroller.addEventListener("pointerdown", event => {
    ignoreClick = false;
    if (!readerAnnotationView.editing || readerAnnotationView.tool !== "box" ||
        event.pointerType !== "mouse" || event.button !== 0 || !event.target.closest(".scoreviewer-page")) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  });
  scroller.addEventListener("pointermove", event => {
    if (!drag || !(event.buttons & 1)) return;
    const left = Math.min(drag.x, event.clientX), top = Math.min(drag.y, event.clientY);
    const width = Math.abs(drag.x - event.clientX), height = Math.abs(drag.y - event.clientY);
    if (!selectionBox.isConnected && Math.max(width, height) < 5) return;
    if (!selectionBox.isConnected) {
      scroller.setPointerCapture(drag.id);
      document.body.append(selectionBox);
    }
    Object.assign(selectionBox.style, { left: left + "px", top: top + "px", width: width + "px", height: height + "px" });
  });
  scroller.addEventListener("pointerup", event => {
    if (!drag || drag.id !== event.pointerId) return;
    drag = null;
    if (!selectionBox.isConnected) return;
    const rect = selectionBox.getBoundingClientRect();
    selectionBox.remove();
    ignoreClick = true;
    const ids = Array.from(scroller.querySelectorAll("g.note[id]")).filter(note => {
      if (!readerAnnotationView.targets[note.id]) return false;
      const box = (note.querySelector(".notehead") ?? note).getBoundingClientRect();
      return box.width > 0 && box.height > 0 && box.left <= rect.right && box.right >= rect.left &&
        box.top <= rect.bottom && box.bottom >= rect.top;
    }).map(note => note.id);
    if (ids.length) emitScoreViewerMessage("annotation-pick", { ids, toggle: false });
  });
  scroller.addEventListener("pointercancel", () => { drag = null; selectionBox.remove(); });
}
