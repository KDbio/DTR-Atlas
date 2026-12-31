import React, { useEffect, useRef, useState } from 'react'
import { Icon, Table, Pager } from './shared'
import { api } from './api'
import { exportPath, canDownload } from './exportRules.mjs'

const labels = {
  biological_process: '生物过程',
  molecular_function: '分子功能',
  cellular_component: '细胞组分',
}

export default function Downloads({ sid, start }) {
  const [query, change] = useState(''),
    [choices, setChoices] = useState([]),
    [object, setObject] = useState(null)
  const [busy, loading] = useState(false),
    [message, report] = useState('')
  const lookup = useRef(0)
  async function search(raw) {
    const q = raw.trim()
    const seq = ++lookup.current
    change(q)
    setObject(null)
    setChoices([])
    report('')
    loading(true)
    try {
      const d = await api('/' + sid + '/export-objects?q=' + encodeURIComponent(q))
      if (seq !== lookup.current) return
      setChoices(d.items)
      if (!d.items.length)
        report('没有匹配对象。可用完整的 ChEMBL 靶点编号、基因符号、Ensembl 基因编号或 UniProt 登录号。')
      if (d.more) report('匹配超过 50 个对象，请用稳定编号缩小范围。')
      if (d.items.length === 1 && !d.more) setObject(d.items[0])
    } catch (e) {
      if (seq === lookup.current) report(e.message)
    } finally {
      if (seq === lookup.current) loading(false)
    }
  }
  function choose(row) {
    lookup.current++
    loading(false)
    report('')
    setChoices([])
    setObject(row ? { ...row, request: lookup.current } : null)
    change(row?.id || '')
  }
  useEffect(() => {
    choose(start?.id ? start : null)
    if (start?.query) search(start.query)
    return () => {
      lookup.current++
    }
  }, [start])
  return (
    <section className="exportHub">
      <form
        className="searchHub"
        onSubmit={(e) => {
          e.preventDefault()
          search(query)
        }}
      >
        <div className="finder">
          <input
            value={query}
            onChange={(e) => {
              lookup.current++
              loading(false)
              setChoices([])
              setObject(null)
              report('')
              change(e.target.value)
            }}
            maxLength={90}
            required
            aria-label="下载对象"
            placeholder="基因符号、Ensembl 基因 ID、ChEMBL 靶点 ID 或 UniProt 登录号"
          />
          <button className="primary">
            <Icon name="search" />
            查找对象
          </button>
        </div>
        <div className="examples">
          试一试{' '}
          <button type="button" onClick={() => choose({ kind: 'target', id: 'CHEMBL203' })}>
            EGFR 靶点 · GO
          </button>
          <button type="button" onClick={() => choose({ kind: 'gene', id: 'ENSG00000141510', mode: 'tss' })}>
            人 TP53 · TSS
          </button>
          <button type="button" onClick={() => search('EGFR')}>
            EGFR · 选择物种
          </button>
        </div>
      </form>
      {choices.length > 1 && (
        <article className="panel choices">
          <h2>选择一个对象</h2>
          {choices.map((o) => (
            <button
              key={o.kind + o.id}
              className={'outline ' + (o.id === object?.id ? 'chosen' : '')}
              onClick={() => setObject(o)}
            >
              {o.name} · {o.context} · {o.id}
            </button>
          ))}
        </article>
      )}
      {!object && !busy && !choices.length && (
        <article className="panel">
          <h2>从一个基因或靶点开始</h2>
          <p>
            选择对象后可以预览并下载该对象的全部匹配行。GO 表按蛋白注释记录整理，保留证据、限定词和来源。TSS
            表按转录本列出注释起点，以及与它重叠的 ENCODE 实验峰。
          </p>
        </article>
      )}
      {object && (
        <Preview key={[object.kind, object.id, object.mode, object.request].join('/')} {...{ sid, object }} />
      )}
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
      {busy && <p>正在查找对象…</p>}
    </section>
  )
}

