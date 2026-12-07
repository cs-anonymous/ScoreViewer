export const READER_DEFAULTS = {
  showSource: false, compactSource: true, breaks: 'source', zoom: 42, readingMode: 'scroll', pagesPerRow: 1,
  annotationFont: 'sans', annotationSize: 14, fingeringSize: 14,
  editorSplit: 30,
}

export const LIBRARY_COLLECTIONS = [
  { id: 'public', name: 'Public Library', description: 'Shared works and their available formats' },
  { id: 'my', name: 'My Library', description: 'Imported scores and saved copies' },
]

export const OMR_HISTORY_OPTIONS = [
  { id: 'all', label: 'All conversions' },
  { id: 'pending', label: 'Awaiting export' },
  { id: 'exported', label: 'Exported to Library' },
]
