export const READER_DEFAULTS = {
  showSource: false, compactSource: true, breaks: 'source', zoom: 42, readingMode: 'scroll', pagesPerRow: 1,
  annotationFont: 'sans', annotationSize: 14, fingeringSize: 14,
  editorSplit: 30,
}

export const LIBRARY_COLLECTIONS = [
  { id: 'public', name: 'Public Library', nameZh: '公共曲库' },
  { id: 'my', name: 'My Library', nameZh: '我的曲库' },
]

export const OMR_HISTORY_OPTIONS = [
  { id: 'all', label: 'All conversions', labelZh: '全部转换' },
  { id: 'pending', label: 'Awaiting export', labelZh: '待导出' },
  { id: 'exported', label: 'Exported to Library', labelZh: '已导入曲库' },
]
