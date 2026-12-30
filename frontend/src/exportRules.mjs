export function exportPath(sid, object, mode, aspect, hits) {
  const params = new URLSearchParams(mode === 'go' ? { aspect } : { hits: hits ? '1' : '0' })
  return (
    '/' + sid + '/exports/' + object.kind + '/' + encodeURIComponent(object.id) + '/' + mode + '?' + params
  )
}
export function canDownload(preview) {
  return Boolean(preview && preview.total > 0 && !preview.overflow && preview.total <= preview.limit)
}
