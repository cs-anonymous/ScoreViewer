const scoreViewport = {
  items: [],
  timed: [],
  timemap: Promise.resolve([]),
  timelines: new Map(),
  spread: 1,
  preferredPage: 1,
  milliseconds: 0,
  positionFrame: 0,
  suppressScroll: 0,
  lastFollow: "",
  followSystem: null,
  latestPlayback: null,
  playbackFollowing: false,
  manualBrowsing: false,
  gestureMoving: false,
  resumeTimer: 0,
  geometryFrame: 0,
  pendingFollow: null,
  zoomTimer: 0,
  sourcePositions: new Map(),
  sourceVersion: -1,
  sourceMarker: null,
  sourceRow: -1,
  cursor: null,
};

function scoreSourceRow(id) {
  const line = id?.match(/^[^-]+-L([1-9]\d*)(?:F|$)/)?.[1];
  return line ? Number(line) - 1 : -1;
}

function clearScoreViewportCursor() {
  scoreViewport.cursor?.remove();
  if (scoreViewport.sourceMarker !== null) EDITOR.session.removeMarker(scoreViewport.sourceMarker);
  scoreViewport.sourceMarker = null;
  scoreViewport.sourceRow = -1;
}

function highlightScoreSource(row, center) {
  if (row < 0 || row >= EDITOR.session.getLength()) return;
  if (row !== scoreViewport.sourceRow) {
    if (scoreViewport.sourceMarker !== null) EDITOR.session.removeMarker(scoreViewport.sourceMarker);
    scoreViewport.sourceMarker = EDITOR.session.addMarker(
      new Range(row, 0, row, 1), "scoreviewer-source-cursor", "fullLine", false,
    );
    scoreViewport.sourceRow = row;
  }
  if (center && InputVisible && !EDITOR.isRowFullyVisible(row)) EDITOR.scrollToLine(row, true, false);
}

function placeScoreViewportCursor(element, system) {
  const target = element.querySelector(".notehead") ?? element;
  const bounds = target.getBoundingClientRect();
  const systemBounds = system.getBoundingClientRect();
  const layer = system.parentNode;
  const transform = layer.getScreenCTM();
  if (!bounds.height || !systemBounds.height || !transform?.a) return;
  const x = element.matches(".measure") ? bounds.left : (bounds.left + bounds.right) / 2;
  const inverse = transform.inverse();
  const top = new DOMPoint(x, systemBounds.top).matrixTransform(inverse);
  const bottom = new DOMPoint(x, systemBounds.bottom).matrixTransform(inverse);
  const noteWidth = bounds.width / Math.abs(transform.a);
  const width = element.matches(".measure") ? 210 : Math.max(180, Math.min(420, noteWidth * 1.55));
  const cursor = scoreViewport.cursor ??= document.createElementNS(layer.namespaceURI, "rect");
  cursor.setAttribute("class", "scoreviewer-playback-cursor");
  cursor.setAttribute("aria-hidden", "true");
  cursor.setAttribute("x", top.x - width / 2);
  cursor.setAttribute("y", top.y - 80);
  cursor.setAttribute("width", width);
  cursor.setAttribute("height", bottom.y - top.y + 160);
  cursor.setAttribute("rx", width * .14);
  if (cursor.parentNode !== layer) layer.append(cursor);
}

async function locateScoreSource(event) {
  const {row, column} = EDITOR.renderer.screenToTextCoordinates(event.clientX, event.clientY);
  await locateScoreSourceRow(row, column);
}

