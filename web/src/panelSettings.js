export const READER_DEFAULTS = { showSource: false, compactSource: true, breaks: 'source', zoom: 42, readingMode: 'scroll', pagesPerRow: 1 }

export const LIBRARY_COLLECTIONS = [
  { id: 'full', name: 'Full scores', description: 'Standard Humdrum with notation and layout' },
  { id: 'compact', name: 'Compact scores', description: 'Transcoda transcriptions' },
  { id: 'my', name: 'My scores', description: 'Imported scores and saved copies' },
]

export const OMR_HISTORY_OPTIONS = [
  { id: 'all', label: 'All conversions' },
  { id: 'pending', label: 'Awaiting export' },
  { id: 'exported', label: 'Exported to Library' },
]