function Preview({ object, sid }) {
  const [mode, setMode] = useState(object.mode || 'go'),
    [aspect, setAspect] = useState(''),
    [hits, setHits] = useState(false)
  const [page, go] = useState(1),
    [result, show] = useState(null),
    [saving, save] = useState(false),
    [message, report] = useState('')
  const path = exportPath(sid, object, mode, aspect, hits)
  const url = path + '&page=' + page
  const preview = result?.url === url ? result.payload : null
  const meta = preview?.object ?? object
  const seq = useRef(0)
  useEffect(() => {
    const id = ++seq.current
    report('')
    show(null)
    api(url)
      .then((payload) => {
        if (id === seq.current) show({ url, payload })
      })
      .catch((e) => {
        if (id === seq.current) {
          report(e.message)
          show({ url, error: true })
        }
      })
    return () => {
      seq.current++
    }
  }, [url])
  async function saveExport() {
    if (!canDownload(preview) || saving) return
    const id = seq.current
    save(true)
    report('')
    try {
      const r = await fetch('/api/v1' + path + '&format=csv')
      if (!r.ok) throw Error((await r.json()).error || '导出失败')
      if (Number(r.headers.get('X-Row-Count')) !== preview.total)
        throw Error('预览与下载条数已变化，请重新查找后下载。')
      const blob = await r.blob()
      if (seq.current !== id) return
      if (!blob.type.startsWith('text/csv')) throw Error('下载内容异常，请重新检索')
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download =
        ['DTR', sid, object.kind, object.id, mode, mode === 'go' ? aspect : hits ? 'overlaps' : '']
          .filter(Boolean)
          .join('-') + '.csv'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
      report('已生成 ' + r.headers.get('X-Row-Count') + ' 行 CSV，请查看浏览器下载记录。')
    } catch (e) {
      if (id === seq.current) report(e.message)
    } finally {
      save(false)
    }
  }
  return (
    <>
      <div className="between objectTitle">
        <div>
          <small>
            {{ gene: '基因', target: '靶点', protein: '蛋白' }[object.kind]} · {meta.context}
          </small>
          <h2>
            {meta.name || object.id} <small>{object.id}</small>
          </h2>
        </div>
        <button className="primary" disabled={!canDownload(preview) || saving} onClick={saveExport}>
          <Icon name="download" />
          {saving ? '正在生成…' : '下载全部匹配行 CSV'}
        </button>
      </div>
      <nav className="subnav">
        {['go', 'tss'].map((m) => (
          <button
            key={m}
            className={mode === m ? 'active' : ''}
            onClick={() => {
              setMode(m)
              go(1)
            }}
          >
            {m === 'go' ? 'GO 功能注释' : '转录起始位点 TSS'}
          </button>
        ))}
      </nav>
      <article className="panel tablePanel">
        <div className="controls between">
          {mode === 'go' ? (
            <div>
              <select
                value={aspect}
                onChange={(e) => {
                  setAspect(e.target.value)
                  go(1)
                }}
                aria-label="GO 分类"
              >
                <option value="">全部 GO 分类</option>
                {Object.entries(labels).map(([k, l]) => (
                  <option key={k} value={k}>
                    {l}
                  </option>
                ))}
              </select>
              <p>
                每行一条来源证据，参考编号用 | 分隔。NOT 表示否定注释。UniProt DR 为缺少 GOA 明细的摘要，未提供的字段留空。
              </p>
            </div>
          ) : (
            <div>
              <label>
                <input
                  type="checkbox"
                  checked={hits}
                  onChange={(e) => {
                    setHits(e.target.checked)
                    go(1)
                  }}
                />{' '}
                仅看与 ENCODE 峰重叠的起点
              </label>
              <p>
                注释起点按 1 起算，正链取起点，负链取终点。实验峰采用 BED 0 起算、右端不含。
                <br />
                一行对应一个转录本与一个同链峰的重叠。仅收录人 GRCh38 的 RAMPAGE 峰，空白表示未匹配或未覆盖。
              </p>
            </div>
          )}
          {preview && (
            <small>
              {preview.overflow
                ? '超过 20,000 行，请缩小范围'
                : preview.total.toLocaleString() + ' 行 · 每页预览 20 行'}
            </small>
          )}
        </div>
        {!preview ? (
          !result?.error && <p className="empty">读取记录中…</p>
        ) : !preview.total ? (
          <div className="empty">当前条件没有匹配记录。可切换分类或查看其他对象。</div>
        ) : (
          <>
            {mode === 'go' ? (
              <Table labels={['注释对象', 'GO 编号', '术语', '分类', '限定词', '证据与 ECO', '参考编号', '注释日期', '来源']}>
                {preview.items.map((r, i) => (
                  <tr key={i}>
                    <td>{r.gene_product_id || r.accession}</td>
                    <td>{r.go_id}</td>
                    <td className="wrap">{r.term || '本快照未提供术语名称'}</td>
                    <td>{labels[r.aspect] || r.aspect || '—'}</td>
                    <td>{r.qualifier || '—'}</td>
                    <td>{r.evidence || '—'}<small className="sub">{r.eco}</small></td>
                    <td className="wrap">{r.refs || '—'}</td>
                    <td>{r.annotated_on || '—'}</td>
                    <td>{r.assigned_by || '—'}<small className="sub">{r.evidence_source}</small></td>
                  </tr>
                ))}
              </Table>
            ) : (
              <Table labels={['转录本', '注释 TSS · 1-based', '链', '样本', '峰区间 · BED', 'ENCODE 文件']}>
                {preview.items.map((r, i) => (
                  <tr key={i}>
                    <td>
                      {r.transcript_id}
                      {r.version ? '.' + r.version : ''}
                      <small className="sub">
                        {r.symbol} · {r.assembly}
                      </small>
                    </td>
                    <td>
                      {r.region}:{r.annotated_tss_1based ?? '—'}
                    </td>
                    <td>{r.strand === 1 ? '+' : r.strand === -1 ? '−' : '—'}</td>
                    <td>{r.biosample || '—'}</td>
                    <td>{r.encode_file ? '[' + r.bed_start0 + ', ' + r.bed_end0 + ')' : '—'}</td>
                    <td>
                      {r.encode_file ? (
                        <a
                          href={'https://www.encodeproject.org/files/' + r.encode_file.split('.')[0] + '/'}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {r.encode_file.split('.')[0]} ↗
                        </a>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
            <Pager page={page} more={page * 20 < Math.min(preview.total, preview.limit)} go={go} />
          </>
        )}
      </article>
      <p>下载范围为当前快照、对象与筛选条件的全部结果，最多 20,000 行。CSV 同时包含来源标识和文件校验值。</p>
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
    </>
  )
}
