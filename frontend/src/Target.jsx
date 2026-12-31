import React, { useState, useEffect, useRef } from 'react'
import { TargetSequences } from './Sequences'
import { api, download } from './api'
import { Icon, Table, type, status, sections, Pager, sequenceCheck } from './shared'

export default function Target({
  selected,
  previous,
  back,
  sid,
  admin,
  notify,
  open,
  inspect,
  nav,
  directExport,
}) {
  const [goPage, setGoPage] = useState(1)
  const [info, setInfo] = useState(null),
    [section, select] = useState('drugs'),
    [error, setError] = useState('')
  const path = '/' + sid + '/targets/' + selected.chembl_id
  useEffect(() => {
    let live = true
    api(path)
      .then((d) => {
        if (!live) return
        setInfo(d)
        select(
          d.mechanisms.length ? 'drugs' : d.activities.length ? 'activities' : d.maps.length ? 'maps' : 'go',
        )
      })
      .catch((e) => {
        if (live) setError(e.message)
      })
    return () => {
      live = false
    }
  }, [path])
  return (
    <>
      <button className="back" onClick={back}>
        ← 返回{previous}
      </button>
      <div className="heading">
        <div>
          <h1>{selected.symbol || selected.name || selected.chembl_id}</h1>
          <p>
            {selected.symbol ? selected.name + ' · ' : ''}
            {selected.chembl_id} · {type(selected.target_type)} · {selected.organism || '物种未指定'}
          </p>
        </div>
        <span className="chip">快照 #{sid}</span>
      </div>
      {info ? (
        <>
          <article className="panel flow">
            <div>
              <small>作用机制（合并后）</small>
              <strong>{info.mechanisms.length} 条</strong>
            </div>
            <Icon name="arrow" />
            <div>
              <small>靶点</small>
              <strong>{selected.chembl_id}</strong>
            </div>
            <Icon name="arrow" />
            <div>
              <small>靶点组件</small>
              <strong>
                {info.components.length === 1 && selected.accessions
                  ? selected.accessions
                  : info.components.length + ' 个'}
              </strong>
            </div>
            <Icon name="arrow" />
            <div>
              <small>显式转录本映射</small>
              <strong>{info.maps.length} 条</strong>
            </div>
          </article>
          <nav className="subnav">
            {Object.entries(sections).map(([k, l]) => (
              <button key={k} className={section === k ? 'active' : ''} onClick={() => select(k)}>
                {l}
                {k !== 'activities' && (
                  <small>{k === 'drugs' ? info.mechanisms.length : info[k].length}</small>
                )}
              </button>
            ))}
            <button className={section === 'sequence' ? 'active' : ''} onClick={() => select('sequence')}>
              蛋白序列
            </button>
          </nav>
          {section === 'sequence' && <TargetSequences sid={sid} components={info.components} />}
          {section === 'drugs' && (
            <article className="panel">
              <h2>关联药物及作用机制</h2>
              {info.mechanisms.length ? (
                <Table labels={['化合物', '名称', '作用类型', '机制描述']}>
                  {info.mechanisms.map((m, i) => (
                    <tr key={i}>
                      <td>
                        <button className="link" onClick={() => inspect('compound', m.compound_id)}>
                          {m.compound_id}
                        </button>
                      </td>
                      <td>{m.name || '—'}</td>
                      <td>{m.action_type}</td>
                      <td className="wrap">
                        {m.description}
                        {m.source_ids.length > 1 && (
                          <details>
                            <summary>合并显示 {m.source_ids.length} 条来源</summary>ChEMBL 机制 ID ·{' '}
                            {m.source_ids.join('、')}
                          </details>
                        )}
                      </td>
                    </tr>
                  ))}
                </Table>
              ) : (
                <div className="empty">暂无机制记录。可切换到活性测定查看实验证据。</div>
              )}
            </article>
          )}
          <Activities
            {...{ selected, path, info, sid, inspect, admin, notify, open, nav }}
            visible={section === 'activities'}
          />
          {section === 'maps' && (
            <Mappings
              {...{ info, inspect }}
              start={() => directExport('target', selected.chembl_id, 'tss')}
            />
          )}
          {section === 'go' && (
            <article className="panel">
              <div className="between">
                <h2>蛋白组件与 GO 证据</h2>
                <button className="primary" onClick={() => directExport('target', selected.chembl_id)}>
                  <Icon name="download" />
                  下载全部 GO
                </button>
              </div>
              {info.components.map((c, i) => (
                <details key={i}>
                  <summary>
                    {c.accession} · {c.description}
                  </summary>
                  <p>{c.function_text || '暂无功能文本'}</p>
                </details>
              ))}
              {info.go.length ? (
                <>
                <p>共 {info.go.length.toLocaleString()} 条来源证据。同一术语可有不同参考文献或限定词。</p>
                <Table labels={['注释对象', 'GO 术语', '关系', '证据与 ECO', '参考编号', '来源机构', '注释日期']}>
                  {info.go.slice((goPage - 1) * 20, goPage * 20).map((a, i) => (
                    <tr key={i}>
                      <td>
                        <button className="link" onClick={() => inspect('protein', a.accession)}>
                          {a.gene_product_id || a.accession}
                        </button>
                      </td>
                      <td>
                        {a.go_id}
                        <small className="sub">{a.name || '本快照未提供术语名称'}</small>
                      </td>
                      <td>{a.qualifier || '—'}</td>
                      <td>{a.evidence || '—'}<small className="sub">{a.eco}</small></td>
                      <td>{a.reference_id || '未提供'}</td>
                      <td>{a.assigned_by || '—'}<small className="sub">{a.evidence_source}</small></td>
                      <td>{a.annotated_on || '—'}</td>
                    </tr>
                  ))}
                </Table>
                {info.go.length > 20 && <Pager page={goPage} go={setGoPage} more={goPage * 20 < info.go.length} />}
                </>
              ) : (
                <div className="empty">本快照暂无该靶点的 GO 证据</div>
              )}
            </article>
          )}
        </>
      ) : (
        <div className="panel empty">{error || '读取靶点详情…'}</div>
      )}
    </>
  )
}

