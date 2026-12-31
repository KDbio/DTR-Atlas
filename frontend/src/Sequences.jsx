import React, { useEffect, useState } from 'react'
import { Icon, Pager, Table } from './shared'
import { api } from './api'
import { Related } from './Related'

function SequenceFile({ sid, accession, format, className, children }) {
  const [busy, saving] = useState(false)
  const [error, report] = useState('')
  const current = React.useRef(0)
  useEffect(() => () => { current.current++ }, [sid, accession, format])
  async function save() {
    if (busy) return
    const id = ++current.current
    saving(true)
    report('')
    try {
      const url = '/api/v1/' + sid + '/sequences/' + encodeURIComponent(accession) + '?format=' + format
      const r = await fetch(url)
      if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || '序列下载失败，请稍后重试。')
      const blob = await r.blob()
      const fasta = format === 'fasta'
      const mime = fasta ? 'text/x-fasta' : 'application/octet-stream'
      const start = fasta ? '>' + accession + ' ' : 'PK\x03\x04'
      if (!blob.type.startsWith(mime) || await blob.slice(0, start.length).text() !== start)
        throw Error('未收到对应的序列文件，请核对编号后重试。')
      if (id !== current.current) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = 'DTR-' + sid + '-' + accession + (fasta ? '.fasta' : '-ESM2.npz')
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 5000)
    } catch (e) {
      if (id === current.current) report(e.message)
    } finally {
      if (id === current.current) saving(false)
    }
  }
  return <>
    <button type="button" className={className} disabled={busy} onClick={save}>
      {busy ? '正在下载…' : children}
    </button>
    {error && <span role="alert" className="error wrap">{error}</span>}
  </>
}

export function Sequences({ sid, start, ...actions }) {
  const [input, edit] = useState(''),
    [filters, set] = useState({ q: '', page: 1, mode: 'all' })
  const [result, show] = useState(null),
    [acc, choose] = useState(start || ''),
    [error, report] = useState('')
  useEffect(() => {
    choose(start || '')
  }, [start])
  useEffect(() => {
    let live = true
    report('')
    show(null)
    api('/' + sid + '/sequences?' + new URLSearchParams(filters))
      .then((d) => {
        if (live) show(d)
      })
      .catch((e) => {
        if (live) report(e.message)
      })
    return () => {
      live = false
    }
  }, [sid, filters])
  function search(q) {
    edit(q)
    choose('')
    set({ ...filters, q: q.trim(), page: 1 })
  }
  return (
    <>
      <section className="searchHub">
        <form
          className="finder"
          onSubmit={(e) => {
            e.preventDefault()
            search(input)
          }}
        >
          <select
            aria-label="序列筛选"
            value={filters.mode}
            onChange={(e) => {
              choose('')
              set({ ...filters, mode: e.target.value, page: 1 })
            }}
          >
            <option value="all">全部蛋白序列</option>
            <option value="long">超过 1,022 aa</option>
            <option value="shared">多组件共享序列</option>
          </select>
          <input
            aria-label="检索蛋白质"
            maxLength={100}
            value={input}
            onChange={(e) => edit(e.target.value)}
            placeholder="UniProt 编号、基因符号或蛋白名称"
          />
          <button className="primary">
            <Icon name="search" />
            检索
          </button>
        </form>
        <div className="examples">
          <label>
            <input type="checkbox" checked={filters.match === 'text'} onChange={(e) => {
              choose('')
              set({ ...filters, q: input.trim(), page: 1, match: e.target.checked ? 'text' : 'auto' })
            }} /> 名称模糊检索
          </label>
          示例{' '}
          {['P00533', 'EGFR', 'P04626'].map((x) => (
            <button key={x} onClick={() => search(x)}>
              {x}
            </button>
          ))}
        </div>
      </section>
      {acc ? (
        <>
          <button className="back" onClick={() => choose('')}>
            ← 返回序列列表
          </button>
          <Sequence key={acc} sid={sid} accession={acc} />
          <Related {...actions} key={'links-' + acc} sid={sid} kind="protein" id={acc} />
        </>
      ) : (
        <article className="panel tablePanel">
          <div className="between controls">
            <h2>
              蛋白质序列 <small>第 {filters.page} 页</small>
            </h2>
            <small>共享数按本快照中氨基酸完全一致的组件计算</small>
          </div>
          {error ? (
            <p role="alert" className="empty">
              {error}
            </p>
          ) : !result ? (
            <p className="empty">正在检索…</p>
          ) : !result.items.length ? (
            <p className="empty">没有匹配的蛋白质。可更换筛选条件或快照。</p>
          ) : (
            <>
              <Table labels={['UniProt', '基因', '蛋白名称', '长度', '共享数', '下载']}>
                {result.items.map((r) => (
                  <tr key={r.chembl_component_id}>
                    <td>
                      <button className="link" onClick={() => choose(r.accession)}>
                        {r.accession}
                      </button>
                    </td>
                    <td>{r.symbol || '—'}</td>
                    <td className="wrap">{r.description || '—'}</td>
                    <td>{r.length.toLocaleString()} aa</td>
                    <td>{r.shared}</td>
                    <td>
                      <SequenceFile sid={sid} accession={r.accession} format="fasta" className="link">
                        FASTA ↓
                      </SequenceFile>
                    </td>
                  </tr>
                ))}
              </Table>
              <Pager page={filters.page} go={(page) => set({ ...filters, page })} more={result.more} />
            </>
          )}
        </article>
      )}
    </>
  )
}

