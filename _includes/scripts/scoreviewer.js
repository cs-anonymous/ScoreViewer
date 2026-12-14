const scoreViewerParams = new URLSearchParams(window.location.search);
const scoreViewerEmbedded = scoreViewerParams.get("scoreviewer") === "1";
const scoreViewerMelody = scoreViewerEmbedded && scoreViewerParams.get("workspace") === "melody";
const scoreViewerOmr = scoreViewerEmbedded && scoreViewerParams.get("workspace") === "omr";
const scoreViewportSourceSync = scoreViewerEmbedded && [null, "reader"].includes(scoreViewerParams.get("workspace"));
let updatingScoreViewerSource = false;
const scoreViewerOptions = {breaks: "source", zoom: 42, readingMode: "scroll", pagesPerRow: 1, compactSource: false};
let scoreViewerPage = {page: 0, pages: 0};
let scoreViewerRender = Promise.resolve(false);
let scoreViewerRenderVersion = 0;
let scoreViewerRenderError = "";
let melodyScoreVersion = 0;
let melodyScore = Promise.resolve(null);
let compactEditorText;
let standardEditorText;
const reviewMarkers = [];
const reviewWidgets = [];

// Keep the embedded engraving and editor in sync without reloading the score.
// frameElement is only available to same-origin frames.
if ((scoreViewportSourceSync || scoreViewerOmr) && window.frameElement) {
  const host = window.frameElement.ownerDocument.documentElement;
  const syncTheme = () => {
    document.documentElement.dataset.theme = host.dataset.theme === "light" ? "light" : "dark";
  };
  syncTheme();
  const observer = new MutationObserver(syncTheme);
  observer.observe(host, { attributes: true, attributeFilter: ["data-theme"] });
  window.addEventListener("pagehide", event => {
    if (!event.persisted) observer.disconnect();
  });
}

function clearScoreReview() {
  if (!reviewMarkers.length && !reviewWidgets.length) return;
  for (const marker of reviewMarkers.splice(0)) EDITOR.session.removeMarker(marker);
  for (const widget of reviewWidgets.splice(0)) EDITOR.session.widgetManager.removeLineWidget(widget);
  EDITOR.setReadOnly(false);
}

function showScoreReview(changes) {
  clearScoreReview();
  const session = EDITOR.session;
  const length = session.getLength();
  const manager = session.widgetManager ?? new (ace.require("ace/line_widgets").LineWidgets)(session);
  if (!manager.editor) manager.attach(EDITOR);
  for (const change of changes) {
    const row = Math.min(change.row, length - 1);
    if (change.added) {
      const end = Math.min(row + change.added - 1, length - 1);
      reviewMarkers.push(session.addMarker(new Range(row, 0, end, 1), "scoreviewer-review-added", "fullLine", false));
    } else {
      const element = document.createElement("div");
      element.className = "scoreviewer-review-removed";
      element.textContent = change.removed.split("\n").map(line => "− " + line).join("\n");
      reviewWidgets.push(manager.addLineWidget({
        row: Math.max(0, Math.min(change.row - 1, length - 1)),
        el: element,
        fixedWidth: true,
      }));
    }
  }
  if (changes.length) {
    EDITOR.setReadOnly(true);
    EDITOR.scrollToLine(changes[0].row, true, false);
  }
}

function normalizeScoreViewerSource(text) {
  const source = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const first = source.split("\n").find(line => line.trim() && !line.startsWith("!"));
  if (!first || !first.split("\t").every(field => /^\*clef\S+$/.test(field))) return source;
  return ScoreViewerTranscoda.prepareHumdrum(source, "transcoda").text;
}

function scoreViewerSourceText() {
  const text = EDITOR.getValue();
  if (!scoreViewerOptions.compactSource) return text;
  if (text !== compactEditorText) {
    compactEditorText = text;
    standardEditorText = ScoreViewerTranscoda.expandNotation(text);
  }
  return standardEditorText;
}

function scoreViewerSourceLine(row) {
  if (!scoreViewerOptions.compactSource) return EDITOR.session.getLine(row);
  return scoreViewerSourceText().split("\n")[row] ?? "";
}