async function locateScoreSourceRow(row, column) {
  const line = EDITOR.session.getLine(row);
  if (scoreViewport.sourceVersion !== scoreViewerRenderVersion) {
    try {
      await withRenderedScore(() => scoreViewport.timemap);
    } catch {
      return;
    }
    if (line !== EDITOR.session.getLine(row)) return;
  }
  const positions = scoreViewport.sourcePositions.get(row);
  if (!positions?.length || scoreViewport.sourceVersion !== scoreViewerRenderVersion) return;
  const token = getFieldAndSubtoken(line, column);
  const distance = ({milliseconds}) => Math.abs(milliseconds - scoreViewport.milliseconds);
  const entry = positions.reduce((nearest, item) => distance(item) < distance(nearest) ? item : nearest);
  const field = "L" + (row + 1) + "F" + token.field;
  const exact = field + (token.subspine > 0 ? "S" + token.subspine : "");
  const anchor = entry.ids.find(id => id.endsWith("-" + exact))
    ?? entry.ids.find(id => id.endsWith("-" + field)) ?? entry.ids[0];
  followScoreViewport(entry.milliseconds, {force: true, playing: scoreViewport.playbackFollowing, anchor});
  emitScoreViewerMessage("source-position", {milliseconds: entry.milliseconds, page: entry.page, anchor});
}

function scoreScroller() {
  return document.querySelector("#output-container");
}

function scorePageSpread() {
  return scoreViewerOptions.pagesPerRow;
}

function scorePageRow(page) {
  const number = Math.max(1, Math.min(page, scoreViewport.items.length));
  const columns = scoreViewport.spread;
  const start = Math.floor((number - 1) / columns) * columns;
  return {start, columns};
}

function updateScoreViewportSizes() {
  const output = document.querySelector("#output");
  const scroller = scoreScroller();
  const {start, columns} = scorePageRow(scoreViewport.preferredPage);
  const paneWidth = scroller.clientWidth;
  const gap = columns === 1 ? 0 : Math.max(4, Math.min(14, Math.round(paneWidth * .008)));
  const width = Math.max(1, (paneWidth - gap * (columns - 1)) / columns);
  const zoom = scoreViewerOptions.zoom / 42;
  output.style.setProperty("--score-page-gap", gap + "px");
  if (output.dataset.spread !== String(columns) || !output.children.length && scoreViewport.items.length) {
    output.dataset.spread = String(columns);
    const rows = [];
    for (let offset = 0; offset < scoreViewport.items.length; offset += columns) {
      const row = document.createElement("div");
      row.className = "scoreviewer-row";
      row.append(...scoreViewport.items.slice(offset, offset + columns).map(item => item.node));
      rows.push(row);
    }
    output.replaceChildren(...rows);
  }
  for (const [index, row] of Array.from(output.children).entries()) {
    row.hidden = scoreViewerOptions.readingMode === "page" && index !== start / columns;
  }
  for (const item of scoreViewport.items) {
    const cssWidth = Math.floor(width * zoom);
    item.node.style.width = cssWidth + "px";
    item.node.style.height = Math.round(cssWidth / item.ratio) + "px";
  }
  if (scoreViewportSourceSync && readerAnnotationView.groups.length) drawReaderAnnotationPages();
}

function requestScoreViewportPage(number) {
  const item = scoreViewport.items[number - 1];
  if (!item || item.node.firstElementChild) return Promise.resolve(item);
  if (item.request) return item.request;
  const version = scoreViewerRenderVersion;
  item.request = vrvWorker.execute("renderScoreViewerPage", [number]).then(result => {
    if (version !== scoreViewerRenderVersion || scoreViewport.items[number - 1] !== item) return null;
    mountScoreViewportPage(item, result.svg, number);
    return item;
  }).catch(() => null).finally(() => { item.request = null; });
  return item.request;
}

function mountScoreViewportPage(item, svg, number) {
  showScoreViewerSvg(item.node, svg, number);
  const image = item.node.firstElementChild;
  if (image) {
    const ratio = parseFloat(image.getAttribute("width")) / parseFloat(image.getAttribute("height"));
    if (ratio > 0 && Math.abs(item.ratio - ratio) > .001) {
      item.ratio = ratio;
      updateScoreViewportSizes();
      requestScoreViewportRecenter();
    }
  }
  item.geometry = null;
  if (scoreViewportSourceSync) drawReaderAnnotationPage(item);
}