function Mappings({ info, inspect, start }) {
  const cdna = info.maps.some((m) => m.bases)
  return (
    <article className="panel">
      <div className="between">
        <h2>蛋白与转录本映射</h2>
        <button className="primary" onClick={start}>
          查看并下载 TSS
        </button>
      </div>
      <p>按 UniProt 引用版本 → Ensembl 本地版本展示。版本差异记录另用 Ensembl 115、116 的 cDNA 和翻译产物核验，基因版本单列。</p>
      {info.maps.length ? (
        <Table labels={['异构体', '转录本', '翻译产物', '核对结果', '基因版本', ...(cdna ? ['cDNA'] : [])]}>
          {info.maps.map((m, i) => (
            <tr key={i}>
              <td>{m.isoform_id}</td>
              <td>
                <button className="link" onClick={() => inspect('rna', m.transcript_id)}>
                  {m.transcript_id}.{m.transcript_version}
                </button>
                {m.ref_transcript_version !== m.transcript_version && (
                  <small className="sub">引用版本 {m.ref_transcript_version ?? '未知'}</small>
                )}
              </td>
              <td>
                {m.translation_id || '—'}
                {m.translation_version ? '.' + m.translation_version : ''}
                {m.ref_translation_version !== m.translation_version && (
                  <small className="sub">引用版本 {m.ref_translation_version ?? '未知'}</small>
                )}
              </td>
              <td>
                <span className={'status ' + m.mapping_status}>{sequenceCheck(m)}</span>
              </td>
              <td>
                {m.ref_gene_version} → {m.gene_version}
              </td>
              {cdna && <td>{m.bases ? m.bases + ' bp' : '—'}</td>}
            </tr>
          ))}
        </Table>
      ) : (
        <div className="empty">未找到该靶点与本地转录本的显式映射</div>
      )}
      {!!info.xrefs.length && (
        <details>
          <summary>仅有来源交叉引用 · {info.xrefs.length} 条</summary>
          {info.xrefs.map((x, i) => (
            <p key={i}>
              {x.accession} · {x.transcript_id} · 未与本地 Ensembl 核对
            </p>
          ))}
        </details>
      )}
      {!!info.related.length && (
        <details>
          <summary>同基因转录本 · {info.related.length} 条</summary>
          {info.related.map((t, i) => (
            <p key={i}>
              <button className="link" onClick={() => inspect('rna', t.transcript_id)}>
                {t.transcript_id}.{t.version}
              </button>{' '}
              · {t.biotype} {t.is_canonical ? '· 主转录本' : ''}
            </p>
          ))}
        </details>
      )}
    </article>
  )
}