function writeScoreViewerSource(text, row) {
  const source = scoreViewerOptions.compactSource ? ScoreViewerTranscoda.compactNotation(text) : text;
  updatingScoreViewerSource = true;
  try {
    EDITOR.setValue(source, -1);
    EDITOR.session.getUndoManager().reset();
    if (row !== undefined) EDITOR.gotoLine(row + 1);
  } finally {
    updatingScoreViewerSource = false;
  }
}

function emitScoreViewerMessage(type, payload = {}) {
  if (scoreViewerEmbedded && window.parent !== window) {
    window.parent.postMessage({type: "scoreviewer:" + type, ...payload}, window.location.origin);
  }
}

async function withRenderedScore(action) {
  let pending;
  let rendered;
  do {
    pending = scoreViewerRender;
    rendered = await pending;
  } while (pending !== scoreViewerRender);
  if (!rendered) throw new Error(scoreViewerRenderError || "Open a valid score first.");
  return action();
}

function reportScoreViewerRender(result) {
  scoreViewerRenderError = "";
  scoreViewerPage = {page: result.page, pages: result.pages, spread: scoreViewport.spread};
  vrvWorker.page = result.page || 1;
  vrvWorker.pageCount = result.pages;
  const issues = result.rhythmIssues ?? [];
  EDITOR.session.setAnnotations(issues.map(issue => ({
    row: issue.line - 1, column: 0, text: issue.message, type: "error",
  })));
  emitScoreViewerMessage("rhythm", {issues});
  emitScoreViewerMessage("rendered", scoreViewerPage);
}

function clearScoreViewerRender() {
  EDITOR.session.clearAnnotations();
  emitScoreViewerMessage("rhythm", {issues: []});
  scoreViewerRenderVersion++;
  scoreViewerRender = Promise.resolve(false);
  setScoreViewportPlaybackFollowing(false);
  clearScoreViewportCursor();
  document.querySelector("#output").replaceChildren();
  scoreViewport.items = [];
  scoreViewport.timed = [];
  scoreViewport.timemap = Promise.resolve([]);
  scoreViewport.pendingFollow = null;
  scoreViewport.timelines.clear();
  scoreViewport.sourcePositions.clear();
  document.body.classList.remove("invalid");
  reportScoreViewerRender({page: 0, pages: 0});
}

function setScoreViewerTags(tags) {
  const unique = new Map();
  for (const item of tags) {
    const tag = item.trim();
    if (!tag || /[,\r\n]/.test(tag)) continue;
    if (!unique.has(tag.toLowerCase())) unique.set(tag.toLowerCase(), tag);
  }
  const session = EDITOR.session;
  const tagLine = unique.size ? "!!!LAB: " + [...unique.values()].join(", ") + "\n" : "";
  const lines = session.getDocument().getAllLines();
  const existing = lines.flatMap((line, row) => /^!!!LAB:/i.test(line) ? [row] : []);
  EDITOR.startOperation();
  updatingScoreViewerSource = true;
  try {
    for (const row of existing.reverse()) {
      if (row < session.getLength() - 1) session.remove(new Range(row, 0, row + 1, 0));
      else session.remove(new Range(row, 0, row, session.getLine(row).length));
    }
    if (tagLine) session.insert({row: 0, column: 0}, tagLine);
  } finally {
    updatingScoreViewerSource = false;
    EDITOR.endOperation();
  }
  scoreViewerEditorChanged();
  return scoreViewerSourceText();
}