function requestScoreViewportRecenter() {
  if (!scoreViewport.followSystem || scoreViewport.geometryFrame) return;
  scoreViewport.geometryFrame = requestAnimationFrame(() => {
    scoreViewport.geometryFrame = 0;
    const system = scoreViewport.followSystem;
    if (system?.isConnected && scoreViewport.playbackFollowing && !scoreViewport.manualBrowsing) {
      centerScoreViewportSystem(system);
    }
  });
}

function preloadScoreViewport(page) {
  const {start, columns} = scorePageRow(page);
  const first = Math.max(1, start + 1 - columns);
  const last = Math.min(scoreViewport.items.length, start + columns * 2);
  for (let number = first; number <= last; number++) {
    if (scoreViewerOptions.readingMode === "scroll" || (number > start && number <= start + columns)) {
      void requestScoreViewportPage(number);
    }
  }
}

function resetScoreViewport(result) {
  clearScoreViewportCursor();
  const output = document.querySelector("#output");
  const ratio = scoreViewport.items[result.page - 1]?.ratio || .707;
  scoreViewport.items = Array.from({length: result.pages}, () => {
    const node = document.createElement("div");
    node.className = "scoreviewer-page";
    return {node, ratio};
  });
  scoreViewport.spread = scorePageSpread();
  scoreViewport.preferredPage = result.page;
  scoreViewport.timed = [];
  scoreViewport.timelines = new Map();
  scoreViewport.sourcePositions.clear();
  scoreViewport.lastFollow = "";
  scoreViewport.followSystem = null;
  scoreViewport.suppressScroll = performance.now() + 180;
  output.replaceChildren();
  output.dataset.readingMode = scoreViewerOptions.readingMode;
  output.classList.remove("scoreviewer-center-space");
  updateScoreViewportSizes();
  mountScoreViewportPage(scoreViewport.items[result.page - 1], result.svg, result.page);
  const firstRatio = scoreViewport.items[result.page - 1].ratio;
  for (const item of scoreViewport.items) item.ratio = firstRatio;
  updateScoreViewportSizes();
  preloadScoreViewport(result.page);
  if (scoreViewerOptions.readingMode === "scroll") {
    const node = scoreViewport.items[result.page - 1].node;
    const scroller = scoreScroller();
    scroller.scrollTop = result.page === 1 ? 0 : node.offsetTop;
  }
  const version = scoreViewerRenderVersion;
  scoreViewport.timemap = vrvWorker.execute("scoreViewerTimemap", []).then(timemap => {
    if (version !== scoreViewerRenderVersion) return [];
    setScoreViewportTimemap(timemap);
    scoreViewport.sourceVersion = version;
    const pending = scoreViewport.pendingFollow;
    scoreViewport.pendingFollow = null;
    if (pending) followScoreViewport(...pending);
    else if (scoreViewportSourceSync && scoreViewport.latestPlayback) {
      const [milliseconds, options] = scoreViewport.latestPlayback;
      followScoreViewport(milliseconds, {...options, force: true});
    }
    return timemap;
  }).catch(() => []);
}

function setScoreViewportTimemap(timemap) {
  const grouped = new Map();
  const active = new Set();
  let anchor;
  let page;
  scoreViewport.timed = timemap.map(event => {
    for (const id of event.off ?? []) active.delete(id);
    for (const id of event.on ?? []) active.add(id);
    const ids = [...(event.on ?? []), ...(event.restsOn ?? [])];
    if (!ids.length && event.measureOn) ids.push(event.measureOn);
    if (ids.length) {
      const entries = grouped.get(event.page) ?? [];
      entries.push({milliseconds: event.tstamp, ids});
      grouped.set(event.page, entries);
      anchor = ids[0];
      if (scoreViewportSourceSync) {
        const byRow = new Map();
        for (const id of ids) {
          const row = scoreSourceRow(id);
          if (row < 0) continue;
          if (!byRow.has(row)) byRow.set(row, []);
          byRow.get(row).push(id);
        }
        for (const [row, rowIds] of byRow) {
          if (!scoreViewport.sourcePositions.has(row)) scoreViewport.sourcePositions.set(row, []);
          scoreViewport.sourcePositions.get(row).push({milliseconds: event.tstamp, page: event.page, ids: rowIds});
        }
      }
    } else if (page !== event.page) {
      anchor = undefined;
    }
    page = event.page;
    return {...event, active: [...active], anchor};
  });
  scoreViewport.timelines = grouped;
}

