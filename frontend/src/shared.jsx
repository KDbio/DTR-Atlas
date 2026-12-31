import React from 'react'
const icons = {
  dna: 'M4 3c0 12 16 6 16 18M20 3C20 15 4 9 4 21M6 6h12M6 18h12M9 9h6M9 15h6',
  user: 'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0',
  search: 'M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M16 16l5 5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  target: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 11v2',
  flask: 'M8 3h8M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M8 14h8',
  book: 'M5 3h14v18H5zM8 8h8M8 12h8M8 16h4',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  arrow: 'M3 12h17m-6-6 6 6-6 6',
  right: 'm9 6 6 6-6 6',
}

export function Icon({ name }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={icons[name]} />
    </svg>
  )
}
export const { resources, columns, subtitles, sections, tone, type, status } = {
  resources: {
    drugs: {
      label: '药物与化合物',
      icon: 'flask',
      hint: '药物英文名或 ChEMBL 分子编号',
      desc: '查分子结构、研发阶段、作用机制与靶点',
      examples: ['GEFITINIB', 'CHEMBL939'],
    },
    targets: {
      label: '靶点',
      icon: 'target',
      hint: '基因、靶点、ChEMBL 或 UniProt ID',
      desc: '查物种、蛋白组件、关联药物和测定',
      examples: ['EGFR', 'CHEMBL203', 'P00533'],
    },
    genes: {
      label: '基因',
      icon: 'dna',
      hint: '基因符号或 Ensembl 基因编号',
      desc: '按物种查找基因、转录本和相关蛋白',
      examples: ['EGFR', 'TP53', 'ENSG00000146648'],
    },
    proteins: {
      label: '蛋白质',
      icon: 'book',
      hint: 'UniProt 编号、基因符号或英文蛋白名称',
      desc: '查找 UniProt 蛋白、关联基因、功能和化合物',
      examples: ['P00533', 'EGFR'],
    },
    rna: {
      label: 'RNA 转录本',
      icon: 'dna',
      hint: '输入基因符号或完整的 ENS、UniProt 编号',
      desc: '查基因、转录本版本、坐标与翻译产物',
      examples: ['ENST00000275493', 'P00533', 'EGFR'],
    },
    go: {
      label: '功能与 GO 注释',
      icon: 'book',
      hint: '输入 GO 编号、英文术语、基因符号或蛋白编号',
      desc: '查蛋白功能、GO 术语与证据来源',
      examples: ['P00533', 'GO:0007166'],
    },
    activity: {
      label: '活性测定',
      icon: 'pulse',
      hint: '输入测定 ID 或完整的 ChEMBL 分子、靶点、实验编号',
      desc: '查实验、数值、关系符、单位与文献',
      examples: ['CHEMBL203', '32260'],
    },
  },
  columns: {
    targets: [
      ['name', '靶点名称'],
      ['chembl_id', 'ChEMBL ID'],
      ['symbol', '基因'],
      ['target_type', '类型'],
      ['organism', '物种'],
      ['mechanisms', '机制来源数'],
    ],
    drugs: [
      ['compound_id', 'ChEMBL ID'],
      ['name', '分子名称'],
      ['max_phase', '最高阶段'],
      ['mechanisms', '机制来源数'],
    ],
    genes: [
      ['gene_id', '基因编号'],
      ['symbol', '基因符号'],
      ['species', '物种'],
      ['version', '版本'],
      ['assembly', '组装'],
      ['region', '染色体'],
      ['transcripts', '转录本数'],
    ],
    proteins: [
      ['accession', 'UniProt'],
      ['symbol', '基因符号'],
      ['name', '蛋白名称'],
      ['taxon_id', '物种编号'],
      ['has_sequence', '序列'],
      ['annotated', '蛋白来源记录'],
    ],
    rna: [
      ['transcript_id', '转录本'],
      ['version', '版本'],
      ['symbol', '基因'],
      ['species', '物种'],
      ['biotype', '类型'],
      ['accessions', '关联蛋白'],
    ],
    go: [
      ['accession', '蛋白'],
      ['symbol', '基因'],
      ['go_id', 'GO 编号'],
      ['name', '术语'],
      ['evidence', '证据'],
      ['gene_product_id', '注释对象'],
      ['qualifier', '限定词'],
      ['eco', 'ECO'],
      ['refs', '参考编号'],
      ['annotated_on', '注释日期'],
      ['assigned_by', '来源机构'],
      ['evidence_source', '数据来源'],
    ],
    activity: [
      ['activity_id', '测定 ID'],
      ['compound_id', '化合物'],
      ['target_id', '靶点'],
      ['assay_id', '实验'],
      ['standard_type', '类型'],
      ['standard_relation', '关系'],
      ['standard_value', '标准值'],
      ['standard_units', '单位'],
      ['document_id', '文档'],
    ],
  },
  subtitles: {
    study: '按功能查找蛋白，再分别查看 RNA 映射、分子指纹和 64 维结构向量。',
    sequences: '查找 ChEMBL 组件序列，查看 ESM-2 表示或下载 FASTA 和 NPZ。',
    exports: '批量打包多条记录，或预览单个对象的 GO 注释和转录起始位点。',
    overview: '药物、靶点与 RNA 功能注释数据库',
    targets: '按名称、来源编号、基因符号或蛋白编号检索',
    compare: '按化合物比较两个靶点，或在同一实验和同一测定类型内查看浓度分布。',
    sets: '查看筛选规则、入选理由和支持测定',
    audit: '仅管理员可见 · 最近 100 次变更',
  },
  sections: { drugs: '关联药物', activities: '活性测定', maps: 'RNA 转录本', go: '功能与 GO' },
  tone(i) {
    const color = ['#41709c', '#138f87', '#507dd7', '#9071ce', '#eba752', '#2771a5', '#af6987'][i]
    return { color, background: color + '15' }
  },
  type(k) {
    return (
      {
        'SINGLE PROTEIN': '单一蛋白',
        'CELL-LINE': '细胞系',
        ORGANISM: '生物体',
        'PROTEIN COMPLEX': '蛋白复合物',
        'PROTEIN FAMILY': '蛋白家族',
      }[k] || k
    )
  },
  status(s) {
    return (
      {
        verified: '已核实',
        pending: '待补充',
        not_applicable: '不适用',
        version_mismatch: '版本差异',
        ambiguous: '待核对',
        unmapped: '未映射',
      }[s] || s
    )
  },
}
export function negatedGo(row) {
  return /(^|[|,\s])NOT($|[|,\s])/i.test(row.qualifier || '')
}

export function sequenceCheck(row) {
  return ({ rna_changed_same_protein: 'RNA 已变，蛋白一致', protein_changed: '蛋白序列有变化', identical: '两版序列一致' })[row.sequence_check] || status(row.mapping_status)
}
export function Pager({ page, more, go }) {
  return (
    <div className="pager">
      <button disabled={page <= 1} onClick={() => go(page - 1)}>
        上一页
      </button>
      第 {page} 页
      <button disabled={!more} onClick={() => go(page + 1)}>
        下一页
      </button>
    </div>
  )
}
export function Table({ labels, children }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {labels.map((l, i) => (
              <th key={i}>{l}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
