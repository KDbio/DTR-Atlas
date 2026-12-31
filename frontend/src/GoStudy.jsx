import React, { useEffect, useState } from 'react'
import { api } from './api'
import { Table, Pager, sequenceCheck } from './shared'

const branches = { rna: 'RNA 与蛋白', compounds: '关联化合物' }
const aspects = {
  biological_process: '生物过程',
  molecular_function: '分子功能',
  cellular_component: '细胞组分',
}

export function Molecule({ sid, cid, close }) {
  const [data, set] = useState(null)
  const [error, fail] = useState('')
  useEffect(() => {
    let live = true
    api('/' + sid + '/molecule-features/' + cid)
      .then((d) => {
        if (live) set(d)
      })
      .catch((e) => {
        if (live) fail(e.message)
      })
    return () => {
      live = false
    }
  }, [sid, cid])
  function save() {
    const a = document.createElement('a')
    a.download = cid + '-features-' + sid + '.json'
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: 'application/json' }))
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  return (
    <section className="panel molDetail" aria-label="化合物结构表征">
      <div className="between">
        <h2>{cid} · 结构表征</h2>
        {close && (
          <button type="button" className="link" onClick={close}>
            收起
          </button>
        )}
      </div>
      {!data ? (
        <p>{error || '读取中…'}</p>
      ) : (
        <>
          {close && (
            <p>
              <b>SMILES　</b>
              {data.canonical_smiles || '来源未提供结构'}
            </p>
          )}
          {!data.features.length && (
            <p>
              {data.canonical_smiles ? '该结构没有可用的分子表征。' : '来源没有提供 SMILES，无法生成表征。'}
            </p>
          )}
          {data.features.map((f) => (
            <div key={f.model_key}>
              <p>
                <b>Morgan 指纹</b>　2,048 位中有 {f.on_bits.length} 位为 1，半径 2，计入手性。RDKit{' '}
                {f.rdkit_version}。
              </p>
              <details>
                <summary>查看置位索引（从 0 开始）</summary>
                <p>{f.on_bits.join(' · ')}</p>
              </details>
              <p>
                <b>64 维 PCA 向量</b>　使用 {f.corpus} 的 {f.n_train.toLocaleString()}{' '}
                个结构拟合，训练集解释方差 {(100 * f.explained_variance).toFixed(1)}%。
              </p>
              <details>
                <summary>查看向量与模型编号</summary>
                <p>{f.embedding.map((v) => v.toFixed(4)).join('　')}</p>
                <p>模型 SHA-256　{f.model_key}</p>
              </details>
            </div>
          ))}
          <button type="button" className="outline" onClick={save} disabled={!data.features.length}>
            下载指纹和向量 JSON
          </button>
        </>
      )}
    </section>
  )
}