function connectScoreViewer() {
  if (scoreViewerEmbedded) {
    document.body.classList.add("scoreviewer-embedded");
    if (scoreViewerOmr) document.body.classList.add("scoreviewer-omr");
    if (scoreViewerOmr || scoreViewportSourceSync) {
      document.body.classList.add("scoreviewer-kern-editor");
      EDITOR.container.style.removeProperty("font-size");
      EDITOR.container.style.removeProperty("font-family");
    } else {
      EDITOR.setOption("fontFamily", "Menlo, 'DejaVu Sans Mono', monospace");
      EDITOR.setFontSize(parseFloat(getComputedStyle(EDITOR.container).fontSize) - 2);
    }
    EDITOR.session.setUseWorker(false);
    connectScoreViewport();
  }
  window.ScoreViewer = {
    getMelodyScore(text, mode) {
      if (!scoreViewerMelody) throw new Error("Open the Melody workspace to engrave a 3D score.");
      melodyScore = prepareMelodyScore(text, mode);
      return melodyScore;
    },
    setAnnotations: options => { if (scoreViewportSourceSync) setReaderAnnotations(options); },
    locateAnnotation: locateReaderAnnotation,
    getText: scoreViewerSourceText,
    getSourceText: () => EDITOR.getValue(),
    normalizeSource: normalizeScoreViewerSource,
    formatSource: ScoreViewerTranscoda.compactNotation,
    formatSourceForEditor: text => scoreViewerOptions.compactSource ? ScoreViewerTranscoda.compactNotation(text) : text,
    showReview: showScoreReview,
    clearReview: clearScoreReview,
    goToSourceLine(line) {
      EDITOR.gotoLine(line, 0, true);
      EDITOR.focus();
    },
    async locate(line, field, note) {
      if (!Number.isInteger(line) || line < 1 || line > EDITOR.session.getLength()) return;
      const row = line - 1;
      const fields = EDITOR.session.getLine(row).split("\t");
      let column = 0;
      if (field && fields[field - 1] !== undefined) {
        column = fields.slice(0, field - 1).reduce((total, token) => total + token.length + 1, 0);
        if (note > 1) column += [...fields[field - 1].matchAll(/\S+/g)][note - 1]?.index ?? 0;
      }
      EDITOR.gotoLine(line, column, true);
      EDITOR.focus();
      await locateScoreSourceRow(row, column);
    },
    open(text, {normalize = true} = {}) {
      clearScoreReview();
      if (scoreViewportSourceSync) setReaderAnnotations();
      const source = normalize ? normalizeScoreViewerSource(text) : text;
      if (typeof midiPlayer_progress !== "undefined" && midiPlayer_progress) stop();
      FILEINFO = {};
      ShowingIndex = false;
      CursorNote = null;
      RestoreCursorNote = null;
      writeScoreViewerSource(source);
      updateEditorMode();
      setScoreViewportPlaybackFollowing(false);
      clearScoreViewportCursor();
      scoreViewport.pendingFollow = null;
      scoreViewport.milliseconds = 0;
      vrvWorker.page = 1;
      document.querySelector("#output-container").scrollTop = 0;
      displayNotation(1, true);
      return scoreViewerSourceText();
    },
    setTags: setScoreViewerTags,
    getMidi: () => scoreViewerMelody
      ? melodyScore.then(score => score?.getMidi())
      : withRenderedScore(() => vrvWorker.renderToMidi()),
    getTimemap: () => scoreViewerMelody
      ? melodyScore.then(score => score?.timemap)
      : withRenderedScore(() => scoreViewerEmbedded ? scoreViewport.timemap : vrvWorker.renderToTimemap()),
    getPerformanceScoreNotes: () => scoreViewerMelody
      ? melodyScore.then(score => score?.getPerformanceScoreNotes())
      : withRenderedScore(() => vrvWorker.execute("getPerformanceScoreNotes", [])),
    getElementsAtTime: milliseconds => withRenderedScore(() => vrvWorker.getElementsAtTime(milliseconds)),
    getPage: () => ({...scoreViewerPage}),
    setOmrKernWidth(percent) {
      if (!scoreViewerOmr || !Number.isFinite(percent)) return;
      const width = Math.max(0, Math.min(70, percent));
      document.body.style.setProperty("--omr-kern-width", width + "%");
      const input = document.querySelector("#input");
      input.inert = width === 0;
      input.style.visibility = width === 0 ? "hidden" : "";
      if (width > 0) EDITOR.resize();
      updateScoreViewportSizes();
    },
    followTime: followScoreViewport,
    setPlaybackFollowing: setScoreViewportPlaybackFollowing,
    goToPage: (page, {notifyPosition = true} = {}) => withRenderedScore(() => {
      if (scoreViewerEmbedded) return showScoreViewportPage(page, notifyPosition);
      const version = scoreViewerRenderVersion;
      return vrvWorker.execute("renderScoreViewerPage", [Math.trunc(Number(page)) || 1]).then(result => {
        if (version !== scoreViewerRenderVersion) return {...scoreViewerPage};
        showScoreViewerSvg(document.querySelector("#output"), result.svg, result.page);
        document.querySelector("#output-container").scrollTop = 0;
        reportScoreViewerRender(result);
        verovioCallback(result.svg);
        return {...scoreViewerPage};
      });
    }),
    setOptions({showSource, sourceOnly, compactSource, breaks, zoom, readingMode, pagesPerRow, paper, fontSize, editorFontSize,
      readerSplit, readerStacked} = {}) {
      let changed = false;
      let viewportChanged = false;
      if (scoreViewerEmbedded && typeof compactSource === "boolean" && compactSource !== scoreViewerOptions.compactSource) {
        const text = scoreViewerSourceText();
        const {row} = EDITOR.getCursorPosition();
        scoreViewerOptions.compactSource = compactSource;
        document.body.classList.toggle("scoreviewer-compact-source", compactSource);
        writeScoreViewerSource(text, row);
      }
      if (scoreViewerEmbedded && typeof sourceOnly === "boolean") {
        document.body.classList.toggle("scoreviewer-source-only", sourceOnly);
      }
      if (scoreViewportSourceSync && Number.isFinite(readerSplit)) {
        document.body.classList.add("scoreviewer-managed-reader");
        document.body.classList.toggle("scoreviewer-reader-stacked", Boolean(readerStacked));
        document.body.style.setProperty("--reader-split-size", readerSplit + "%");
        InputVisible = Boolean(showSource);
        document.body.classList.toggle("scoreviewer-source-hidden", !InputVisible);
        if (InputVisible) EDITOR.resize();
      } else if (typeof showSource === "boolean" && showSource !== InputVisible) {
        if (!showSource) {
          const input = document.querySelector("#input");
          input.style.width = (input.clientWidth || Math.min(400, window.innerWidth * 0.42)) + "px";
        }
        toggleTextVisibility(true);
        document.body.classList.toggle("scoreviewer-source-hidden", !showSource);
        changed = true;
      }
      if (typeof sourceOnly === "boolean") EDITOR.resize();
      if (["source", "auto", "line", "none"].includes(breaks) && scoreViewerOptions.breaks !== breaks) {
        scoreViewerOptions.breaks = breaks;
        changed = true;
      }
      if (Number.isFinite(zoom)) {
        const scale = Math.max(20, Math.min(100, zoom));
        if (scoreViewerOptions.zoom !== scale) {
          scoreViewerOptions.zoom = scale;
          viewportChanged = true;
        }
      }
      if (["scroll", "page"].includes(readingMode) && scoreViewerOptions.readingMode !== readingMode) {
        scoreViewerOptions.readingMode = readingMode;
        viewportChanged = true;
      }
      if (Number.isInteger(pagesPerRow) && pagesPerRow >= 1 && pagesPerRow <= 4 &&
        scoreViewerOptions.pagesPerRow !== pagesPerRow) {
        scoreViewerOptions.pagesPerRow = pagesPerRow;
        viewportChanged = true;
      }
      if (["light", "warm", "dark", "white", "sepia"].includes(paper)) document.body.dataset.paper = paper;
      const size = fontSize ?? editorFontSize;
      if (Number.isFinite(size)) EDITOR.setFontSize(Math.max(10, Math.min(28, size)));
      if (changed) displayNotation();
      else if (viewportChanged && scoreViewerEmbedded) applyScoreViewportMode();
    },
    setPlayingNotes(ids = []) {
      for (const element of document.querySelectorAll("#output .scoreviewer-playing")) {
        element.classList.remove("scoreviewer-playing");
      }
      for (const id of ids) document.getElementById(id)?.classList.add("scoreviewer-playing");
    },
  };
  emitScoreViewerMessage("ready");
}

