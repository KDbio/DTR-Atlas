"""Read the actual PostgreSQL catalog. No passwords or application records are exported."""
import csv,json,sys,html,shutil,subprocess,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import local_db,build_db
from bulk_common import db
from psycopg.rows import dict_row
OUT=ROOT/'docs'/'database'
OUT.mkdir(exist_ok=True,parents=True)
TABLES="""molecule_model 固定分子投影模型
fingerprint_dictionary 去重的 Morgan 指纹
molecule_fingerprint 来源结构到指纹的映射
molecule_embedding 指纹在指定模型下的分子向量
aa_sequence 唯一氨基酸序列
component_sequence 快照内组件到原始序列的映射
esm_model 编码模型及参数
esm_feature 每个序列及模型的表示
dataset_snapshot 数据发布快照
source_file 快照的一个源文件
import_batch 快照与导入批次的关联
batch_manifest 可跨快照复用的批次清单
bulk_checkpoint 一个作业的已提交进度
import_reject 一条被拒绝的源记录
taxon 物种分类
taxon_alias 同一分类的来源别名
target 测定靶点
component 靶点组件
target_component 靶点与组件归属
enrichment_record 组件的外部补充状态
compound 化合物或药物
assay 实验定义及语境
document 证据来源文献
activity 一次测定
mechanism 药物作用机制
gene 基因及组装位置
transcript 转录本和基因组区间
rna_release_digest 一个版本归档文件中指定转录本的序列摘要
translation 翻译产物版本
cdna 一个转录本的核酸序列
protein 蛋白功能记录
protein_symbol 蛋白的首选基因符号
isoform 蛋白异构体归属
protein_transcript_map 显式异构体与转录本配对
rna_xref 原始转录本交叉引用
annotation 一条蛋白GO断言
go_term 一个GO术语
annotation_reference 一条注释的参考编号
tss_biosample 样本本体类型
tss_experiment 一项RAMPAGE实验
tss_track 一个已校验峰文件
tss_peak 来源文件中的一行峰区间
app_user 本地用户及角色
credential 用户登录校验信息
web_session 已签发的会话摘要
selection_rule 一条候选筛选规则
candidate_set 本地候选集合
candidate_member 集合内一个化合物
candidate_member_evidence 一条候选支持测定
audit_log 一次维护操作"""
names=dict(l.split(' ',1) for l in TABLES.splitlines())
labels="""weights PCA均值和投影矩阵FP32小端
fp_key Morgan指纹字节的SHA-256
smiles_sha 原始SMILES文本的SHA-256
fingerprint Morgan指纹2048位
embedding 64维PCA向量FP32小端
aa_sha256 氨基酸序列SHA-256
residues ChEMBL氨基酸单字母序列
model_key 模型与计算方法版本键
weights_sha256 模型文件SHA-256
model_url 模型权重来源
model_layer 取表示的层号
embedding_dim 每个残基向量维数
window_aa 最大分段长度
vocabulary 按token编号排列的词表
encoding_method 分段与池化规则
token_ids 每个残基的词表编号uint8
residue_f16 逐残基向量矩阵FP16小端行主序
snapshot_id 本地快照编号
source_release 目录发布号
manifest_sha256 数据清单SHA-256
scope 快照范围pilot或catalog
imported_at 事务登记时间
source_file_id 来源文件内部编号
file_label 快照内源文件标签
url 原始下载地址
sha256 文件SHA-256
retrieved_at 来源文件获取时间
batch_key 输入批次摘要
uniprot_release UniProt发布号
ensembl_release Ensembl发行号
job 作业名或输入文件名
cursor_id 最后提交的来源游标
n 本作业累计处理行数
complete 作业是否已完成核验
updated_at 最近检查点时间
record_key 被拒绝行的来源标识
reason 记录被拒绝或被纳入的理由
taxon_id NCBI分类编号
organism 物种名称
source_name 数据源使用的别名
chembl_id ChEMBL靶点编号
name 对象显示名称
target_type 靶点类别
unclassified_name 无分类编号时保留的原名称
chembl_component_id ChEMBL组件编号
component_type 组件种类
accession 来源登录号，蛋白使用UniProt
description 来源描述
relationship 组件与靶点的关系
provider 外部注释服务名称
status 本地补充或核对状态
compound_id ChEMBL分子编号
canonical_smiles 规范化结构字符串
max_phase 来源最高研发阶段
assay_id ChEMBL实验编号
target_id ChEMBL靶点编号
document_id ChEMBL文档编号
assay_type 实验分类代码
confidence_score 来源的靶点关联置信分
relationship_type 实验与靶点的关系代码
variant_description 变体说明
pubmed_id PubMed编号
doi 数字对象标识符
title 文章题名
pub_year 出版年份
journal 期刊
activity_id ChEMBL测定编号
published_type 文献原始测定指标
published_relation 发表值关系符
published_value 发表数值
published_units 发表单位
standard_type 标准测定指标
standard_relation 标准值关系符
standard_value 标准数值
standard_units 标准单位
potential_duplicate 来源标注的潜在重复
data_validity_comment 原始质量备注
mechanism_id ChEMBL机制编号
action_type 作用类型
gene_id Ensembl基因稳定编号
version 记录版本号
symbol 首选基因符号
species 物种名
assembly 参考基因组组装
region 染色体或序列区域
transcript_id Ensembl转录本稳定编号
biotype 转录本生物类型
is_canonical 是否主转录本
start_pos 基因组左端，1起算且包含
end_pos 基因组右端，1起算且包含
strand 链方向，1正链，-1负链
translation_id Ensembl翻译产物编号
sequence cDNA核苷酸序列
function_text 蛋白功能文本
isoform_id 蛋白异构体编号
ref_transcript_version 交叉引用的转录本版本
ref_gene_id 交叉引用的基因编号
ref_gene_version 引用的基因版本
ref_translation_id 引用的翻译产物编号
ref_translation_version 引用的翻译产物版本
isoform_label 来源异构体原始标签
ref_version 引用的转录本版本
ref_gene 来源基因标识原文
ref_translation 来源翻译产物标识原文
annotation_id 快照内注释证据编号
form_suffix GO 产物后缀，含连字符
with_from GO 证据支持对象原文
extension 注释扩展表达式
source_line 来源文件行号（含表头）
transcript_version 归档文件中的转录本版本
sequence_sha256 归档序列的 SHA-256 校验值
go_id GeneOntology术语编号
qualifier 注释限定词，保留NOT
evidence GO证据代码
eco 证据本体编号
assigned_by 注释提交机构
annotated_on 来源注释日期
aspect GO三大类别
is_obsolete 术语是否已废弃
reference_id 参考文献或外部证据标识
term_id 生物样本本体编号
term_name 样本类型名称
experiment ENCODE实验编号
genome_annotation 原始基因组注释版本
md5sum ENCODE文件校验值
line_no BED文件行号，从1开始
chrom BED染色体名称
start0 BED左端，0起算且包含
end0 BED右端，不包含
bed_score 来源峰分数，非表达量
username 本地登录名
role_name reader或curator
password_hash 带盐口令摘要
token_hash 会话令牌摘要
expires_at 会话失效时间
owner_name 规则或集合的所有者
rule_name 所有者在快照中的规则标识
max_nm 合格精确浓度上限
request_key 用户内幂等请求键
request_hash 规范化请求的SHA-256
archived_at 归档时间
review_status 成员复核状态
event_id 本地审计事件序号
actor 执行操作的用户
action 操作类型与目标
logged_at 操作记录时间
old_value 变更前的内容
new_value 变更后的内容"""
labels=dict(x.split(' ',1) for x in labels.splitlines())
groups=[('08','化合物指纹与结构向量','molecule_model fingerprint_dictionary molecule_fingerprint molecule_embedding','ChEMBL 37 结构、RDKit Morgan 指纹、冻结的 PCA 投影'),('07','蛋白序列与模型','aa_sequence component_sequence esm_model esm_feature','ChEMBL 37 与本地 ESM-2 推理'),('01','来源、快照与批次','dataset_snapshot source_file batch_manifest import_batch import_reject bulk_checkpoint','本地导入器及发布清单'),
 ('02','靶点及实验依据','taxon taxon_alias target component target_component enrichment_record compound assay document activity mechanism','ChEMBL 37，补充状态由本地维护'),
 ('03','蛋白、转录本及功能注释','gene transcript rna_release_digest translation cdna protein protein_symbol isoform protein_transcript_map rna_xref annotation go_term annotation_reference','UniProt、Ensembl 116、QuickGO 及 GO Basic'),
 ('04','起始峰与实验','tss_biosample tss_experiment tss_track tss_peak','ENCODE GRCh38 RAMPAGE V24'),
 ('05','维护、授权及证据','app_user credential web_session selection_rule candidate_set candidate_member candidate_member_evidence audit_log','本地账户及维护事务')]
