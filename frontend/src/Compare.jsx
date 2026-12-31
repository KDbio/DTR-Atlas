import React, { useState, useEffect } from 'react'
import { api } from './api'
import { Pager, Table, Icon } from './shared'

const pair = { a: 'CHEMBL203', b: 'CHEMBL1824', measure: 'IC50', max_nm: '100', group: 'all' }
const one = { assay: 'CHEMBL674637', measure: 'IC50', cid: '', units: '', min_nm: '', max_nm: '' }
const sets = { q: '', target: '', measure: '', cid: '' }
const prompts = {
  a: '靶点 A',
  b: '靶点 B',
  assay: '实验编号',
  measure: '测定类型',
  cid: '化合物编号',
  units: '标准单位',
  min_nm: '下限 (nM)',
  max_nm: '上限 (nM)',
  q: '集合名称或完整键',
  target: '靶点编号',
}
const labels = ['< 1', '1 – < 10', '10 – < 100', '100 – < 1,000', '1,000 – < 10,000', '≥ 10,000']
const n = (x) => x.toLocaleString('en-US')

export default function Compare(props) {
  const [mode, set] = useState(props.start ? 'distribution' : 'compare')
  return (
    <>
      <nav className="subnav">
        {[
          ['compare', '双靶点覆盖'],
          ['distribution', '实验内分布'],
        ].map(([v, t]) => (
          <button key={v} className={mode === v ? 'active' : ''} onClick={() => set(v)}>
            {t}
          </button>
        ))}
      </nav>
      <Evidence
        key={mode}
        {...props}
        mode={mode}
        initial={mode === 'compare' ? pair : { ...one, ...props.start }}
      />
    </>
  )
}
export function Collections(props) {
  return <Evidence {...props} mode="sets" initial={sets} />
}
function Evidence({ sid, inspect, initial, mode, nav, admin, open, session, revision, notify }) {
  const [draft, change] = useState(initial),
    [filters, set] = useState(initial),
    [page, go] = useState(1),
    [size, limit] = useState(20)
  const [response, show] = useState(null),
    [retry, reload] = useState(0),
    [saving, save] = useState(false)
  const path = '/' + sid + '/' + mode + '?' + new URLSearchParams(filters)
  const url = path + '&page=' + page + '&size=' + size
  const key = url + '#' + revision + ':' + retry
  const data = response?.key === key ? response.value : null
  const collection = mode === 'sets',
    dual = mode === 'compare'
  useEffect(() => {
    let live = true
    api(url)
      .then((value) => {
        if (live) show({ key, value })
      })
      .catch((e) => {
        if (live) show({ key, error: e.message })
      })
    return () => {
      live = false
    }
  }, [key, url])
  function apply(values) {
    set(values)
    change(values)
    go(1)
  }
  async function exportAll() {
    save(true)
    try {
      const res = await fetch('/api/v1' + path + '&format=csv')
      if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || '候选证据导出失败，请稍后重试。')
      if (!res.headers.get('Content-Type')?.startsWith('text/csv') || !(Number(res.headers.get('X-Row-Count')) > 0))
        throw Error('未收到有效的候选证据 CSV，请稍后重试。')
      const blob = await res.blob()
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = 'DTR-candidates-' + sid + '.csv'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 5000)
    } catch (e) {
      notify(e.message)
    } finally {
      save(false)
    }
  }
  const link = (id, type = 'activities') =>
    id ? (
      <button className="link" onClick={() => inspect(type, id)}>
        {id}
      </button>
    ) : (
      '—'
    )
  const changed = JSON.stringify(filters) !== JSON.stringify(draft)
  return (
    <section className="evidence">
      <article className="panel controls">
        <form
          className="toolbar limits"
          onSubmit={(e) => {
            e.preventDefault()
            apply(dual ? { ...draft, group: 'all' } : draft)
          }}
        >
          {Object.keys(initial)
            .filter((k) => k !== 'group')
            .map((k) => (
              <label key={k}>
                {prompts[k]}
                <input
                  value={draft[k]}
                  maxLength={100}
                  placeholder={
                    k === 'measure'
                      ? '如 IC50'
                      : k === 'units'
                        ? '如 nM'
                        : k === 'cid' || k === 'target'
                          ? 'CHEMBL…'
                          : '不限'
                  }
                  required={!collection && ['a', 'b', 'assay', 'measure'].includes(k)}
                  {...(k.endsWith('_nm') ? { type: 'number', step: 'any', min: '1e-12', max: '1e15' } : {})}
                  onChange={(e) => change({ ...draft, [k]: e.target.value })}
                />
              </label>
            ))}
          <button className="primary">{collection ? '筛选成员' : '更新统计'}</button>
          <button type="button" className="link" onClick={() => apply(initial)}>
            重置
          </button>
        </form>
        <div className="rule">
          {collection
            ? '每行对应集合中的一个成员。导出包含当前筛选的所有页，每条测定一行，最多 20,000 条。'
            : '仅计标准关系为 = 的正、有限、可换算浓度，排除疑似重复和有效性有备注的测定。'}
          {dual ? ' 每个化合物按靶点去重，分别统计测定次数。仅单侧命中不代表另一侧无活性。' : ''}
          {changed && <strong> 条件未应用，当前结果仍按上次筛选显示。</strong>}
        </div>
      </article>
      {!data ? (
        response?.key === key ? (
          <article className="panel empty" role="alert">
            {response.error}。请检查编号、类型和范围。{' '}
            <button className="link" onClick={() => reload(retry + 1)}>
              重试
            </button>
          </article>
        ) : (
          <article className="panel empty">正在读取快照 #{sid}…</article>
        )
      ) : (
        <>
          {dual && (
            <article className="panel controls">
              <h2>
                {filters.a} 与 {filters.b} · {filters.measure}{' '}
                {filters.max_nm ? '≤ ' + filters.max_nm + ' nM' : '全部合格浓度'}
              </h2>
              <div className="compareCards">
                {[
                  ['all', '全部化合物', data.only_a + data.only_b + data.shared],
                  ['a', '仅 A 命中', data.only_a],
                  ['both', '两者均命中', data.shared],
                  ['b', '仅 B 命中', data.only_b],
                ].map(([v, t, x]) => (
                  <button
                    key={v}
                    aria-pressed={filters.group === v}
                    onClick={() => {
                      set({ ...filters, group: v })
                      change({ ...draft, group: v })
                      go(1)
                    }}
                  >
                    {t}
                    <strong>{n(x)}</strong>
                  </button>
                ))}
              </div>
              <div className="comparisonBar" aria-hidden="true">
                {[data.only_a, data.shared, data.only_b].map((x, i) => (
                  <i key={i} style={{ flex: x }} />
                ))}
              </div>
              <p>
                靶点 A 有 {n(data.rows_a)} 条合格测定，靶点 B 有 {n(data.rows_b)}{' '}
                条。点击上方数字切换范围。示例取最小测定 ID，可点击查看来源。
              </p>
            </article>
          )}
          {!dual && !collection && (
            <article className="panel controls">
              <h2>
                {filters.assay} · {filters.measure} 浓度分布（nM）
              </h2>
              <div className="bins">
                {labels.map((x, i) => (
                  <div key={x}>
                    <span>{x}</span>
                    <div>
                      <i style={{ width: (100 * data.bins[i]) / Math.max(1, ...data.bins) + '%' }} />
                    </div>
                    <b>{n(data.bins[i])}</b>
                  </div>
                ))}
              </div>
              <p>
                合计 {data.total} 条测定，涉及 {data.compounds} 个化合物。
                {data.total > 0 && (
                  <>
                    范围 {data.low} – {data.high} nM，离散中位数 {data.median} nM。
                  </>
                )}
              </p>
            </article>
          )}
          <article className="panel tablePanel">
            <div className="between controls">
              <h2>
                {collection ? '候选化合物' : dual ? '化合物明细' : '测定明细'} <small>{n(data.total)}</small>
              </h2>
              <div className="toolbar">
                <label>
                  每页{' '}
                  <select
                    aria-label="每页条数"
                    value={size}
                    onChange={(e) => {
                      go(1)
                      limit(Number(e.target.value))
                    }}
                  >
                    {[2, 10, 20, 50, 100].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </label>
                {collection && (
                  <button className="outline" disabled={!data.total || saving || changed} onClick={exportAll}>
                    <Icon name="download" />
                    导出候选证据
                  </button>
                )}
              </div>
            </div>
            {data.items.length ? (
              <Table
                labels={
                  collection
                    ? ['集合 / 创建者', '靶点', '筛选规则', '化合物', '测定 ID', '入选理由', '']
                    : dual
                      ? ['化合物', 'A 测定数', 'A 示例 ID', 'B 测定数', 'B 示例 ID']
                      : ['化合物', '靶点', '测定 ID', '标准值', '浓度 (nM)']
                }
              >
                {data.items.map((r) =>
                  collection ? (
                    <tr key={JSON.stringify([r.owner_name, r.request_key, r.compound_id])}>
                      <td>
                        {r.name}
                        <div className="sub">
                          {r.owner_name} · v{r.version}
                        </div>
                        <details>
                          <summary>集合键</summary>
                          {r.request_key}
                        </details>
                      </td>
                      <td>{r.target_id}</td>
                      <td>
                        {r.standard_type} ≤ {r.max_nm} nM
                      </td>
                      <td>{link(r.compound_id, 'compound')}</td>
                      <td className="wrap">
                        {r.evidence.map((id) => (
                          <span key={id}>{link(id)} </span>
                        ))}
                      </td>
                      <td className="wrap">{r.reason}</td>
                      <td>
                        {admin && session.username === r.owner_name && (
                          <button className="link" onClick={() => open({ kind: 'edit', record: r })}>
                            编辑理由
                          </button>
                        )}
                      </td>
                    </tr>
                  ) : dual ? (
                    <tr key={r.compound_id}>
                      <td>{link(r.compound_id, 'compound')}</td>
                      <td>{r.a_n}</td>
                      <td>{link(r.a_id)}</td>
                      <td>{r.b_n}</td>
                      <td>{link(r.b_id)}</td>
                    </tr>
                  ) : (
                    <tr key={r.activity_id}>
                      <td>{link(r.compound_id, 'compound')}</td>
                      <td>{r.target_id}</td>
                      <td>{link(r.activity_id)}</td>
                      <td>
                        {r.standard_value} {r.standard_units}
                      </td>
                      <td>{r.value_nm}</td>
                    </tr>
                  ),
                )}
              </Table>
            ) : (
              <div className="empty">
                本页没有匹配记录。
                {collection && (
                  <button className="link" onClick={() => nav('targets')}>
                    浏览靶点 →
                  </button>
                )}
              </div>
            )}
            <Pager {...{ page, more: data.more, go }} />
          </article>
        </>
      )}
    </section>
  )
}