// The vertical coordinate of a system represents a range of musical times.
// Spread the onsets over the system for manual scrolling. Playback follows
// the system itself, so different notes within it keep the same view.
function scoreViewportGeometry(item, page) {
  if (item.geometry) return item.geometry;
  const svg = item.node.firstElementChild;
  if (!svg) return [];
  const entries = scoreViewport.timelines.get(page) ?? [];
  const image = svg.getBoundingClientRect();
  if (!image.height) return [];
  const groups = new Map();
  for (const entry of entries) {
    const target = entry.ids.map(id => svg.getElementById(id)).find(Boolean);
    const system = target?.closest("g.system");
    if (!system) continue;
    const items = groups.get(system) ?? [];
    items.push(entry);
    groups.set(system, items);
  }
  const result = [];
  for (const [system, events] of groups) {
    const bounds = system.getBoundingClientRect();
    if (!bounds.height) continue;
    const top = (bounds.top - image.top) / image.height;
    const height = bounds.height / image.height;
    events.forEach((entry, index) => {
      result.push({time: entry.milliseconds, fraction: top + height * (index + .5) / events.length});
    });
  }
  item.geometry = result.sort((a, b) => a.fraction - b.fraction);
  return item.geometry;
}

function scoreViewportTimeAt(page, fraction) {
  const item = scoreViewport.items[page - 1];
  const entries = scoreViewport.timelines.get(page) ?? [];
  if (!item || !entries.length) return scoreViewport.milliseconds;
  const anchors = scoreViewportGeometry(item, page);
  const first = anchors[0];
  const last = anchors.at(-1);
  if (!first || fraction <= first.fraction) return entries[0].milliseconds;
  if (fraction >= last.fraction) return entries.at(-1).milliseconds;
  const rightIndex = anchors.findIndex(anchor => anchor.fraction >= fraction);
  const left = anchors[rightIndex - 1];
  const right = anchors[rightIndex];
  if (right.fraction <= left.fraction) return left.time;
  const weight = (fraction - left.fraction) / (right.fraction - left.fraction);
  return Math.round(left.time + (right.time - left.time) * weight);
}

function updateScoreViewportPage(page, milliseconds, notifyPosition) {
  const changed = scoreViewerPage.page !== page || scoreViewerPage.spread !== scoreViewport.spread;
  scoreViewport.preferredPage = page;
  scoreViewport.milliseconds = milliseconds;
  scoreViewerPage = {...scoreViewerPage, page, spread: scoreViewport.spread};
  vrvWorker.page = page;
  if (notifyPosition) emitScoreViewerMessage("position", {...scoreViewerPage, milliseconds});
  else if (changed) emitScoreViewerMessage("viewport", scoreViewerPage);
}

function setScoreViewportPlaybackFollowing(following) {
  if (following || !scoreViewport.playbackFollowing) return;
  scoreViewport.playbackFollowing = false;
  scoreViewport.latestPlayback = null;
  if (scoreViewport.pendingFollow?.[1].playing) scoreViewport.pendingFollow = null;
  scoreViewport.manualBrowsing = false;
  scoreViewport.gestureMoving = false;
  scoreViewport.lastFollow = "";
  scoreViewport.followSystem = null;
  clearTimeout(scoreViewport.resumeTimer);
  if (!scoreViewportSourceSync) window.ScoreViewer?.setPlayingNotes([]);
}

