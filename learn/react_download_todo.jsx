// React 练习。只改这份副本，不会被正式网站加载。
// 在 WSL 项目根目录执行 .venv/bin/python learn/check_react.py
import React, {useState} from 'react'
import {canDownload, exportPath} from '../frontend/src/exportRules.mjs'

export function DownloadPractice({sid=10, gene='ENSG00000146648', preview, onDownload}){
  // TODO R1 用 useState 管理 aspect，初始值为空字符串。
  // 选择分类后新值由 setAspect 保存。把下面这一行替换掉。
  const [aspect, setAspect] = ['', () => {}]

  // TODO R2 用 canDownload 判断是否可以下载。空结果、超限、没有预览时禁用按钮。
  const allowed = false

  function save(){
    // TODO R3 通过 exportPath 构建基因的 GO 请求路径。
    // 给路径加 /api/v1 前缀和 &format=csv 后缀。调用 onDownload(url)。
    // 这里用回调接收 URL，练习不向数据库发请求。
  }
  return <section>
    <label>GO 分类
      <select value={aspect} onChange={event => setAspect(event.target.value)}>
        <option value="">全部 GO 分类</option>
        <option value="molecular_function">分子功能</option>
        <option value="biological_process">生物过程</option>
        <option value="cellular_component">细胞组分</option>
      </select>
    </label>
    <button type="button" disabled={!allowed} onClick={save}>下载 CSV</button>
  </section>
}