function scoreViewerEditorChanged() {
  if (updatingScoreViewerSource) return;
  const source = EDITOR.getValue();
  try {
    const normalized = normalizeScoreViewerSource(source);
    if (normalized !== source) {
      writeScoreViewerSource(normalized);
    }
  } catch {
    // Keep incomplete Transcoda text editable while the user repairs it.
  }
  monitorNotationUpdating();
  emitScoreViewerMessage("change");
}

if (scoreViewerEmbedded) {
  window.addEventListener("keydown", event => {
    if (scoreViewerOptions.readingMode === "page" && ["ArrowLeft", "ArrowRight"].includes(event.code) &&
      !event.ctrlKey && !event.metaKey && !event.altKey &&
      !event.target.closest("input, textarea, button, select, [contenteditable]")) {
      event.preventDefault();
      event.stopImmediatePropagation();
      const {start, columns} = scorePageRow(scoreViewport.preferredPage);
      void showScoreViewportPage(start + 1 + (event.code === "ArrowRight" ? columns : -columns));
      return;
    }
    if (event.code === "Space" && !event.ctrlKey && !event.metaKey && !event.altKey &&
      !event.target.closest("input, textarea, button, select, [contenteditable]")) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (!event.repeat) emitScoreViewerMessage("play");
      return;
    }
    if (event.code === "KeyS" && (event.ctrlKey || event.metaKey) && !event.altKey) {
      event.preventDefault();
      event.stopImmediatePropagation();
      emitScoreViewerMessage("save");
    }
  }, true);
}