source={t:x for _,_,tables,x in groups for t in tables.split()}
for t in ['gene','transcript','translation','cdna']:source[t]='Ensembl，版本见批次或GTF标签'
for t in ['protein','protein_symbol','isoform','rna_xref']:source[t]='UniProt，版本见来源文件和批次'
source['rna_release_digest']='Ensembl 115、116 cDNA 与蛋白质 FASTA'
source['protein']=source['protein_symbol']='UniProtKB 或 QuickGO 中同编号的蛋白记录'
def get(c,q):
    with c.cursor(row_factory=dict_row) as cur:return cur.execute(q).fetchall()
def write(name,headers,data):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator="\n");w.writerow(headers);w.writerows(data)
def catalog(c):
    columns=get(c,"""SELECT relname AS t,attname AS k,format_type(atttypid,atttypmod) AS typ,
      attnotnull AS required,attidentity AS identity,pg_get_expr(d.adbin,d.adrelid) AS def
      FROM pg_class r JOIN pg_attribute a ON r.oid=a.attrelid
      LEFT JOIN pg_attrdef d ON (d.adrelid,d.adnum)=(r.oid,a.attnum)
      WHERE r.relnamespace='drugtarget'::regnamespace AND r.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
      ORDER BY relname,attnum""")
    cons=get(c,"""SELECT conrelid::regclass::text AS t,conname AS id,contype AS kind,pg_get_constraintdef(oid) AS definition,
         ARRAY(SELECT attname FROM unnest(conkey) WITH ORDINALITY z(n,i) JOIN pg_attribute ON attrelid=conrelid AND attnum=n ORDER BY i) AS fields,
         nullif(confrelid,0)::regclass::text AS parent,convalidated AS valid
         FROM pg_constraint WHERE connamespace='drugtarget'::regnamespace ORDER BY 1,2""")
    indexes=get(c,"SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='drugtarget' ORDER BY 1,2")
    triggers=get(c,"""SELECT tgrelid::regclass::text AS t,tgname AS name,pg_get_triggerdef(oid) AS def
     FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN (SELECT oid FROM pg_class WHERE relnamespace='drugtarget'::regnamespace) ORDER BY 1,2""")
    views=get(c,"""SELECT relname,relkind,pg_get_viewdef(oid,true) AS def FROM pg_class WHERE relnamespace='drugtarget'::regnamespace AND relkind IN ('v','m') ORDER BY 1""")
    return columns,cons,indexes,triggers,views