function deferScoreViewportFollow() {
  scoreViewport.suppressScroll = 0;
  if (!scoreViewport.playbackFollowing) return;
  scoreViewport.manualBrowsing = true;
  clearTimeout(scoreViewport.resumeTimer);
  if (scoreViewport.gestureMoving) return;
  scoreViewport.resumeTimer = setTimeout(() => {
    scoreViewport.manualBrowsing = false;
    const latest = scoreViewport.latestPlayback;
    if (scoreViewport.playbackFollowing && latest) followScoreViewport(latest[0], {...latest[1], force: true});
  }, 160);
}

function centerScoreViewportSystem(system) {
  scoreViewport.suppressScroll = performance.now() + 160;
  document.querySelector("#output").classList.add("scoreviewer-center-space");
  const bounds = system.getBoundingClientRect();
  const scroller = scoreScroller();
  const frame = scroller.getBoundingClientRect();
  scroller.scrollTop += (bounds.top + bounds.bottom) / 2 - (frame.top + frame.bottom) / 2;
}

function handleScoreViewportScroll() {
  if (performance.now() < scoreViewport.suppressScroll || !scoreViewport.items.length) return;
  deferScoreViewportFollow();
  if (scoreViewport.positionFrame || scoreViewerOptions.readingMode !== "scroll") return;
  scoreViewport.positionFrame = requestAnimationFrame(() => {
    scoreViewport.positionFrame = 0;
    if (performance.now() < scoreViewport.suppressScroll || !scoreViewport.items.length) return;
    const scroller = scoreScroller();
    const center = scroller.scrollTop + scroller.clientHeight / 2;
    const currentColumn = (scoreViewport.preferredPage - 1) % scoreViewport.spread;
    let bestDistance = Infinity;
    let page = scoreViewport.preferredPage;
    for (let i = 0; i < scoreViewport.items.length; i += scoreViewport.spread) {
      const item = scoreViewport.items[i];
      const distance = Math.max(item.node.offsetTop - center, center - item.node.offsetTop - item.node.offsetHeight, 0);
      if (distance < bestDistance) {
        bestDistance = distance;
        page = Math.min(i + currentColumn + 1, scoreViewport.items.length);
      }
      if (item.node.offsetTop > center && distance >= bestDistance) break;
    }
    const node = scoreViewport.items[page - 1].node;
    const fraction = (center - node.offsetTop) / Math.max(1, node.offsetHeight);
    const atEnd = scroller.scrollHeight > scroller.clientHeight &&
      scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop < 2;
    const time = scroller.scrollTop <= 1 ? 0 : atEnd ? scoreViewport.timed.at(-1)?.tstamp : scoreViewportTimeAt(page, fraction);
    if (!scoreViewport.playbackFollowing) scoreViewport.lastFollow = "";
    updateScoreViewportPage(page, time ?? scoreViewport.milliseconds, !scoreViewport.playbackFollowing);
    preloadScoreViewport(page);
  });
}

async function showScoreViewportPage(page, notifyPosition = true) {
  if (!scoreViewport.items.length) return {...scoreViewerPage};
  const number = Math.max(1, Math.min(Math.trunc(page) || 1, scoreViewport.items.length));
  const item = scoreViewport.items[number - 1];
  if (notifyPosition && scoreViewport.playbackFollowing) deferScoreViewportFollow();
  scoreViewport.suppressScroll = performance.now() + 220;
  scoreViewport.lastFollow = "";
  scoreViewport.followSystem = null;
  document.querySelector("#output").classList.remove("scoreviewer-center-space");
  clearScoreViewportCursor();
  window.ScoreViewer?.setPlayingNotes([]);
  updateScoreViewportPage(number, scoreViewport.timelines.get(number)?.[0]?.milliseconds ?? 0,
    notifyPosition && !scoreViewport.playbackFollowing);
  updateScoreViewportSizes();
  if (scoreViewerOptions.readingMode === "scroll") scoreScroller().scrollTop = number === 1 ? 0 : item.node.offsetTop;
  else scoreScroller().scrollTop = 0;
  preloadScoreViewport(number);
  return {...scoreViewerPage};
}