function applyScoreViewerLayout(options, data, breaks = scoreViewerOptions.breaks) {
  configureScoreLayout(options, data, breaks, scoreViewerEmbedded, scoreViewerOmr);
}

async function prepareMelodyScore(text, mode = "pages") {
  const version = ++melodyScoreVersion;
  const checkVersion = () => {
    if (version !== melodyScoreVersion) throw new DOMException("The score changed.", "AbortError");
  };
  let source = normalizeScoreViewerSource(text);
  const options = humdrumToSvgOptions();
  applyScoreViewerLayout(options, source, mode === "line" ? "none" : "source");
  if (mode === "line") {
    // Keep line numbers stable so existing performance alignments still identify the same notes.
    source = source.replace(/^!!!verovio(?:-\S*)?:[^\S\n]*(?:breaks|pageWidth|adjustPageWidth|adjustPageHeight)[^\S\n].*$/gm, "!!");
    options.adjustPageWidth = true;
    options.adjustPageHeight = true;
  }
  if (!source.endsWith("\n")) source += "\n";
  const layout = mode === "pages" ? scoreViewerLayout(source) : null;
  const first = await vrvWorker.renderData(validateOptions(options), source, 1, true, true);
  checkVersion();
  const run = (method, ...args) => {
    checkVersion();
    return vrvWorker.execute(method, args).then(result => {
      checkVersion();
      return result;
    });
  };
  const timemap = await run("scoreViewerTimemap");
  let anchor;
  let page;
  const active = new Set();
  const events = timemap.map(event => {
    for (const id of event.off ?? []) active.delete(id);
    for (const id of event.on ?? []) active.add(id);
    anchor = event.on?.[0] ?? event.restsOn?.[0] ?? event.measureOn
      ?? (page === event.page ? anchor : undefined);
    page = event.page;
    return {...event, anchor, active: [...active]};
  });
  let midi;
  let notes;
  return {
    mode,
    pageCount: first.pages,
    timemap,
    events,
    getMidi: () => midi ??= run("renderToMidi"),
    getPerformanceScoreNotes: () => notes ??= run("getPerformanceScoreNotes"),
    async getPage(number) {
      if (!Number.isInteger(number) || number < 1 || number > first.pages) {
        throw new RangeError("There is no score page " + number + ".");
      }
      checkVersion();
      const page = number === 1 ? first : await run("renderScoreViewerPage", number);
      return prepareMelodyPage(page.svg, number, layout, mode === "line");
    },
  };
}

