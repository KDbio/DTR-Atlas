import React, { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { Pager, Table, Icon, sequenceCheck, negatedGo } from './shared'

export const roots = {
  drugs: ['compound', 'compound_id'],
  genes: ['gene', 'gene_id'],
  rna: ['rna', 'transcript_id'],
  proteins: ['protein', 'accession'],
  targets: ['target', 'chembl_id'],
}
const title = { compound: '化合物', gene: '基因', rna: 'RNA 转录本', protein: '蛋白质', target: '靶点' }
const labels = {
  genes: '基因',
  rna: 'RNA 转录本',
  proteins: '蛋白质',
  targets: '靶点',
  compounds: '化合物',
  mappings: 'RNA 与蛋白映射',
  go: 'GO 注释',
  mechanisms: '作用机制',
  activity: '活性测定',
  tss: '转录起始位点',
}
const files = {
  ...labels,
  structures: '分子指纹与 PCA 向量',
  fasta: '蛋白序列 FASTA',
  esm: 'ESM-2 Token 与均值向量',
}
const examples = {
  gene: 'ENSG00000146648',
  rna: 'ENST00000275493',
  compound: 'CHEMBL939\nCHEMBL68920',
  protein: 'P00533',
  target: 'CHEMBL203',
}
const defaults = {
  gene: ['genes', 'rna', 'proteins', 'go'],
  rna: ['rna', 'mappings', 'proteins', 'go'],
  protein: ['proteins', 'go', 'fasta', 'esm'],
  compound: ['structures', 'targets', 'mechanisms'],
  target: ['targets', 'proteins', 'go', 'mechanisms'],
}
const fields = {
  genes: { gene_id: '基因编号', symbol: '基因符号', species: '物种', assembly: '组装版本', region: '染色体' },
  rna: {
    transcript_id: '转录本编号',
    version: '版本',
    gene_id: '基因编号',
    biotype: '类型',
    is_canonical: '主转录本',
    translation_id: '翻译产物',
  },
  proteins: {
    accession: 'UniProt',
    symbol: '基因符号',
    name: '蛋白名称',
    taxon_id: '物种编号',
    has_sequence: '序列',
    annotated: '蛋白来源记录',
  },
  targets: {
    target_id: '靶点编号',
    name: '靶点名称',
    target_type: '类型',
    organism: '物种',
    accessions: '相关蛋白',
  },
  compounds: {
    compound_id: '化合物编号',
    name: '名称',
    target_id: '对应靶点',
    measurements: '测定条数',
    mechanisms: '机制条数',
  },
  go: {
    go_id: 'GO 编号',
    term: '功能术语',
    accession: '蛋白',
    aspect: '分类',
    qualifier: '限定词',
    evidence: '证据',
    gene_product_id: '注释对象',
    eco: 'ECO',
    refs: '参考编号',
    annotated_on: '注释日期',
    evidence_source: '来源',
  },
  mappings: {
    transcript_id: '转录本',
    accession: '蛋白',
    isoform_id: '异构体',
    ref_transcript_version: '引用版本',
    transcript_version: '本地版本',
    mapping_status: '版本核对',
    gene_id: '基因',
  },
  mechanisms: { compound_id: '化合物', target_id: '靶点', action_type: '作用类型', description: '来源描述' },
  activity: {
    activity_id: '测定编号',
    compound_id: '化合物',
    target_id: '靶点',
    assay_id: '实验',
    standard_type: '指标',
    standard_relation: '关系',
    standard_value: '数值',
    standard_units: '单位',
    document_id: '文献',
  },
  tss: {
    transcript_id: '转录本',
    annotated_tss_1based: '注释起点 (1 基)',
    assembly: '组装',
    region: '染色体',
    strand: '链',
    encode_file: 'ENCODE 峰文件',
    biosample: '样本',
  },
}
const targetField = {
  gene_id: 'gene',
  transcript_id: 'rna',
  accession: 'protein',
  target_id: 'target',
  compound_id: 'compound',
}
const destination = { gene: 'genes', rna: 'rna', protein: 'proteins', target: 'targets', compound: 'drugs' }
const initial = { gene: 'rna', compound: 'targets', protein: 'genes', rna: 'genes', target: 'proteins' }

export function Batch({ sid, start }) {
  const [kind, change] = useState(start?.batchKind || 'compound')
  const [raw, edit] = useState(start?.ids?.join('\n') || '')
  const [groups, setGroups] = useState(start?.groups || defaults[kind])
  const [busy, loading] = useState(false),
    [msg, report] = useState('')
  const ids = [
    ...new Set(
      raw
        .trim()
        .toUpperCase()
        .split(/[\s,，;；]+/)
        .filter(Boolean),
    ),
  ]
  const [part, setPart] = useState('1')
  const [split, setSplit] = useState(false)
  const [more, setMore] = useState(false)
  const eligible = ids.length === 1 && groups.length === 1
  const chunk = eligible && split
  const invalidPart = chunk && (!/^[1-9]\d*$/.test(part) || Number(part) > 100000)
  useEffect(() => {
    setPart('1')
    setMore(false)
    if (!eligible) setSplit(false)
    report('')
  }, [kind, raw, groups])
  const invalid = ids.some((x) => !/^[A-Z0-9_.-]{1,80}$/.test(x))
  function switchKind(v) {
    change(v)
    edit('')
    setGroups(defaults[v])
    report('')
  }
  async function submit(e) {
    e.preventDefault()
    if (!ids.length || ids.length > 50 || invalid || !groups.length || invalidPart || busy) return
    setMore(false)
    loading(true)
    report('')
    try {
      const res = await fetch('/api/v1/' + sid + '/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-DTR': '1' },
        body: JSON.stringify({ kind, ids, groups, ...(chunk ? { part: Number(part) } : {}) }),
      })
      if (!res.ok) {
        const msg = (await res.json().catch(() => ({}))).error || '下载失败，请缩小选择范围后重试。'
        const hint = [413, 502, 503, 504].includes(res.status) && !chunk
          ? eligible ? ' 可勾选「按份下载」，每份最多 1,000 条。' : ' 保留一个编号和一种数据，即可勾选「按份下载」。'
          : ''
        throw Error(msg + hint)
      }
      if (!res.headers.get('Content-Type')?.startsWith('application/zip'))
        throw Error('未收到 ZIP 文件，请重试。')
      const blob = await res.blob()
      if (await blob.slice(0, 4).text() !== 'PK\x03\x04' || !res.headers.has('X-Row-Count'))
        throw Error('下载包格式异常，请重试。')
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download =
        'DTR-' + sid + '-' + kind + '-batch' + (chunk ? '-' + groups[0] + '-part' + part : '') + '.zip'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 3000)
      const absent = res.headers.get('X-Missing-Ids')
      const empty = res.headers.get('X-Empty-Ids')
      const hasMore = res.headers.get('X-Has-More') === '1'
      setMore(hasMore)
      report(
        (chunk ? '已下载第 ' + part + ' 份，' + (hasMore ? '还有下一份。' : '已到末尾。') : '已生成 ZIP，') +
          '共 ' +
          res.headers.get('X-Row-Count') +
          ' 条记录。' +
          (absent ? '未匹配的编号为 ' + absent + '。' : '') +
          (empty ? '以下编号存在，但所选分组没有记录：' + empty + '。' : '') +
          '各编号的条数见 manifest.json。',
      )
    } catch (e) {
      report(e.message)
    } finally {
      loading(false)
    }
  }
  return (
    <details className="panel batch" open={!!start?.batchKind}>
      <summary>
        批量下载 ZIP <small>按编号导出全部匹配页</small>
      </summary>
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          <div className="batchGrid">
            <div>
              <label>
                对象类型　
                <select aria-label="批量对象类型" value={kind} onChange={(e) => switchKind(e.target.value)}>
                  {Object.entries(title).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <textarea
                rows={5}
                aria-label="批量编号"
                maxLength={4500}
                placeholder={examples[kind]}
                value={raw}
                onChange={(e) => {
                  edit(e.target.value)
                  report('')
                }}
              />
              <div className="between">
                <small>已选 {ids.length} / 50 个编号</small>
                <button type="button" className="link" onClick={() => edit(examples[kind])}>
                  填入示例
                </button>
              </div>
              <p>输入同类稳定编号，用换行、空格或逗号分隔。重复编号自动合并。带版本号时须与快照一致。</p>
            </div>
            <div>
              <div className="between">
                <strong>选择关联数据</strong>
                <button
                  type="button"
                  className="link"
                  onClick={() =>
                    setGroups(groups.length === Object.keys(files).length ? [] : Object.keys(files))
                  }
                >
                  {groups.length === Object.keys(files).length ? '清空选择' : '全选'}
                </button>
              </div>
              <div className="fileGrid">
                {Object.entries(files).map(([k, v]) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={groups.includes(k)}
                      onChange={(e) =>
                        setGroups(e.target.checked ? [...groups, k] : groups.filter((x) => x !== k))
                      }
                    />
                    {v}
                  </label>
                ))}
              </div>
            </div>
          </div>
          <div className="toolbar">
            <label>
              <input
                type="checkbox"
                disabled={!eligible}
                checked={chunk}
                onChange={(e) => {
                  setSplit(e.target.checked)
                  setMore(false)
                  report('')
                }}
              />
              按份下载
            </label>
            {chunk ? (
              <>
                <label>
                  第{' '}
                  <input
                    type="number"
                    aria-label="份号"
                    value={part}
                    min="1"
                    max="100000"
                    style={{ width: 90 }}
                    onChange={(e) => {
                      setPart(e.target.value)
                      setMore(false)
                      report('')
                    }}
                  />{' '}
                  份
                </label>
                <small>每份最多 1,000 条。请保持快照和选项不变。</small>
                {more && (
                  <button
                    type="button"
                    className="link"
                    onClick={() => {
                      setPart(String(Number(part) + 1))
                      setMore(false)
                      report('')
                    }}
                  >
                    选中下一份
                  </button>
                )}
              </>
            ) : (
              <small>单个编号的数据量很大时，只选一种数据即可按份下载。</small>
            )}
          </div>
          <div className="toolbar">
            <button
              className="primary"
              disabled={!ids.length || ids.length > 50 || invalid || !groups.length || invalidPart || busy}
            >
              <Icon name="download" />
              {busy ? '正在打包…' : '下载所选数据 ZIP'}
            </button>
            <small>CSV、FASTA 和 JSONL。每批最多 50,000 条、64 MiB。超限时请分批。</small>
          </div>
        </fieldset>
        <p role="status">
          {invalidPart
            ? '请输入有效的正整数份号。'
            : invalid
              ? '编号格式有误，请使用稳定编号。'
              : ids.length > 50
                ? '编号超过 50 个，请分批处理。'
                : msg}
        </p>
      </form>
    </details>
  )
}

