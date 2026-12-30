function test(label, run) {
  run()
  console.log('PASS', label)
}
import assert from 'assert'
import { exportPath, canDownload } from '../src/exportRules.mjs'
test('GO 预览与下载使用同一对象和分类', () => {
  assert.equal(
    exportPath(10, { kind: 'gene', id: 'ENSG00000146648' }, 'go', 'molecular_function', true),
    '/10/exports/gene/ENSG00000146648/go?aspect=molecular_function',
  )
})
test('TSS 只发送同链重叠参数，不带 GO 分类', () => {
  assert.equal(
    exportPath(10, { kind: 'target', id: 'CHEMBL203' }, 'tss', 'molecular_function', true),
    '/10/exports/target/CHEMBL203/tss?hits=1',
  )
})
test('无结果和超限禁止下载', () => {
  for (const p of [
    null,
    { total: 0, limit: 20000 },
    { total: 1, limit: 1, overflow: true },
    { total: 20001, limit: 20000 },
  ])
    assert.equal(canDownload(p), false)
  assert.equal(canDownload({ total: 20000, limit: 20000 }), true)
})