const empty = { cid: '', units: '', measure: '', exact: false, max_nm: '' }
function describe({ cid, units, measure, exact, max_nm }) {
  return [
    cid.toUpperCase(),
    measure,
    units && '标准单位 ' + units,
    max_nm !== '' ? '≤ ' + max_nm + ' nM' : '',
    exact ? '合格精确值' : '',
  ]
    .filter(Boolean)
    .join(' · ')
}
function Activities({ visible, selected, path, info, sid, inspect, admin, notify, open, nav }) {
  const [draft, change] = useState(empty),
    [applied, apply] = useState(''),
    [last, remember] = useState(empty)
  const [results, setResults] = useState(info),
    [offset, setOffset] = useState(0),
    [busy, setBusy] = useState(false)
  const head = useRef(null),
    seq = useRef(0)
  useEffect(
    () => () => {
      seq.current++
    },
    [],
  )
  if (!visible) return null
  const { eligible } = info,
    acts = results.activities
  async function update(next, delta = 0) {
    const values = { ...next, cid: next.cid.trim(), units: next.units.trim() }
    if (
      values.max_nm !== '' &&
      (!values.measure || !(Number(values.max_nm) >= 1e-12 && Number(values.max_nm) <= 1e15))
    ) {
      change(values)
      notify('输入 nM 上限时，请先选测定类型，并填写 10⁻¹² 到 10¹⁵ 之间的数值。')
      return
    }
    if (values.max_nm !== '') values.exact = true
    const start = delta && describe(values) === applied ? offset + delta : 0
    const params = new URLSearchParams({
      ...values,
      only: 'activities',
      offset: start,
      exact: values.exact ? '1' : '0',
    })
    const request = ++seq.current
    notify('')
    setBusy(true)
    change(values)
    try {
      const res = await api(path + '?' + params)
      if (seq.current !== request) return
      setResults(res)
      setOffset(start)
      apply(describe(values))
      remember(values)
      if (delta) head.current?.scrollIntoView({ block: 'start' })
    } catch (e) {
      if (seq.current === request) notify(e.message)
    } finally {
      if (seq.current === request) setBusy(false)
    }
  }
  function field(k) {
    return { value: draft[k], onChange: (e) => change({ ...draft, [k]: e.target.value }) }
  }
  return (
    <article className="panel tablePanel">
      <div ref={head} className="controls between">
        <h2>
          测定证据 <small>第 {offset / 100 + 1} 页</small>
        </h2>
        <div className="toolbar">
          <select
            value={draft.measure}
            disabled={busy}
            aria-label="按测定类型筛选"
            onChange={(e) => update({ ...draft, measure: e.target.value })}
          >
            <option value="">全部测定类型</option>
            {eligible.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <label>
            <input
              type="checkbox"
              checked={draft.exact}
              disabled={busy || draft.max_nm !== ''}
              onChange={(e) => update({ ...draft, exact: e.target.checked })}
            />{' '}
            仅合格精确值
          </label>
          <button
            className="outline"
            disabled={busy || !acts.length || describe(draft) !== applied}
            onClick={() => download(acts, 'activities', sid)}
          >
            <Icon name="download" />
            导出本页
          </button>
          {admin && (
            <button
              className="primary"
              disabled={busy || !eligible.length || describe(draft) !== applied}
              onClick={() =>
                open({
                  kind: 'new',
                  target: selected.chembl_id,
                  eligible,
                  measure: draft.measure || eligible[0],
                  cap: draft.max_nm || 100,
                })
              }
            >
              新建候选集合
            </button>
          )}
        </div>
      </div>
      <form
        className="limits toolbar"
        onSubmit={(e) => {
          e.preventDefault()
          update(draft)
        }}
      >
        <label>
          化合物 <input {...field('cid')} placeholder="CHEMBL68920" maxLength={50} />
        </label>
        <label>
          标准单位 <input {...field('units')} placeholder="如 nM" maxLength={50} />
        </label>
        <label>
          浓度上限{' '}
          <input {...field('max_nm')} type="number" min="1e-12" max="1e15" step="any" placeholder="nM" />
        </label>
        <button className="primary" disabled={busy}>
          应用筛选
        </button>
        <button type="button" className="link" disabled={busy} onClick={() => update(empty)}>
          重置
        </button>
      </form>
      <p className="rule">
        <strong>当前条件　{applied || '全部测定'}</strong>
        {describe(draft) !== applied && <span> · 请先应用筛选再导出或翻页</span>}
        <br />
        先筛选该靶点的全部测定，再按实验和测定编号分页。下拉框列出有合格精确值的类型。
      </p>
      {busy ? (
        <div className="empty">筛选中…</div>
      ) : acts.length ? (
        <Table labels={['化合物', '测定 ID', '实验 ID', '类型', '标准值', '质量', '']}>
          {acts.map((a) => (
            <tr className="click" key={a.activity_id} onClick={() => inspect('activities', a.activity_id)}>
              <td>
                <button
                  className="link"
                  onClick={(e) => {
                    e.stopPropagation()
                    inspect('compound', a.compound_id)
                  }}
                >
                  {a.compound_id}
                </button>
              </td>
              <td>
                <button className="link">{a.activity_id}</button>
              </td>
              <td>
                {a.assay_id}
                {a.value_nm && a.standard_type && (
                  <div>
                    <button
                      className="link"
                      onClick={(e) => {
                        e.stopPropagation()
                        nav('compare', {
                          assay: a.assay_id,
                          measure: a.standard_type,
                          cid: last.cid,
                          units: last.units,
                          max_nm: last.max_nm,
                        })
                      }}
                    >
                      同条件分布
                    </button>
                  </div>
                )}
              </td>
              <td>{a.standard_type}</td>
              <td>
                {a.standard_relation} {a.standard_value} {a.standard_units}
              </td>
              <td>
                <span className={'status ' + (a.value_nm ? 'verified' : 'pending')}>
                  {a.value_nm
                    ? '合格'
                    : a.potential_duplicate
                      ? '疑似重复'
                      : ['>', '<', '>=', '<='].includes(a.standard_relation)
                        ? '界限值'
                        : '未纳入'}
                </span>
              </td>
              <td>
                <Icon name="right" />
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <div className="empty">当前页或筛选条件下没有测定记录</div>
      )}
      {!busy && Boolean(offset || results.more) && (
        <div className="pager">
          <button disabled={!offset || describe(draft) !== applied} onClick={() => update(draft, -100)}>
            上一页
          </button>
          {offset / 100 + 1}
          <button disabled={!results.more || describe(draft) !== applied} onClick={() => update(draft, 100)}>
            下一页
          </button>
        </div>
      )}
    </article>
  )
}