export function Related({ sid, kind, id, inspect, find, nav, directExport }) {
  const [state, set] = useState({}),
    [tab, choose] = useState(initial[kind])
  const marker = useRef(null)
  useEffect(() => {
    let live = true
    const load = async (group, page = 1) => {
      try {
        const d = await api(
          '/' + sid + '/related/' + kind + '/' + encodeURIComponent(id) + '?group=' + group + '&page=' + page,
        )
        if (live)
          set((prev) => ({
            ...prev,
            ...Object.fromEntries(Object.entries(d.groups).map(([k, v]) => [k, { ...v, page }])),
          }))
      } catch (e) {
        const names =
          group === 'core'
            ? ['genes', 'rna', 'proteins', 'targets', 'mappings']
            : group === 'evidence'
              ? ['go', 'mechanisms', 'tss']
              : [group]
        if (live)
          set((prev) => ({ ...prev, ...Object.fromEntries(names.map((k) => [k, { error: e.message }])) }))
      }
    }
    marker.current = load
    ;['core', 'evidence', 'compounds', 'activity'].forEach((k) => load(k))
    return () => {
      live = false
    }
  }, [sid, kind, id])
  const current = state[tab]
  function more(page) {
    set((prev) => ({ ...prev, [tab]: null }))
    marker.current(tab, page)
  }
  function cell(row, k) {
    const v = row[k]
    if (v == null || v === '') return '—'
    if (k === 'target_id' && tab === 'targets' && kind === 'compound')
      return (
        <>
          <button className="link" onClick={() => find('targets', v)}>
            {v}
          </button>
          <br />
          <small>{row.mechanism_link ? '有机制记录' : '仅有测定'}</small>
        </>
      )
    if (targetField[k])
      return (
        <button className="link" onClick={() => find(destination[targetField[k]], v)}>
          {v}
        </button>
      )
    if (k === 'go_id' && negatedGo(row)) return <span>{v}（否定）</span>
    if (k === 'go_id')
      return (
        <button className="link" onClick={() => nav('study', { go: v, protein: row.accession })}>
          {v}
        </button>
      )
    if (k === 'activity_id')
      return (
        <button className="link" onClick={() => inspect('activities', v)}>
          {v}
        </button>
      )
    if (k === 'assay_id')
      return (
        <button className="link" onClick={() => find('activity', v)}>
          {v}
        </button>
      )
    if (k === 'mapping_status') return sequenceCheck(row)
    if (typeof v === 'boolean') return v ? '是' : '否'
    return v
  }
  const download = (groups) => nav('exports', { batchKind: kind, ids: [id], groups })
  return (
    <section className="panel linked" aria-label="关联数据">
      <div className="between">
        <h2>
          关联数据{' '}
          <small>
            {title[kind]} · {id}
          </small>
        </h2>
        <button className="outline" onClick={() => download()}>
          <Icon name="download" />
          打包关联数据
        </button>
      </div>
      <p>
        点击编号继续检索。化合物与靶点的关联可来自测定或作用机制，蛋白与 RNA 按异构体配对。数字后带 +
        表示还有下一页。
      </p>
      <div className="relationTabs">
        {Object.entries(labels).map(([k, v]) => {
          const d = state[k]
          return (
            <button key={k} aria-pressed={tab === k} onClick={() => choose(k)}>
              {v}
              <span>
                {!d
                  ? '…'
                  : d.error
                    ? '!'
                    : d.page === 1
                      ? d.items.length + (d.more ? '+' : '')
                      : '第 ' + d.page + ' 页'}
              </span>
            </button>
          )
        })}
      </div>
      <div className="between">
        <strong>{labels[tab]}</strong>
        <div className="toolbar">
          {kind === 'compound' && (
            <button className="link" onClick={() => inspect('compound', id)}>
              查看结构与指纹
            </button>
          )}
          {kind === 'protein' && (
            <button className="link" onClick={() => nav('sequences', id)}>
              蛋白序列与 ESM-2
            </button>
          )}
          {['target', 'gene', 'protein'].includes(kind) && (
            <button className="link" onClick={() => directExport(kind, id, 'go')}>
              下载 GO 注释
            </button>
          )}
          <button className="link" disabled={!current?.items?.length} onClick={() => download([tab])}>
            导出本组所有页
          </button>
        </div>
      </div>
      {!current ? (
        <p className="empty" role="status">
          正在查询{labels[tab]}…
        </p>
      ) : current.error ? (
        <p role="alert">
          {current.error}{' '}
          <button className="link" onClick={() => more(1)}>
            重试
          </button>
        </p>
      ) : !current.items.length ? (
        <p className="empty">当前快照未找到直接关联的{labels[tab]}。</p>
      ) : (
        <>
          <Table labels={[...Object.values(fields[tab]), '查看']}>
            {current.items.map((r, i) => (
              <tr key={i}>
                {Object.keys(fields[tab]).map((k) => (
                  <td key={k}>{cell(r, k)}</td>
                ))}
                <td>
                  {tab === 'genes' ? (
                    <button className="link" onClick={() => directExport('gene', r.gene_id)}>
                      GO 与 TSS
                    </button>
                  ) : tab === 'targets' ? (
                    <button className="link" onClick={() => inspect('targets', r.target_id)}>
                      靶点详情
                    </button>
                  ) : tab === 'activity' ? (
                    <button className="link" onClick={() => inspect('activities', r.activity_id)}>
                      测定详情
                    </button>
                  ) : r.compound_id ? (
                    <button className="link" onClick={() => inspect('compound', r.compound_id)}>
                      分子详情
                    </button>
                  ) : r.transcript_id ? (
                    <button className="link" onClick={() => inspect('rna', r.transcript_id)}>
                      转录本详情
                    </button>
                  ) : r.accession && r.has_sequence !== false ? (
                    <button className="link" onClick={() => nav('sequences', r.accession)}>
                      蛋白序列
                    </button>
                  ) : (
                    '—'
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {(current.page > 1 || current.more) && <Pager page={current.page} more={current.more} go={more} />}
        </>
      )}
    </section>
  )
}