def render(code,title,tables,columns,cons):
    ids=set(tables)
    pk={x['t']:x['fields'] for x in cons if x['kind']=='p'}
    required={(x['t'],x['k']) for x in columns if x['required']}
    lines=['digraph DTR {','graph [bgcolor="#f7fafc",rankdir=LR,ranksep="1.25",nodesep=".42",pad=".36",splines=polyline,fontname="sans-serif",fontcolor="#123854",fontsize=21,labelloc=t,label="DTR ATLAS    /    '+code+'    '+title+'"];',
       'node [shape=plain,fontname="sans-serif"];','edge [fontname="sans-serif",fontsize=10,fontcolor="#174762",color="#54839a",arrowsize=.65,dir=forward];']
    for t in sorted(ids):
        keys=pk[t]
        cols=[x for x in columns if x['t']==t]
        body=[]
        for x in sorted(cols if code not in ('00','06') else [col for col in cols if col['k'] in keys],key=lambda x:x['k'] not in keys):
            k=x['k']
            key=('PK ' if k in keys else '')+('FK' if any(f['kind']=='f' and f['t']==t and k in f['fields'] for f in cons) else '')
            body.append(f'<TR><TD ALIGN="LEFT"><FONT COLOR="#087666">{key or "&#160;"}</FONT></TD><TD ALIGN="LEFT">{k}</TD><TD ALIGN="LEFT"><FONT COLOR="#577189">{x["typ"].replace("timestamp with time zone","timestamptz")}{" " if x["required"] else " ?"}</FONT></TD></TR>')
        lines.append('"'+t+'" [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="8" COLOR="#bad2de" BGCOLOR="white"><TR><TD COLSPAN="3" ALIGN="LEFT" BGCOLOR="#153c5b"><FONT COLOR="white"><B>'+t+'</B></FONT></TD></TR><TR><TD COLSPAN="3" ALIGN="LEFT" BGCOLOR="#e0efef">'+names[t]+'</TD></TR>'+''.join(body)+'</TABLE>>];')
    for f in cons:
        t,parent=f['t'],f['parent']
        if f['kind']!='f' or t not in ids or parent not in ids:continue
        a='1' if all((t,k) in required for k in f['fields']) else '0..1'
        b='0..1' if set(pk[t])<=set(f['fields']) else '0..N'
        lines.append(f'"{parent}" -> "{t}" [arrowtail=none,arrowhead=vee,label="{a}   →   {b}"];')
    # Logical associations are not foreign keys. Include them in a separate conceptual diagram.
    if code in ('00','08'):
        lines.append('"compound" -> "molecule_fingerprint" [style=dashed,color="#b67432",label="SMILES SHA-256"];')
    if code=='00':
        for a,b,text in [('component','protein','accession'),('transcript','tss_peak','same strand / GRCh38'),('activity','candidate_member_evidence','snapshot + activity'),('compound','candidate_member','snapshot + compound')]:
            lines.append(f'"{a}" -> "{b}" [style=dashed,color="#b67432",arrowtail=none,arrowhead=vee,label="{text}"];')
    lines.append('}')
    (OUT/('ER-'+code+'.dot')).write_text('\n'.join(lines))