export function Sequence({ sid, accession }) {
  const [d, show] = useState(null),
    [error, report] = useState(''),
    [tab, select] = useState('aa')
  const path = '/' + sid + '/sequences/' + encodeURIComponent(accession)
  useEffect(() => {
    let live = true
    show(null)
    report('')
    api(path)
      .then((v) => {
        if (live) show(v)
      })
      .catch((e) => {
        if (live) report(e.message)
      })
    return () => {
      live = false
    }
  }, [path])
  if (!d)
    return (
      <article role="status" className="panel empty">
        {error || '正在读取序列…'}
      </article>
    )
  const windows = Math.ceil(d.length / d.window_aa)
  return (
    <article className="panel seqPanel">
      <div className="between">
        <div>
          <h2>
            {d.accession} <small>· {d.length.toLocaleString()} aa</small>
          </h2>
          <p>{d.description}</p>
        </div>
        <div className="toolbar">
          <SequenceFile sid={sid} accession={d.accession} format="fasta" className="primary">
            <Icon name="download" />
            下载 FASTA
          </SequenceFile>
          {d.model_key && (
            <SequenceFile sid={sid} accession={d.accession} format="npz" className="outline">
              <Icon name="download" />
              下载 ESM-2 · NPZ
            </SequenceFile>
          )}
        </div>
      </div>
      <p>
        {d.source_release.replace('_', ' ')} · 组件 {d.chembl_component_id} · 快照 #{sid}
      </p>
      <nav className="subnav">
        {[
          ['aa', '氨基酸序列'],
          ['ids', 'Token ID'],
          ['mean', '蛋白向量'],
        ].map(([k, l]) => (
          <button
            disabled={k !== 'aa' && !d.model_key}
            key={k}
            className={tab === k ? 'active' : ''}
            onClick={() => select(k)}
          >
            {l}
          </button>
        ))}
      </nav>
      <small>
        {tab === 'mean' ? '左侧为起始维度，显示均值向量，保留 5 位小数' : '左侧为残基起始位置，从 1 开始编号'}
      </small>
      <div className="seqScroll" tabIndex={0}>
        {tab === 'aa'
          ? d.residues.match(/.{1,60}/g).map((line, i) => (
              <div key={i}>
                <b>{i * 60 + 1}</b>
                <code>{line.match(/.{1,10}/g).join(' ')}</code>
              </div>
            ))
          : tab === 'ids'
            ? Array.from({ length: Math.ceil(d.length / 20) }, (_, i) => (
                <div key={i}>
                  <b>{20 * i + 1}</b>
                  <code>
                    {d.token_ids
                      .slice(20 * i, 20 * i + 20)
                      .map((n) => String(n).padStart(2))
                      .join(' ')}
                  </code>
                </div>
              ))
            : Array.from({ length: Math.ceil(d.embedding_dim / 8) }, (_, i) => (
                <div key={i}>
                  <b>{8 * i + 1}</b>
                  <code>
                    {d.protein_embedding
                      .slice(8 * i, 8 * i + 8)
                      .map((x) => x.toFixed(5).padStart(9))
                      .join(' ')}
                  </code>
                </div>
              ))}
      </div>
      {d.model_key ? (
        <>
          <p>
            <strong>ESM-2 · 8M · 第 {d.model_layer} 层</strong>　{d.length.toLocaleString()} 个 Token ·
            残基矩阵 {d.length} × {d.embedding_dim} · 蛋白均值 {d.embedding_dim} 维
          </p>
          <p>
            仅包含氨基酸位置，去除起止和填充标记。
            {windows > 1
              ? '按 1,022 aa 分为 ' + windows + ' 段独立编码，保留全部残基，跨段上下文未建模。'
              : '单段编码。'}
            NPZ 保存完整 Token、残基矩阵和蛋白均值。
          </p>
        </>
      ) : (
        <p>尚无该序列的模型数据。</p>
      )}
      <details>
        <summary>来源与校验信息</summary>
        <p>{d.file_label}</p>
        <p>序列 SHA-256 · {d.aa_sha256}</p>
        {d.model_key && (
          <>
            <p>{d.model_key}</p>
            <p>模型 SHA-256 · {d.weights_sha256}</p>
          </>
        )}
      </details>
    </article>
  )
}

export function TargetSequences({ sid, components }) {
  const ids = [
    ...new Set(
      components.filter((c) => c.component_type === 'PROTEIN' && c.accession).map((c) => c.accession),
    ),
  ]
  const [current, choose] = useState(ids[0])
  if (!current) return <article className="panel empty">当前靶点没有带登录号的蛋白质组件。</article>
  return (
    <>
      {ids.length > 1 && (
        <div className="toolbar">
          <label>
            蛋白组件{' '}
            <select value={current} onChange={(e) => choose(e.target.value)}>
              {ids.map((id) => (
                <option key={id}>{id}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      <Sequence key={current} sid={sid} accession={current} />
    </>
  )
}
