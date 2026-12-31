import React, { useState, useEffect } from 'react'
import { Icon, resources, tone, columns, type, negatedGo, Pager, Table } from './shared'
import { api, download } from './api'
import { roots, Related } from './Related'

export function Search({ search, find }) {
  const [kind, choose] = useState(search.kind),
    [query, setQuery] = useState(search.q)
  useEffect(() => {
    choose(search.kind)
    setQuery(search.q)
  }, [search])
  return (
    <section className="searchHub">
      <form
        className="finder"
        onSubmit={(e) => {
          e.preventDefault()
          find(kind, query)
        }}
      >
        <select
          value={kind}
          onChange={(e) => {
            choose(e.target.value)
            setQuery('')
          }}
          aria-label="选择资源库"
        >
          {Object.entries(resources).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </select>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={resources[kind].hint}
          aria-label="输入搜索词"
          maxLength={100}
        />
        <button className="primary">
          <Icon name="search" />
          检索
        </button>
      </form>
      <div className="examples">
        示例{' '}
        {resources[kind].examples.map((eg) => (
          <button key={eg} onClick={() => find(kind, eg)}>
            {eg}
          </button>
        ))}
      </div>
    </section>
  )
}

export function Home({ data: { jobs, stats }, summaryState, find, nav, inspect, reload }) {
  const ready = summaryState === 'ready',
    verified = stats.mapping.verified || 0,
    mismatch = stats.mapping.version_mismatch || 0,
    ambiguous = stats.mapping.ambiguous || 0
  const finished = jobs.filter((j) => j.complete).length
  const complete =
    ['directory', 'compound', 'assay', 'document', 'activity', 'linked'].every((name) =>
      jobs.some((j) => j.job === name && j.complete),
    ) && finished === jobs.length
  return (
    <>
      <div className="homeGrid">
        <article className="panel directory">
          <div className="between">
            <h2>数据目录</h2>
            <button className="link" onClick={() => nav('exports')}>
              <Icon name="download" />
              下载 GO / TSS
            </button>
            <small>{ready ? '当前快照记录数' : '点击进入检索'}</small>
          </div>
          {Object.entries(resources).map(([k, res], i) => (
            <button className="resource" key={k} onClick={() => find(k)}>
              <i style={tone(i)}>
                <Icon name={res.icon} />
              </i>
              <div>
                <strong>{res.label}</strong>
                <p>{res.desc}</p>
              </div>
              {ready ? (
                <b>
                  {k === 'activity' && !stats.activity && jobs.length
                    ? '待导入'
                    : (stats[k === 'proteins' ? 'protein_catalog' : k] ?? 0).toLocaleString()}
                </b>
              ) : (
                <span style={{ marginLeft: 'auto' }} />
              )}
              <Icon name="right" />
            </button>
          ))}
          <div className="coverage">
            <div className="between">
              <strong>蛋白与转录本映射</strong>
              <button className="link" onClick={() => find('rna', '', true)}>
                浏览已关联 RNA →
              </button>
            </div>
            {!!stats.xref && (
              <div className="meter" aria-hidden="true">
                <i style={{ width: (100 * verified) / stats.xref + '%' }} />
                <i style={{ width: (100 * mismatch) / stats.xref + '%' }} />
                {!!ambiguous && <i style={{ width: (100 * ambiguous) / stats.xref + '%', background: '#8294aa' }} />}
              </div>
            )}
            {ready && (
              <div className="between">
                <span className="status verified">版本一致 {verified.toLocaleString()}</span>
                <span className="status version_mismatch">版本差异 {mismatch.toLocaleString()}</span>
                {!!ambiguous && <span className="status">待核对 {ambiguous.toLocaleString()}</span>}
              </div>
            )}
            {ready && stats.rna_checked > 0 && (
              <p className="rnaCheck">已核对 {stats.rna_checked.toLocaleString()} 条版本差异 · Ensembl 115 与 116
                {stats.rna_same_protein === stats.rna_checked ? ' 的 RNA 序列有变化，翻译出的蛋白序列一致。' : '，详见 RNA 与蛋白映射。'}
              </p>
            )}
          </div>
        </article>
        <aside>
          <article className="panel exampleCard">
            <h2>从一个问题开始</h2>
            <button onClick={() => nav('study')}>
              哪些化合物与这项功能相关？<small>GO:1900087 → P00533 → 化合物指纹与向量</small>
            </button>
            <button onClick={() => find('drugs', 'GEFITINIB')}>
              吉非替尼作用于哪些靶点？<small>药物与化合物 → GEFITINIB → 作用机制</small>
            </button>
            <button onClick={() => find('targets', 'EGFR')}>
              EGFR 有哪些相关药物？<small>靶点 → EGFR → 关联药物</small>
            </button>
            <button onClick={() => find('rna', 'P00533')}>
              蛋白 P00533 对应哪些转录本？<small>RNA 转录本 → 按 UniProt 编号检索</small>
            </button>
            <button onClick={() => find('go', 'GO:0007166')}>
              哪些蛋白有细胞表面受体信号通路注释？<small>功能注释 → GO:0007166</small>
            </button>
            <button onClick={() => inspect('activities', 32260)}>
              测定 32260 的原始文献在哪里？<small>查看发表值、标准值与 PubMed 来源</small>
            </button>
          </article>
          <article className="panel report">
            <div className="between">
              <h2>入库状态</h2>
              <button className="link" onClick={reload} disabled={summaryState === 'loading'}>
                {summaryState === 'failed' ? '重试统计' : '刷新'}
              </button>
            </div>
            {!ready ? (
              <p role="status">
                {summaryState === 'loading'
                  ? '正在读取统计，可先检索。'
                  : '统计暂时不可用，仍可检索。请重试统计。'}
              </p>
            ) : jobs.length ? (
              <>
                <p>
                  <strong className={'status ' + (complete ? 'verified' : 'pending')}>
                    {complete ? '导入完成' : '导入中'} · {finished} / {jobs.length} 项
                  </strong>
                  {'　拒绝 ' + stats.rejected.toLocaleString() + ' 行'}
                </p>
                <p>
                  机制来源 <b>{stats.mechanism.toLocaleString()}</b>
                  {' 条　有来源记录的蛋白 '}
                  <b>{stats.protein.toLocaleString()}</b> 条
                </p>
                <p>
                  实验 <b>{stats.assays.toLocaleString()}</b>
                  {' 项　文档 '}
                  <b>{stats.documents.toLocaleString()}</b> 篇
                </p>
                {stats.goa > 0 && <p>GOA 证据 <b>{stats.goa.toLocaleString()}</b> 条　仅有 UniProt 摘要 <b>{(stats.go-stats.goa).toLocaleString()}</b> 条</p>}
                <details>
                  <summary>查看导入明细</summary>
                  {jobs.map((j) => (
                    <div key={j.job} className="job">
                      <small>{j.job}</small>
                      <span>
                        {j.n.toLocaleString()} · {j.complete ? '完成' : '进行中'}
                      </span>
                    </div>
                  ))}
                </details>
              </>
            ) : (
              <p>教学样例 · {stats.activity} 条测定</p>
            )}
          </article>
        </aside>
      </div>
      <details className="sources">
        <summary>数据来源与使用说明</summary>
        <p>
          ChEMBL ·
          靶点、作用机制、化合物与活性。临床阶段与上市状态需要分别核实。测定值仅在相同实验条件下比较。
        </p>
        <p>
          UniProtKB · 蛋白功能和 Ensembl 引用。GOA 明细保留限定词、证据和参考编号，未覆盖的配对单列 UniProt 摘要。Ensembl ·
          人、小鼠和大鼠转录本，含未关联靶点的记录。
        </p>
        <p>
          ChEMBL 数据遵循 CC BY-SA 3.0，详见{' '}
          <a href="https://ftp.ebi.ac.uk/pub/databases/chembl/ChEMBLdb/releases/chembl_37/REQUIRED.ATTRIBUTION">
            来源引用
          </a>
          。UniProt 数据遵循 CC BY 4.0。
        </p>
      </details>
    </>
  )
}

export function Results({
  page,
  sid,
  search,
  criteria,
  setCriteria,
  data,
  detail,
  open,
  inspect,
  notify,
  nav,
  find,
  directExport,
}) {
  const [response, setResult] = useState(null)
  const result = response?.search === search && response.criteria === criteria ? response.value : null
  const [chosen, pick] = useState('')
  const [basket, select] = useState([])
  const [root, idKey] = roots[page] || []
  const bottom = React.useRef(null)
  useEffect(() => {
    pick('')
  }, [search, criteria])
  function focus(r) {
    pick(r[idKey])
    requestAnimationFrame(() => bottom.current?.scrollIntoView({ block: 'start' }))
  }
  const { num, linked, phase, filter } = criteria
  function change(patch) {
    setCriteria({ ...criteria, num: 1, ...patch })
  }
  useEffect(() => {
    let live = true
    setResult(null)
    const params = new URLSearchParams({
      q: search.q,
      ...(criteria.text ? { match: 'text' } : {}),
      page: num,
      type: linked ? 'linked' : phase ? 'phase' : filter,
    })
    api('/' + sid + '/find/' + page + '?' + params)
      .then((r) => {
        if (live) setResult({ search, criteria, value: r })
      })
      .catch((e) => {
        if (live) {
          setResult({ search, criteria, value: { error: e.message } })
        }
      })
    return () => {
      live = false
    }
  }, [page, sid, criteria, search])
  function show(r) {
    if (page === 'genes') return focus(r)
    if (page === 'proteins')
      return r.annotated
        ? inspect('protein', r.accession)
        : r.has_sequence
          ? nav('sequences', r.accession)
          : focus(r)
    if (page === 'targets') return detail(r)
    if (page === 'rna') return open({ kind: 'resource', record: r })
    if (page === 'go') return inspect('protein', r.accession)
    if (page === 'drugs') return inspect('compound', r.compound_id)
    inspect('activities', r.activity_id)
  }
  const rows = result?.items || []
  const active = root && rows.length > 0 && (chosen || (num === 1 && search.q && rows.length === 1 && !result.more ? rows[0][idKey] : ''))
  const all = !!rows.length && rows.every((r) => basket.includes(r[idKey]))
  function toggle(ids, yes) {
    const next = yes ? [...new Set([...basket, ...ids])] : basket.filter((x) => !ids.includes(x))
    if (next.length > 50) return notify('每批最多可选 50 个编号。')
    select(next)
  }
  return (
    <>
      <article className="panel tablePanel">
        <div className="controls between">
          <h2>
            {resources[page].label} <small>第 {num} 页</small>
          </h2>
          <div className="toolbar">
            {root && (
              <>
                <button className="link" disabled={!basket.length} onClick={() => select([])}>
                  清空所选
                </button>
                <button className="outline" onClick={() => nav('exports', { batchKind: root, ids: basket })}>
                  批量下载{basket.length ? ' (' + basket.length + ')' : ''}
                </button>
              </>
            )}
            {page === 'targets' && data.types.length > 0 && (
              <select
                aria-label="靶点类型"
                value={filter}
                onChange={(e) => change({ filter: e.target.value })}
              >
                <option value="">全部类型</option>
                {data.types.map((t) => (
                  <option key={t.target_type} value={t.target_type}>
                    {type(t.target_type)} ({t.n})
                  </option>
                ))}
              </select>
            )}
            {page === 'drugs' && (
              <label>
                <input
                  type="checkbox"
                  checked={phase}
                  onChange={(e) => change({ phase: e.target.checked })}
                />{' '}
                仅最高阶段 ≥ 0.5
              </label>
            )}
            {page === 'rna' && (
              <label>
                <input
                  type="checkbox"
                  checked={linked}
                  onChange={(e) => change({ linked: e.target.checked })}
                />{' '}
                仅显示有蛋白映射的 RNA
              </label>
            )}
            {search.q && ['go','targets','proteins'].includes(page) && (
              <label title="默认优先精确匹配蛋白编号和基因符号。勾选后也可按名称中的文字查找。">
                <input type="checkbox" checked={!!criteria.text}
                  onChange={(e) => change({ text: e.target.checked })} /> 名称模糊检索
              </label>
            )}
            {['go', 'rna', 'targets'].includes(page) && (
              <button className="link" onClick={() =>
                page === 'targets' && active ? directExport('target',active)
                  : page === 'targets' && basket.length ? nav('exports',{batchKind:'target',ids:basket})
                  : page === 'rna' ? nav('exports', { batchKind: 'rna', ids: basket.length ? basket : active ? [active] : [] })
                  : page === 'go' && /^GO:/i.test(search.q) ? nav('study', { go: search.q.toUpperCase() })
                  : page === 'go' && rows.length ? nav('exports', { batchKind: 'protein', ids: [...new Set(rows.map(r=>r.accession))], groups:['go'] })
                  : page === 'targets' ? nav('exports', { batchKind: 'target', ids: [] })
                  : nav('exports', { query: search.q })}>
                {page === 'go' && /^GO:/i.test(search.q) ? '按 GO 选择蛋白' : page === 'go' && rows.length ? '下载本页蛋白的全部 GO' : '按对象下载'}
              </button>
            )}
            <button className="outline" disabled={!rows.length} onClick={() => download(rows, page, sid)}>
              <Icon name="download" />
              导出本页
            </button>
          </div>
        </div>
        {!result ? (
          <div className="empty">正在检索…</div>
        ) : result.error ? (
          <div className="empty" role="alert">
            {result.error} <button className="link" onClick={() => change({ num })}>重试</button>
          </div>
        ) : !rows.length ? (
          <div className="empty">
            {page === 'activity' && !data.stats.activity && data.jobs.length
              ? '全量测定等待入库。可用右上方快照选择器切换到教学样例。'
              : /^ENS[A-Z]*[GPT]\d+\./i.test(search.q)
                ? '当前快照没有匹配的编号与版本。请核对后缀，或去掉版本号查询本库版本。'
                : '当前快照没有匹配记录。'}
            <button className="link" onClick={() => find(page)}>
              查看全部
            </button>
          </div>
        ) : (
          <>
            <Table
              labels={[
                ...(root
                  ? [
                      <input
                        aria-label="全选本页"
                        type="checkbox"
                        checked={all}
                        onChange={(e) =>
                          toggle(
                            rows.map((r) => r[idKey]),
                            e.target.checked,
                          )
                        }
                      />,
                    ]
                  : []),
                ...columns[page].map((c) => c[1]),
                '相关记录',
              ]}
            >
              {rows.map((r, j) => (
                <tr key={j} className={active && r[idKey] === active ? 'currentRecord' : ''}>
                  {root && (
                    <td>
                      <input
                        type="checkbox"
                        aria-label={'选择 ' + r[idKey]}
                        checked={basket.includes(r[idKey])}
                        onChange={(e) => toggle([r[idKey]], e.target.checked)}
                      />
                    </td>
                  )}
                  {columns[page].map(([key], i) => (
                    <td key={key} className={['name','refs','qualifier'].includes(key) ? 'wrap' : ''}>
                      {!i ? (
                        <button className="link" onClick={() => show(r)}>
                          {r[key] || r.chembl_id || '详情'}
                        </button>
                      ) : page === 'activity' && ['compound_id', 'target_id'].includes(key) ? (
                        <button
                          className="link"
                          onClick={() => inspect(key === 'compound_id' ? 'compound' : 'targets', r[key])}
                        >
                          {r[key]}
                        </button>
                      ) : page === 'go' && key === 'go_id' && negatedGo(r) ? (
                        <span title="此条证据否定该关联，不用于正向检索">{r.go_id}（否定）</span>
                      ) : page === 'go' && key === 'go_id' ? (
                        <button
                          className="link"
                          onClick={() => nav('study', { go: r.go_id, protein: r.accession })}
                        >
                          {r.go_id}
                        </button>
                      ) : ['has_sequence', 'annotated'].includes(key) ? (
                        r[key] ? (
                          '已收录'
                        ) : (
                          '未收录'
                        )
                      ) : key === 'target_type' ? (
                        type(r[key])
                      ) : (
                        (r[key] ?? '—')
                      )}
                    </td>
                  ))}
                  <td>
                    {root && (
                      <button className="link relatedJump" onClick={() => focus(r)}>
                        全部关联
                      </button>
                    )}
                    {page !== 'genes' && (
                      <button className="link" onClick={() => show(r)}>
                        {
                          {
                            targets: '靶点详情',
                            drugs: '作用机制',
                            proteins: r.annotated ? '蛋白详情' : r.has_sequence ? '蛋白序列' : '组件记录',
                            go: '蛋白详情',
                            rna: '转录本详情',
                            activity: '测定详情',
                          }[page]
                        }{' '}
                        →
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            <Pager page={num} go={(num) => change({ num })} more={result.more} />
          </>
        )}
      </article>
      <div ref={bottom}>
        {active && (
          <Related
            key={root + active}
            {...{ sid, inspect, nav, find, directExport }}
            kind={root}
            id={active}
          />
        )}
      </div>
    </>
  )
}