def main():
    with db() as c:cols,cons,idx,trig,views=catalog(c)
    assert {x['t'] for x in cols}==set(names)==set(source)
    assert not {x['k'] for x in cols}-set(labels),{x['k'] for x in cols}-set(labels)
    primary={x['t']:x['fields'] for x in cons if x['kind']=='p'}
    assert len(primary)==50
    units=dict(residues='aa',window_aa='aa',embedding_dim='维',start_pos='bp',end_pos='bp',start0='bp',end0='bp',max_nm='nM',published_value='published_units',standard_value='standard_units',n='行',sequence='nt',pub_year='年',bed_score='0–1000')
    nulls=dict(archived_at='仍有效',qualifier='来源未给限定词',target_id='未指定作用对象',document_id='无直接文档，测定可回查实验来源',translation_id='未记录翻译产物',published_units='来源未给单位',standard_units='无标准单位',potential_duplicate='未标注，排除出合格值',old_value='新增操作无旧值',unclassified_name='通常由taxon提供显示名',data_validity_comment='无质量备注')
    rows=[]
    for x in cols:
        t,k=x['t'],x['k']
        kind=('PK ' if k in primary[t] else '')+('FK' if any(f['kind']=='f' and f['t']==t and k in f['fields'] for f in cons) else '')
        rows.append([t,names[t],k,x['typ'],kind,'必需' if x['required'] else '可空',x['def'] or ('IDENTITY' if x['identity'] else ''),('投影权重 SHA-256' if k=='model_key' and t.startswith('molecule_') else labels[k]),units.get(k,'—'),'禁止 NULL' if x['required'] else nulls.get(k,'未提供或不适用，不能当作零'),source[t],'snapshot_id' if 'snapshot_id' in [z['k'] for z in cols if z['t']==t] else '冻结权重与指纹规范 v1' if t.startswith('molecule_') or t=='fingerprint_dictionary' else '随业务键或父记录'])
    write('数据字典.csv',['表','一行的含义','列','PostgreSQL 类型','键','必需性','默认值','字段含义','单位或量纲','缺失语义','来源','版本关联'],rows)
    write('约束.csv',['表','名称','类别','定义','已验证','删除语义'],[(x['t'],x['id'],dict(p='主键',u='唯一',f='外键',c='检查')[x['kind']],x['definition'],x['valid'],'NO ACTION' if x['kind']=='f' else '') for x in cons])
    write('索引.csv',['表或物化视图','索引','定义'],[x.values() for x in idx])
    write('触发器.csv',['表','名称','定义'],[x.values() for x in trig])
    write('视图.csv',['名称','类型','查询定义'],[(v['relname'],'普通视图' if v['relkind']=='v' else '物化视图',v['def']) for v in views])
    write('关系模式.csv',['表','含义','主键','附加唯一约束（可能含超键）','父表','非主键字段'],[(t,names[t],', '.join(primary[t]),' / '.join(', '.join(x['fields']) for x in cons if x['t']==t and x['kind']=='u'),', '.join(x['parent'] for x in cons if x['t']==t and x['kind']=='f'),', '.join(x['k'] for x in cols if x['t']==t and x['k'] not in primary[t])) for t in names])
    render('00','跨域证据路径','molecule_model fingerprint_dictionary molecule_fingerprint molecule_embedding compound mechanism target assay activity document target_component component protein annotation go_term isoform protein_transcript_map transcript gene tss_peak candidate_member candidate_set candidate_member_evidence'.split(),cols,cons)
    for n,title,tables,_ in groups:render(n,title,tables.split()+(['component','source_file'] if n=='07' else ['compound'] if n=='08' else []),cols,cons)
    render('06','完整物理外键图',list(names),cols,cons)
    for name in build_db.SCRIPTS:
        (OUT/'ddl').mkdir(exist_ok=True)
        shutil.copy(ROOT/'db'/(name+'.sql'),OUT/'ddl')
    (OUT/'ddl'/'apply.sql').write_text('\\set ON_ERROR_STOP on\nBEGIN;\nSET LOCAL search_path TO drugtarget, public;\n'+''.join('\\ir '+x+'.sql\n' for x in build_db.SCRIPTS)+'COMMIT;\n')
    import playwright
    node=Path(playwright.__file__).parent/'driver/node'
    subprocess.run([node,ROOT/'docs/diagram/render.cjs'],check=True)
    summary=dict(tables=len(names),columns=len(cols),constraints=len(cons),foreign_keys=sum(x['kind']=='f' for x in cons),indexes=len(idx),views=len(views),triggers=len(trig))
    print(summary)
    (OUT/'inventory.json').write_text(json.dumps(summary,indent=2))
if __name__=='__main__':main()