export default function GoStudy({ sid, inspect, find, nav, directExport, start }) {
  const [input, setInput] = useState(start?.go || 'GO:1900087')
  const [query, setQ] = useState({
    go: input,
    protein: start?.protein || (!start?.go ? 'P00533' : ''),
    branch: 'rna',
    page: 1,
  })
  const [state, setState] = useState({})
  const [cid, select] = useState('')
  const { branch, page } = query
  const change = (patch) => {
    select('')
    setState({})
    setQ({ ...query, page: 1, ...patch })
  }
  useEffect(() => {
    let live = true
    api('/' + sid + '/go-context?' + new URLSearchParams(query))
      .then((data) => {
        if (live) setState({ data })
      })
      .catch((e) => {
        if (live) setState({ error: e.message })
      })
    return () => {
      live = false
    }
  }, [sid, query])
  const { data: d, error } = state
  const rows = d?.items || []
  return (
    <div className="goStudy">
      <section className="panel">
        <form
          className="toolbar"
          onSubmit={(e) => {
            e.preventDefault()
            change({ go: input.trim().toUpperCase(), protein: '', branch: 'rna' })
          }}
        >
          <label>
            GO 编号　
            <input
              aria-label="GO 编号"
              value={input}
              required
              maxLength={10}
              placeholder="GO:0007173"
              onChange={(e) => setInput(e.target.value)}
            />
          </label>
          <button className="primary">查功能</button>
          <button type="button" className="link" onClick={() => find('go')}>
            按术语或基因查找 GO →
          </button>
        </form>
        {d && (
          <>
            <h2>
              {d.term.go_id}　{d.term.name || '来源未提供名称'}{' '}
              <small>{aspects[d.term.aspect] || d.term.aspect || '未分类'}</small>
            </h2>
            <p>此处排除明确标有 NOT 的注释。未提供限定词的记录仅用于查找关联，具体关系请核对原始证据。</p>
            {d.protein ? (
              <div className="toolbar">
                <label>
                  关联蛋白　
                  <select
                    aria-label="关联蛋白"
                    value={d.protein}
                    onChange={(e) => change({ protein: e.target.value })}
                  >
                    {d.proteins.map((p) => (
                      <option key={p.accession} value={p.accession}>
                        {p.accession} {p.symbol || ''}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="link" onClick={() => directExport('protein', d.protein)}>
                  查看蛋白的 GO 证据
                </button>
                <button className="link" onClick={() => nav('sequences', d.protein)}>
                  蛋白序列与 ESM-2
                </button>
              </div>
            ) : (
              <p>该术语在当前快照中没有可展示的关联蛋白。</p>
            )}
          </>
        )}
        {!d && <p role="status">{error ? error + '。请检查编号或切换到含该术语的快照。' : '正在查询…'}</p>}
      </section>
      {d?.protein && (
        <section className="panel tablePanel">
          <div className="controls">
            <div className="toolbar" role="group" aria-label="证据类别">
              {Object.entries(branches).map(([k, title]) => (
                <button
                  className={branch === k ? 'primary' : 'outline'}
                  aria-pressed={branch === k}
                  key={k}
                  onClick={() => change({ branch: k, protein: d.protein })}
                >
                  {title}
                </button>
              ))}
            </div>
            <p>
              {
                {
                  rna: '列出该蛋白编号关联的转录本。异构体专属的 GO 注释只适用于标明的产物，不能推广到全部转录本。',
                  compounds: '按化合物与靶点分组。测定数含各类原始记录，关联测定不能单独证明作用机制。',
                }[branch]
              }
            </p>
          </div>
          {cid && <Molecule key={cid} {...{ sid, cid }} close={() => select('')} />}
          {!rows.length ? (
            <p className="empty">当前快照未收录匹配记录。</p>
          ) : branch === 'rna' ? (
            <Table labels={['基因', '转录本', '异构体', '翻译产物', '版本核对']}>
              {rows.map((r) => (
                <tr key={r.transcript_id + r.isoform_id}>
                  <td>{r.gene_id}</td>
                  <td>
                    <button className="link" onClick={() => inspect('rna', r.transcript_id)}>
                      {r.transcript_id}
                      {r.transcript_version ? '.' + r.transcript_version : ''}
                    </button>
                  </td>
                  <td>{r.isoform_id}</td>
                  <td>{r.translation_id || '—'}</td>
                  <td>
                    {sequenceCheck(r)}
                    {r.sequence_check && <small className="sub">转录本版本 {r.ref_transcript_version} → {r.transcript_version}</small>}
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <Table labels={['化合物', '名称', '靶点', '测定数', '测定示例', '结构表征']}>
              {rows.map((r) => (
                <tr key={r.compound_id + '-' + r.target_id}>
                  <td>{r.compound_id}</td>
                  <td>{r.name || '—'}</td>
                  <td>
                    <button className="link" onClick={() => inspect('targets', r.target_id)}>
                      {r.target_id}
                    </button>
                  </td>
                  <td>{r.n}</td>
                  <td>
                    <button className="link" onClick={() => inspect('activities', r.example_id)}>
                      {r.example_id}
                    </button>
                  </td>
                  <td>
                    <button className="link" onClick={() => select(r.compound_id)}>
                      {r.encoded ? '指纹与向量' : '查看结构'}
                    </button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
          {(page > 1 || d.more) && (
            <Pager page={page} more={d.more} go={(p) => change({ page: p, protein: d.protein })} />
          )}
        </section>
      )}
    </div>
  )
}
