import React, { useState, useEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { resources, subtitles, Icon } from './shared'
import { api } from './api'
import { Home, Search, Results } from './Directory'
import GoStudy from './GoStudy'
import Downloads from './Downloads'
import { Batch } from './Related'
import { Sequences } from './Sequences'
import Target from './Target'
import Compare, { Collections } from './Compare'
import { Dialog, Audit } from './Workspace'

const empty = { stats: { mapping: {} }, jobs: [], types: [] }
function route() {
  const page = location.pathname.split('/')[1]
  return Object.hasOwn(resources, page) ||
    ['study', 'compare', 'sets', 'exports', 'audit', 'sequences'].includes(page)
    ? page
    : 'overview'
}
function Atlas() {
  const [session, setSession] = useState(null),
    [snapshots, setSnapshots] = useState([])
  const [notice, notify] = useState('')
  useEffect(() => {
    Promise.all([api('/session'), api('/snapshots')])
      .then(([user, list]) => {
        if (!list.length) throw Error('请先运行 python build_db.py demo')
        setSession(user)
        setSnapshots(list)
      })
      .catch((e) => notify(e.message))
  }, [])
  const [id, select] = useState(null)
  const sid = id ?? snapshots[0]?.snapshot_id
  if (!sid)
    return (
      <main className="shell">
        <div className="panel empty" role="status">
          {notice || '正在读取数据库…'}
        </div>
      </main>
    )
  return <Snapshot key={sid} {...{ session, setSession, sid, snapshots, select }} />
}

function Snapshot({ session, setSession, sid, snapshots, select }) {
  const admin = session.role_name === 'curator'
  const tabs = {
    overview: '资源首页',
    study: 'GO 关联',
    ...Object.fromEntries(Object.entries(resources).map(([k, r]) => [k, r.label])),
    sequences: '蛋白序列',
    exports: '数据下载',
    compare: '统计比较',
    sets: '候选集合',
    ...(admin ? { audit: '操作日志' } : {}),
  }
  const [page, setPage] = useState(() => (route() === 'audit' && !admin ? 'overview' : route()))
  const [comparison, setComparison] = useState(null)
  const [goStart, setGoStart] = useState(null)
  const [seqId, setSeqId] = useState(null)
  const [selected, setSelected] = useState(null)
  const [search, setSearch] = useState({ kind: resources[page] ? page : 'targets', q: '', linked: false })
  const [criteria, setCriteria] = useState({ num: 1, filter: '', phase: false, linked: false })
  const [dialog, open] = useState(null),
    [notice, notify] = useState(''),
    [exportStart, setExport] = useState(null)
  const [data, setData] = useState(empty),
    [summaryState, setSummary] = useState('loading')
  const [refresh, reload] = useState(0),
    [revision, revise] = useState(0)
  const request = useRef(0)
  useEffect(() => {
    let live = true
    setSummary('loading')
    api('/' + sid + '/resources')
      .then((d) => {
        if (live) {
          setData(d)
          setSummary('ready')
        }
      })
      .catch(() => {
        if (live) setSummary('failed')
      })
    return () => {
      live = false
    }
  }, [sid, refresh])
  function nav(name, start = null) {
    request.current++
    open(null)
    setSelected(null)
    notify('')
    if (!Object.hasOwn(tabs, name)) name = 'overview'
    const path = name === 'overview' ? '/' : '/' + name
    if (location.pathname !== path) history.pushState({}, '', path)
    if (name === 'compare') setComparison(start)
    if (name === 'study') setGoStart(start)
    if (name === 'exports') setExport(start)
    if (name === 'sequences') setSeqId(start)
    if (name === 'overview') setSearch({ kind: 'targets', q: '' })
    if (resources[name] && name !== search.kind) {
      setSearch({ kind: name, q: '' })
      setCriteria({ num: 1, filter: '', phase: false, linked: false })
    }
    setPage(name)
    window.scrollTo(0, 0)
  }
  function find(kind, q = '', linked = false) {
    nav(kind)
    setSearch({ kind, q: q.trim() })
    setCriteria({ num: 1, filter: '', phase: false, linked })
  }
  function navigate(name) {
    if (resources[name]) find(name)
    else nav(name)
  }
  useEffect(() => {
    const onBack = () => navigate(route())
    window.addEventListener('popstate', onBack)
    return () => window.removeEventListener('popstate', onBack)
  }, [admin])
  function directExport(kind, id, mode = 'go') {
    nav('exports', { kind, id, mode })
  }
  function detail(row) {
    request.current++
    open(null)
    notify('')
    setSelected(row)
    window.scrollTo(0, 0)
  }
  async function inspect(kind, id) {
    const seq = ++request.current
    open(null)
    notify('')
    try {
      const q = encodeURIComponent(id)
      const lookup = kind === 'rna' || kind === 'targets'
      const value = await api('/' + sid + '/' + (lookup ? 'find/' + kind + '?q=' : kind + '/') + q)
      if (seq !== request.current) return
      if (kind === 'targets') {
        const row = value.items.find((r) => r.chembl_id === id)
        if (row) detail(row)
        else notify('没有找到这个靶点')
      } else {
        const record = kind === 'rna' ? value.items.find((r) => r.transcript_id === id) : value
        if (record) open({ kind: kind === 'activities' ? 'evidence' : 'resource', record })
        else notify('本地未收录该转录本')
      }
    } catch (e) {
      if (seq === request.current) notify(e.message)
    }
  }
  async function logout() {
    try {
      await api('/logout', {})
      setSession({})
      if (page === 'audit') nav('overview')
      notify('已退出登录')
    } catch (e) {
      notify(e.message)
    }
  }
  const actions = { sid, admin, nav, find, open, notify, inspect, directExport, detail }
  return (
    <>
      <header>
        <div className="shell top">
          <button className="brand" onClick={() => nav('overview')}>
            <i>
              <Icon name="dna" />
            </i>
            DTR <span>Atlas</span>
          </button>
          <nav>
            {Object.entries(tabs).map(([id, label]) => (
              <button
                key={id}
                className={(selected ? 'targets' : page) === id ? 'active' : ''}
                onClick={() => navigate(id)}
              >
                {label}
              </button>
            ))}
          </nav>
          <div className="profile">
            <Icon name="user" />
            {admin ? '管理员' : '普通用户'}
            <button onClick={() => (session.username ? logout() : open({ kind: 'login' }))}>
              {session.username ? '退出' : '登录'}
            </button>
          </div>
        </div>
      </header>
      <main className="shell">
        {notice && (
          <div className="notice" role="status">
            {notice} <button onClick={() => notify('')}>关闭</button>
          </div>
        )}
        {selected ? (
          <Target
            key={selected.chembl_id}
            {...actions}
            selected={selected}
            previous={tabs[page]}
            back={() => {
              request.current++
              setSelected(null)
            }}
          />
        ) : (
          <>
            <div className="heading">
              <div>
                <h1>{page === 'overview' ? subtitles.overview : tabs[page]}</h1>
                <p>
                  {page === 'overview'
                    ? '从 GO 功能注释出发，查看蛋白与 RNA、关联化合物及分子表征。'
                    : resources[page]?.desc || subtitles[page]}
                </p>
              </div>
              <label className="snapshot">
                <span className="dot"></span>
                <select
                  value={sid}
                  onChange={(e) => select(Number(e.target.value))}
                  aria-label="选择数据快照"
                >
                  {snapshots.map((s) => (
                    <option key={s.snapshot_id} value={s.snapshot_id}>
                      {s.source_release.replace('_', ' ')} · {s.scope === 'pilot' ? '样例' : '全靶点目录'} #
                      {s.snapshot_id}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {(resources[page] || page === 'overview') && (
              <Search key={'search-' + page} {...{ search, find }} />
            )}
            {page === 'overview' && (
              <Home {...actions} {...{ data, summaryState }} reload={() => reload((n) => n + 1)} />
            )}
            {resources[page] && (
              <Results key={'list-' + page} {...actions} {...{ page, search, criteria, setCriteria, data }} />
            )}
            {page === 'study' && <GoStudy key={goStart?.go || 'study'} {...actions} start={goStart} />}
            {page === 'sequences' && <Sequences key={seqId ?? 'all'} {...actions} start={seqId} />}
            {page === 'exports' && (
              <>
                <Batch key={JSON.stringify(exportStart)} sid={sid} start={exportStart} />
                <Downloads sid={sid} start={exportStart} />
              </>
            )}
            {page === 'compare' && <Compare key={sid} {...actions} start={comparison} />}
            {page === 'sets' && <Collections key={sid} {...actions} {...{ session, revision }} />}
            {page === 'audit' && admin && <Audit notify={notify} />}
          </>
        )}
      </main>
      {dialog && (
        <Dialog
          {...actions}
          {...{ dialog, setSession }}
          saved={(msg) => {
            revise((x) => x + 1)
            nav('sets')
            notify(msg)
          }}
        />
      )}
    </>
  )
}
createRoot(document.getElementById('app')).render(<Atlas />)
