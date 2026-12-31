export async function api(path, body, method = 'POST') {
  const r = await fetch(
    '/api/v1' + path,
    body
      ? { method, headers: { 'Content-Type': 'application/json', 'X-DTR': '1' }, body: JSON.stringify(body) }
      : {},
  )
  const d = await r.json().catch(() => {
    throw Error('服务响应异常，请检查本机服务')
  })
  if (!r.ok) throw Error(d.error || '读取失败，请检查本地服务')
  return d
}
export function download(rows, label, sid) {
  if (!rows.length) return
  const keys = Object.keys(rows[0])
  const cell = (v) => {
    let s = String(v ?? '')
    if (typeof v === 'string' && !['=', '+', '-'].includes(s) && /^\s*[=+@-]/.test(s)) s = "'" + s
    return '"' + s.replaceAll('"', '""') + '"'
  }
  const csv = [keys, ...rows.map((r) => keys.map((k) => r[k]))]
    .map((line) => line.map(cell).join(','))
    .join('\r\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8' }))
  a.download = 'DTR-' + label + '-' + sid + '.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