function prepareMelodyPage(source, number, layout, singleLine) {
  const svg = parseScoreViewerSvg(source);
  const host = document.createElement("div");
  host.style.cssText = "position:absolute;left:0;top:0;visibility:hidden;pointer-events:none;";
  host.append(svg);
  document.body.append(host);
  try {
    const drawing = svg.querySelector("svg.definition-scale");
    if (drawing && Number.isFinite(layout?.layout?.pageHeight) && Number.isFinite(layout.tenthsScale)) {
      placeScoreViewerCredits(svg, drawing, layout, number);
    }
    if (drawing) fitScoreViewerDrawing(svg, drawing, singleLine);
    const width = parseFloat(svg.getAttribute("width"));
    const height = parseFloat(svg.getAttribute("height"));
    if (!(width > 0 && height > 0)) throw new Error("Verovio did not provide the score dimensions.");
    svg.setAttribute("viewBox", [0, 0, width, height].join(" "));
    const inverse = svg.getScreenCTM().inverse();
    const anchors = Object.create(null);
    const center = (element, horizontal = 0.5) => {
      const box = element.getBBox();
      const point = new DOMPoint(box.x + box.width * horizontal, box.y + box.height / 2);
      return point.matrixTransform(inverse.multiply(element.getScreenCTM()));
    };
    for (const system of svg.querySelectorAll("g.system")) {
      const {y: systemY} = center(system);
      const staffIndex = new Map();
      for (const measure of system.querySelectorAll("g.measure")) {
        [...measure.querySelectorAll(":scope > g.staff")].forEach((staff, index) => staffIndex.set(staff, index));
      }
      for (const element of system.querySelectorAll("g.note[id], g.rest[id], g.mRest[id], g.multiRest[id], g.measure[id]")) {
        const head = element.querySelector(".notehead") ?? element;
        const {x, y} = center(head, element.classList.contains("measure") ? 0 : 0.5);
        if (Number.isFinite(x) && Number.isFinite(y)) {
          anchors[element.id] = {x, y, systemY, staff: staffIndex.get(element.closest("g.staff"))};
        }
      }
    }
    return {svg: new XMLSerializer().serializeToString(svg), width, height, anchors};
  } finally {
    host.remove();
  }
}

function parseScoreViewerSvg(source) {
  const svg = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
  if (svg.localName !== "svg") throw new Error("Verovio did not produce valid SVG.");
  svg.querySelectorAll("script, foreignObject, iframe, object, embed, animate, set").forEach(node => node.remove());
  for (const node of [svg, ...svg.querySelectorAll("*")]) {
    for (const attr of [...node.attributes]) {
      if (/^on/i.test(attr.name) || (attr.localName === "href" && !attr.value.startsWith("#"))) {
        node.removeAttributeNode(attr);
      }
    }
  }
  return svg;
}

function showScoreViewerSvg(output, source, page = vrvWorker.page || 1) {
  const svg = parseScoreViewerSvg(source);
  output.replaceChildren(svg);

  const data = scoreViewerLayout(getTextFromEditorRaw());
  const drawing = svg.querySelector("svg.definition-scale");
  if (!drawing) return;
  if (Number.isFinite(data?.layout?.pageHeight) && Number.isFinite(data.tenthsScale) &&
    (!scoreViewerEmbedded || scoreViewerOptions.breaks === "source")) {
    placeScoreViewerCredits(svg, drawing, data, page);
  }
  if (scoreViewerEmbedded) fitScoreViewerDrawing(svg, drawing);
}