function followScoreViewport(milliseconds, {force = false, playing = false, ids, anchor: requestedAnchor} = {}) {
  if (!Number.isFinite(milliseconds)) return;
  const options = {force, playing, ids, anchor: requestedAnchor};
  if (playing) {
    scoreViewport.playbackFollowing = true;
    scoreViewport.latestPlayback = [milliseconds, options];
  }
  if (!scoreViewport.timed.length) {
    scoreViewport.pendingFollow = [milliseconds, options];
    return;
  }
  let low = 0;
  let high = scoreViewport.timed.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (scoreViewport.timed[middle].tstamp <= milliseconds) low = middle;
    else high = middle - 1;
  }
  const entry = scoreViewport.timed[low];
  const page = entry.page;
  const anchor = requestedAnchor ?? entry.anchor ?? scoreViewport.timelines.get(page)?.[0]?.ids[0];
  const key = page + ":" + low + ":" + anchor + ":" + playing + (ids ? ":" + ids.join(",") : "");
  scoreViewport.milliseconds = milliseconds;
  if (!force && scoreViewport.lastFollow === key) return;
  scoreViewport.lastFollow = key;
  const canFollow = !playing || !scoreViewport.manualBrowsing;
  if (canFollow) {
    const previousPage = scoreViewport.preferredPage;
    updateScoreViewportPage(page, milliseconds, false);
    if (scoreViewerOptions.readingMode === "page" && scorePageRow(previousPage).start !== scorePageRow(page).start) {
      updateScoreViewportSizes();
    }
    preloadScoreViewport(page);
  }
  void requestScoreViewportPage(page).then(item => {
    if (!item || scoreViewport.lastFollow !== key) return;
    const svg = item.node.firstElementChild;
    const element = (anchor && svg?.getElementById(anchor)) || (entry.anchor && svg?.getElementById(entry.anchor));
    const system = element?.closest("g.system");
    if (system && canFollow && (!playing || !scoreViewport.manualBrowsing) &&
      (force || scoreViewport.followSystem !== system)) {
      scoreViewport.followSystem = system;
      centerScoreViewportSystem(system);
    }
    if (scoreViewportSourceSync && element && system) {
      placeScoreViewportCursor(element, system);
      highlightScoreSource(scoreSourceRow(element.id), playing || force);
    } else {
      window.ScoreViewer?.setPlayingNotes(ids ?? entry.active);
    }
  });
}

function resizeReaderScoreViewport(oldHeight) {
  const scroller = scoreScroller();
  const page = scoreViewport.items[scoreViewport.preferredPage - 1]?.node;
  const previousTop = scroller.scrollTop;
  const fraction = page?.offsetHeight && (previousTop + oldHeight / 2 - page.offsetTop) / page.offsetHeight;
  scoreViewport.suppressScroll = performance.now() + 160;
  if (InputVisible) EDITOR.resize();
  updateScoreViewportSizes();
  if (previousTop && Number.isFinite(fraction)) {
    scroller.scrollTop = page.offsetTop + fraction * page.offsetHeight - scroller.clientHeight / 2;
  }
}

function applyScoreViewportMode() {
  const output = document.querySelector("#output");
  output.dataset.readingMode = scoreViewerOptions.readingMode;
  scoreViewport.spread = scorePageSpread();
  updateScoreViewportSizes();
  const page = scoreViewport.preferredPage;
  const latest = scoreViewport.latestPlayback;
  if (latest) {
    followScoreViewport(latest[0], {...latest[1], force: true});
  } else if (scoreViewport.timed.length && scoreViewport.milliseconds > 0) {
    followScoreViewport(scoreViewport.milliseconds, {force: true});
  } else if (scoreViewport.items.length) {
    void showScoreViewportPage(page, false);
  }
  scoreViewerPage = {...scoreViewerPage, spread: scoreViewport.spread};
  emitScoreViewerMessage("viewport", scoreViewerPage);
}

