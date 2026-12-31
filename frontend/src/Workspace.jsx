import React, { useState, useEffect, useRef } from 'react'
import { Icon, Table, Pager } from './shared'
import { api } from './api'
import { Molecule } from './GoStudy'

function useRows(path, revision, notify) {
  const [rows, setRows] = useState(null)
  useEffect(() => {
    let live = true
    setRows(null)
    api(path)
      .then((r) => {
        if (live) setRows(r)
      })
      .catch((e) => {
        if (live) {
          notify(e.message)
          setRows([])
        }
      })
    return () => {
      live = false
    }
  }, [path, revision])
  return rows
}

export function Audit({ notify }) {
  const [page, go] = useState(1),
    [filter, set] = useState({ actor: '', action: '' }),
    [draft, change] = useState(filter)
  const log = useRows('/admin/log?' + new URLSearchParams({ ...filter, page, size: 20 }), 0, notify)
  return (
    <article className="panel">
      <h2>维护记录</h2>
      <form
        className="toolbar"
        onSubmit={(e) => {
          e.preventDefault()
          go(1)
          set(draft)
        }}
      >
        <input
          aria-label="操作人"
          placeholder="管理员用户名"
          value={draft.actor}
          onChange={(e) => change({ ...draft, actor: e.target.value })}
        />
        <select
          aria-label="操作类别"
          value={draft.action}
          onChange={(e) => change({ ...draft, action: e.target.value })}
        >
          <option value="">全部操作</option>
          <option value="create">新建集合</option>
          <option value="revise">修改理由</option>
        </select>
        <button className="primary">筛选日志</button>
      </form>
      {!log?.length ? (
        <div className="empty">{log ? '暂无操作记录' : '读取中…'}</div>
      ) : (
        log.map((a, i) => (
          <p key={i}>
            {a.logged_at} · {a.actor} · {a.action} · {a.old_value || '—'} → {a.new_value}
          </p>
        ))
      )}
      <Pager page={page} more={log?.length === 20} go={go} />
    </article>
  )
}