function placeScoreViewerCredits(svg, drawing, data, page) {
  const units = 10 * data.tenthsScale;
  const content = drawing.querySelector("g.page-margin");
  const staff = content?.querySelector(".system .staff > path");
  const topDistance = data.topDistances?.[page - 1];
  let clearance = 0;
  for (const credit of Array.isArray(data.credits) ? data.credits : []) {
    if (credit?.page !== page || !Array.isArray(credit.words)) continue;
    const anchor = credit.words[0];
    if (!Number.isFinite(anchor?.x) || !Number.isFinite(anchor?.y)) continue;
    const group = document.createElementNS(svg.namespaceURI, "g");
    group.setAttribute("class", "scoreviewer-credit");
    group.setAttribute("fill", "currentColor");
    let x = anchor.x * units;
    let y = data.layout.pageHeight * 10 - anchor.y * units;
    for (const word of credit.words) {
      if (typeof word?.text !== "string") continue;
      if (Number.isFinite(word.x)) x = word.x * units;
      if (Number.isFinite(word.y)) y = data.layout.pageHeight * 10 - word.y * units;
      const fontSize = (Number.isFinite(word.size) && word.size > 0 ? word.size : 12) * 254 / 7.2;
      const align = word.justify || anchor.justify;
      const valign = word.valign || anchor.valign;
      for (const line of word.text.trimEnd().split("\n")) {
        const text = document.createElementNS(svg.namespaceURI, "text");
        text.setAttribute("x", x);
        text.setAttribute("y", y);
        text.setAttribute("font-size", fontSize);
        text.setAttribute("font-family", word.family ? word.family + ", serif" : "Georgia, serif");
        text.setAttribute("font-weight", word.bold ? "bold" : "normal");
        text.setAttribute("font-style", word.italic ? "italic" : "normal");
        text.setAttribute("text-anchor", align === "center" ? "middle" : align === "right" ? "end" : "start");
        text.setAttribute("dominant-baseline", valign === "top" ? "hanging" : valign === "middle" ? "central" : "alphabetic");
        text.textContent = line;
        group.append(text);
        y += fontSize * 1.2;
      }
    }
    drawing.append(group);
    if (anchor.y * units > data.layout.pageHeight * 5) {
      const box = group.getBBox();
      clearance = Math.max(clearance, box.y + box.height + units * 24);
    }
  }
  if (!staff) return;
  const transforms = content.transform.baseVal;
  const pageMargin = transforms.numberOfItems ? transforms.getItem(0).matrix : {e: 0, f: 0};
  const box = content.getBBox();
  if (scoreViewerEmbedded) {
    const move = Math.max(0, clearance - pageMargin.f - box.y);
    if (move > 0) content.setAttribute("transform", (content.getAttribute("transform") ?? "") + " translate(0," + move + ")");
    return;
  }
  const top = staff.getBBox().y;
  const marginBottom = (data.layout.pageMarginBottom ?? 40) * 10;
  const targetTop = Number.isFinite(topDistance) ? topDistance * units - top + box.y : box.y;
  const contentTop = Math.max(0, targetTop, clearance - pageMargin.f);
  const height = data.layout.pageHeight * 10 - marginBottom - pageMargin.f - contentTop;
  if (!box.height || height <= 0) return;
  const scale = Math.min(1, height / box.height);
  const center = (data.layout.pageWidth * 5 - pageMargin.e) * (1 - scale);
  const offset = contentTop - box.y * scale;
  content.setAttribute("transform", (content.getAttribute("transform") ?? "") +
    " translate(" + center + "," + offset + ") scale(" + scale + ")");
}

function fitScoreViewerDrawing(svg, drawing, singleLine = false) {
  const view = drawing.viewBox.baseVal;
  const bounds = drawing.getBBox();
  const width = parseFloat(svg.getAttribute("width"));
  if (!view.width || !bounds.height || !Number.isFinite(width)) return;
  const inset = Math.max(120, Math.min(view.width, singleLine ? 21000 : Infinity) * .014);
  const left = Math.min(view.x, bounds.x - inset);
  const right = Math.max(view.x + view.width, bounds.x + bounds.width + inset);
  const top = bounds.y - inset;
  const bottom = bounds.y + bounds.height + inset;
  const scale = width / view.width;
  drawing.setAttribute("viewBox", [left, top, right - left, bottom - top].join(" "));
  svg.setAttribute("width", Math.round((right - left) * scale) + "px");
  svg.setAttribute("height", Math.round((bottom - top) * scale) + "px");
}