function connectScoreViewport() {
  const scroller = scoreScroller();
  if (scoreViewportSourceSync) {
    connectReaderAnnotations();
    EDITOR.container.addEventListener("dblclick", locateScoreSource);
  }
  scroller.addEventListener("scroll", handleScoreViewportScroll, {passive: true});
  const changeZoom = factor => {
    const zoom = Math.max(20, Math.min(100, Math.round(scoreViewerOptions.zoom * factor)));
    if (zoom === scoreViewerOptions.zoom) return;
    scoreViewerOptions.zoom = zoom;
    updateScoreViewportSizes();
    emitScoreViewerMessage("zoom", {zoom});
    clearTimeout(scoreViewport.zoomTimer);
    scoreViewport.zoomTimer = setTimeout(applyScoreViewportMode, 120);
  };
  let lastPageTurn = -Infinity;
  const turn = direction => {
    const {start, columns} = scorePageRow(scoreViewport.preferredPage);
    const page = start + 1 + direction * columns;
    if (page > 0 && page <= scoreViewport.items.length) void showScoreViewportPage(page);
  };
  scroller.addEventListener("wheel", event => {
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      changeZoom(Math.exp(-event.deltaY * .006));
      return;
    }
    const scrollableX = scroller.scrollWidth > scroller.clientWidth + 2;
    const scrollableY = scroller.scrollHeight > scroller.clientHeight + 2;
    if ((scrollableX && event.deltaX !== 0) || (scrollableY && event.deltaY !== 0)) {
      deferScoreViewportFollow();
    }
    if (scoreViewerOptions.readingMode === "scroll") {
      return;
    }
    const now = performance.now();
    if (!scrollableX &&
      Math.abs(event.deltaX) > 20 && Math.abs(event.deltaX) > Math.abs(event.deltaY) && now - lastPageTurn > 400) {
      event.preventDefault();
      lastPageTurn = now;
      turn(-Math.sign(event.deltaX));
    }
  }, {passive: false});
  let pinchDistance = 0;
  let start = null;
  const distance = event => Math.hypot(
    event.touches[0].clientX - event.touches[1].clientX,
    event.touches[0].clientY - event.touches[1].clientY,
  );
  scroller.addEventListener("touchstart", event => {
    if (event.touches.length === 2) {
      pinchDistance = distance(event);
      start = null;
    } else if (event.touches.length === 1) {
      start = {x: event.touches[0].clientX, y: event.touches[0].clientY};
    }
  }, {passive: true});
  scroller.addEventListener("touchmove", event => {
    if (event.touches.length !== 2) {
      if (start && event.touches.length === 1 &&
        Math.hypot(event.touches[0].clientX - start.x, event.touches[0].clientY - start.y) >= 5) {
        scoreViewport.gestureMoving = true;
        deferScoreViewportFollow();
      }
      return;
    }
    event.preventDefault();
    const next = distance(event);
    if (pinchDistance && Math.abs(next - pinchDistance) >= 2) {
      changeZoom(next / pinchDistance);
      pinchDistance = next;
    }
  }, {passive: false});
  scroller.addEventListener("touchend", event => {
    pinchDistance = 0;
    if (event.touches.length) return;
    const initial = start;
    start = null;
    if (scoreViewport.gestureMoving) {
      scoreViewport.gestureMoving = false;
      deferScoreViewportFollow();
    }
    if (!initial || scoreViewerOptions.readingMode !== "page" || !event.changedTouches.length ||
      scroller.scrollWidth > scroller.clientWidth + 2) return;
    const dx = event.changedTouches[0].clientX - initial.x;
    const dy = event.changedTouches[0].clientY - initial.y;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.4) turn(dx > 0 ? 1 : -1);
  }, {passive: true});
  scroller.addEventListener("touchcancel", () => {
    start = null;
    pinchDistance = 0;
    if (scoreViewport.gestureMoving) {
      scoreViewport.gestureMoving = false;
      deferScoreViewportFollow();
    }
  }, {passive: true});
  scroller.addEventListener("pointerdown", event => {
    const node = event.target.closest(".scoreviewer-page");
    const index = scoreViewport.items.findIndex(item => item.node === node);
    if (index >= 0) scoreViewport.preferredPage = index + 1;
  });
}