export function Dialog({ dialog, open, setSession, saved, sid, inspect, directExport, find, nav }) {
  const ref = useRef(null),
    [busy, setBusy] = useState(false),
    [err, setError] = useState('')
  const [key] = useState(() => crypto.randomUUID())
  const { kind, record: r } = dialog
  const close = () => open(null)
  useEffect(() => {
    const el = ref.current
    el.showModal()
    return () => el.close()
  }, [])
  async function submit(e) {
    e.preventDefault()
    if (busy) return
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true)
    setError('')
    try {
      if (kind === 'login') {
        await api('/login', { username: fields.username.trim(), password: fields.password })
        setSession(await api('/session'))
        close()
      } else if (kind === 'new') {
        const res = await api('/admin/' + sid + '/sets', {
          key,
          name: fields.name.trim(),
          reason: fields.reason.trim(),
          target: dialog.target,
          kind: fields.measure,
          cap: Number(fields.cap),
        })
        saved('已保存 ' + res.count + ' 个候选化合物')
      } else if (kind === 'edit') {
        await api(
          '/admin/sets/' + r.request_key,
          { version: r.version, reason: fields.reason.trim(), compound: r.compound_id },
          'PATCH',
        )
        saved('已更新入选理由')
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <button aria-label="关闭" disabled={busy} className="close" onClick={close}>
        ×
      </button>
      <form onSubmit={submit}>
        {kind === 'resource' && <Resource {...{ r, sid, directExport, inspect, find, nav }} />}
        {kind === 'login' && (
          <>
            <h2>账号登录</h2>
            <p>普通用户可检索和导出，管理员可维护候选集合。</p>
            <label>
              用户名
              <input required name="username" autoComplete="username" />
            </label>
            <label>
              密码
              <input required type="password" name="password" autoComplete="current-password" />
            </label>
          </>
        )}
        {kind === 'evidence' && <Evidence {...{ r, sid, inspect }} />}
        {kind === 'new' && (
          <>
            <h2>新建候选集合</h2>
            <p>{dialog.target} · 按靶点、类型和上限筛选全部合格精确测定，不沿用列表的化合物和单位限制</p>
            <label>
              集合名称
              <input required maxLength="100" name="name" />
            </label>
            <label>
              测定类型
              <select name="measure" defaultValue={dialog.measure}>
                {dialog.eligible.map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label>
              浓度上限（nM）
              <input
                required
                type="number"
                min="1e-12"
                max="1e15"
                step="any"
                name="cap"
                defaultValue={dialog.cap}
              />
            </label>
          </>
        )}
        {kind === 'edit' && (
          <>
            <h2>编辑理由</h2>
            <p>
              {r.name} · {r.compound_id}
            </p>
          </>
        )}
        {(kind === 'edit' || kind === 'new') && (
          <label>
            入选理由
            <input required maxLength="200" name="reason" defaultValue={r?.reason || ''} />
          </label>
        )}
        {err && (
          <p role="alert" className="error">
            {err}
          </p>
        )}
        {kind !== 'evidence' && kind !== 'resource' && (
          <button disabled={busy} className="primary">
            {kind === 'login' ? '登录' : '保存'}
          </button>
        )}
      </form>
    </dialog>
  )
}

function Resource({ r, sid, directExport, inspect, find, nav }) {
  return (
    <>
      <h2>{r.name || r.transcript_id || r.compound_id || r.accession}</h2>
      {r.transcript_id ? (
        <>
          <div className="toolbar">
            <button className="link" type="button" onClick={() => directExport('gene', r.gene_id)}>
              下载该基因 GO
            </button>
            <button className="link" type="button" onClick={() => directExport('gene', r.gene_id, 'tss')}>
              查看该基因 TSS
            </button>
          </div>
          <p>
            {r.species} · 版本 {r.version} · {r.gene_id} · {r.symbol} · {r.biotype}
          </p>
          <p>
            {r.assembly} · {r.region}:{r.start_pos}–{r.end_pos}
          </p>
          <p>翻译产物 {r.translation_id || '—'}</p>
          {(r.accessions || '')
            .split(', ')
            .filter(Boolean)
            .map((a) => (
              <button type="button" key={a} className="link" onClick={() => inspect('protein', a)}>
                蛋白 {a} →
              </button>
            ))}
        </>
      ) : (
        <>
          {r.compound_id && (
            <p>
              {r.compound_id} · 最高阶段 {r.max_phase ?? '未知'}
            </p>
          )}
          <p>{r.canonical_smiles || r.function_text}</p>
          {r.compound_id ? (
            <button type="button" className="link" onClick={() => find('activity', r.compound_id)}>
              查看活性测定 →
            </button>
          ) : (
            <button type="button" className="link" onClick={() => find('rna', r.accession)}>
              查看关联 RNA →
            </button>
          )}
          {r.accession && (
            <>
              <button type="button" className="link" onClick={() => nav('sequences', r.accession)}>
                查看蛋白序列与 FASTA
              </button>
              <button type="button" className="link" onClick={() => find('go', r.accession)}>
                查看 GO 证据 →
              </button>
              <button type="button" className="link" onClick={() => directExport('protein', r.accession)}>
                下载蛋白 GO
              </button>
            </>
          )}
          {r.compound_id && <Molecule key={sid + r.compound_id} sid={sid} cid={r.compound_id} />}
          <h3>{r.compound_id ? '作用机制记录' : '关联靶点'}</h3>
          {r.compound_id && <button type="button" className="link" onClick={() => find('drugs',r.compound_id)}>查看全部关联靶点和测定 →</button>}
          {!r.links?.length && <p>{r.compound_id ? '本快照未收录作用机制，可继续查看活性测定。' : '暂无关联记录'}</p>}
          {r.links?.map((l, i) => (
            <div key={i} className="result">
              <button
                type="button"
                className="link"
                disabled={!l.target_id}
                onClick={() => inspect('targets', l.target_id)}
              >
                {l.target_id || '未指定靶点'} · {l.name}
              </button>
              <p>
                {l.action_type} {l.description}
              </p>
              {l.source_ids?.length > 1 && (
                <details>
                  <summary>合并显示 {l.source_ids.length} 条来源</summary>ChEMBL 机制 ID ·{' '}
                  {l.source_ids.join('、')}
                </details>
              )}
            </div>
          ))}
        </>
      )}
    </>
  )
}
function Evidence({ r, sid, inspect }) {
  const bins = ['<1', '1–10', '10–100', '100–1k', '1k–10k', '≥10k'],
    dist = r.distribution
  return (
    <>
      <small>ChEMBL · 快照 #{sid}</small>
      <h2>
        测定 {r.activity_id} · {r.standard_type || '未标注类型'}
      </h2>
      <div className="values">
        <div>
          <small>发表值 · {r.published_type || '—'}</small>
          <strong>
            {r.published_relation} {r.published_value ?? '—'} {r.published_units}
          </strong>
        </div>
        <Icon name="arrow" />
        <div>
          <small>标准值 · {r.standard_type || '—'}</small>
          <strong>
            {r.standard_relation} {r.standard_value ?? '—'} {r.standard_units}
          </strong>
        </div>
      </div>
      <div className="between">
        <button className="link" type="button" onClick={() => inspect('compound', r.compound_id)}>
          分子 {r.compound_id} →
        </button>
        <button className="link" type="button" onClick={() => inspect('targets', r.target_id)}>
          靶点 {r.target_id} →
        </button>
      </div>
      <dl>
        <dt>
          实验 {r.assay_id} · 置信度 {r.confidence_score ?? '未知'} · 靶点关系 {r.relationship_type || '—'}
        </dt>
        <dd>
          {r.description || '无实验描述'}
          {r.variant_description && <p>变体 {r.variant_description}</p>}
        </dd>
        <dt>质量筛选</dt>
        <dd>
          {r.value_nm != null ? '合格精确值 · ' + r.value_nm + ' nM' : '未纳入精确值筛选'}{' '}
          {r.potential_duplicate ? '· 疑似重复' : ''} {r.data_validity_comment}
        </dd>
        {dist && (
          <>
            <dt>同实验 · {r.standard_type} 浓度分布（nM）</dt>
            <dd>
              <small>
                整场实验参照，不继承列表筛选。纳入 {dist.included} / {dist.total}{' '}
                条。排除不等号、非正值、质量标记异常和无法换算的记录。
              </small>
              {!!dist.included && (
                <>
                  <div className="dist">
                    {dist.bins.map((n, i) => (
                      <div key={i}>
                        <b>{n}</b>
                        <i style={{ height: (n * 46) / Math.max(...dist.bins) + 'px' }} />
                        <small>{bins[i]}</small>
                      </div>
                    ))}
                  </div>
                  <small>区间含左端点，不含右端点。1k = 1,000。</small>
                </>
              )}
            </dd>
          </>
        )}
        <dt>来源文档 {r.document_id || '未收录'}</dt>
        <dd>
          {r.title}
          <p>
            {r.journal} {r.pub_year}
          </p>
          {r.pubmed_id && (
            <a
              href={'https://pubmed.ncbi.nlm.nih.gov/' + r.pubmed_id + '/'}
              target="_blank"
              rel="noopener noreferrer"
            >
              PubMed {r.pubmed_id} ↗
            </a>
          )}
          {r.doi && (
            <a href={'https://doi.org/' + r.doi} target="_blank" rel="noopener noreferrer">
              DOI {r.doi} ↗
            </a>
          )}
        </dd>
      </dl>
    </>
  )
}
