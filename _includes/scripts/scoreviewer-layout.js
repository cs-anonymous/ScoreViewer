function scoreViewerLayout(data) {
  const value = /^!!!KERN-LAYOUT:[ \t]*(.*)$/m.exec(data)?.[1];
  if (!value) return null;
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

function configureScoreLayout(options, data, breaks, embedded, omr = false) {
  if (embedded) {
    Object.assign(options, {
      scale: 40,
      pageHeight: 2970,
      pageWidth: 2100,
      pageMarginTop: 35,
      pageMarginRight: 35,
      pageMarginBottom: 35,
      pageMarginLeft: 35,
      spacingStaff: 12,
      spacingBraceGroup: 12,
      spacingSystem: 8,
      breaks: breaks === "source" ? "auto" : breaks,
    });
    if (omr) options.header = "encoded";
    if (breaks !== "source") return;
  }
  if (/^!!LO:PB(?=[:\s]|$)/m.test(data)) {
    options.breaks = "encoded";
    options.pageHeight = 2970;
  } else if (/^!!LO:LB:g=original(?=\s|$)/m.test(data)) {
    options.breaks = "line";
    options.pageHeight = 2970;
  }
  const layout = scoreViewerLayout(data)?.layout;
  if (!layout) return;
  const layoutOptions = embedded
    ? ["pageWidth", "pageHeight", "unit"]
    : ["pageWidth", "pageHeight", "pageMarginTop", "pageMarginRight", "pageMarginBottom",
      "pageMarginLeft", "unit", "spacingSystem", "spacingStaff", "spacingBraceGroup"];
  for (const name of layoutOptions) {
    if (Number.isFinite(layout[name]) && layout[name] >= 0) options[name] = layout[name];
  }
  options.adjustPageHeight = false;
}
