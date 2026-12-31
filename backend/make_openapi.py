"""Regenerate the OpenAPI 3.1 contract and verified examples against the pinned course snapshots."""
import sys,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from server import app
from openapi_spec_validator import validate
from jsonschema import Draft202012Validator
from urllib.parse import urlencode
OUT=ROOT/'docs'
S={}
paths={}
spec={'openapi':'3.1.0','info':{'title':'DTR Atlas · 药物、靶点与 RNA','version':'1.2.0',
 'description':'WSL 本机演示。v1 是接口版本，sid 是独立数据快照号。使用 /snapshots 发现快照。JSON 中 PostgreSQL numeric 按字符串传输，时间来自 Flask HTTP 日期。缺失值为 null。未知或重复参数返回 400，快照不存在返回 404。基因、转录本和翻译产物带版本号时须与快照一致。所有写请求使用 JSON 对象和 X-DTR 头，浏览器需同源。普通浏览无需登录。'},
 'servers':[{'url':'/api/v1'}],'paths':paths,'components':{'schemas':S,'securitySchemes':{'localSession':{'type':'apiKey','in':'cookie','name':'dtr_local','description':'登录成功后由浏览器保管，HttpOnly、SameSite Strict，会话最长 4 小时。'}}}}
def typ(t='string',**kw):return dict(type=t,**kw)
def arr(item,**kw):return dict(type='array',items=item,**kw)
def obj(**fields):return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)
def enum(*values):return typ(enum=list(values))
def ref(name):return {'$ref':'#/components/schemas/'+name}
def anyof(*types):return dict(anyOf=list(types))
I=typ('integer')
B=typ('boolean')
T=typ()
nT=typ(['string','null'])
def fields(names):
    d={}
    for token in names.split():
        k,_,v=token.partition(':')
        t={'i':'integer','b':'boolean','n':'number','':'string'}[v.rstrip('?')]
        d[k]=typ([t,'null'] if v.endswith('?') else t)
    return d
def define(name,params,**kw):
    S[name]=obj(**fields(params),**kw)
    return ref(name)
def page(*shapes):return obj(items=arr(anyof(*shapes),maxItems=20),more=B)
err=define('Error','error')
ok=define('Ok','ok:b')
user=define('Session','username:?',role_name=enum('curator','reader'))
snap=define('Snapshot','snapshot_id:i source_release enriched:b',scope=enum('catalog','pilot'))
typecount=define('TargetType','target_type n:i')
jobs=define('Checkpoint','job n:i complete:b updated_at')
stats=define('Stats','activity:i assays:i documents:i drugs:i genes:i go:i mechanism:i protein:i protein_catalog:i rejected:i rna:i targets:i terms:i xref:i rna_checked:i rna_same_protein:i goa:i',
 mapping=typ('object',additionalProperties=I,description='异构体与转录本配对数。按版本核对状态分组。'))
resources=define('Resources','',stats=stats,jobs=arr(jobs),types=arr(typecount))
target=define('TargetRow','snapshot_id:i chembl_id name:? target_type organism:? taxon_id:i? file_label symbol:? accessions:? mechanisms:i')
pilot=define('PilotOverview','',stats=obj(**fields('targets:i compounds:i activities:i transcripts:i')),types=arr(typecount),
 targets=arr(obj(**fields('chembl_id name:? organism:? target_type taxon_id:i? n:i verified:i mismatches:i status accessions symbol:?'))),
 distribution=arr(obj(**fields('standard_type bin:i n:i'))))
drug=define('DrugRow','compound_id name:? max_phase:? mechanisms:i')
rna_base='transcript_id version:i? biotype gene_id translation_id:? is_canonical:b'
rna=define('TranscriptRow',rna_base+' symbol:? species:? start_pos:i? end_pos:i? region:? assembly:? accessions:?')
go=define('GoRow','accession symbol:? go_id name:? aspect:? evidence:? assigned_by:? qualifier:? annotation_id gene_product_id evidence_source eco:? annotated_on:? refs:?')
activity='activity_id:i compound_id assay_id target_id standard_type:? standard_relation:? standard_units:? standard_value:? document_id:?'
measure=define('Measurement',activity)
ev=define('Evidence',activity+' name:? confidence_score:i? data_validity_comment:? description:? doi:? journal:? potential_duplicate:b? pub_year:i? published_relation:? published_type:? published_units:? published_value:? pubmed_id:? relationship_type:? title:? value_nm:? variant_description:?')
S['Evidence']['properties']['value_nm']['description']='通过精确值规则后换算的 nM 浓度。界限值和质量不合格记录为空。'
S['DetailEvidence']={**S['Evidence'],'properties':{**S['Evidence']['properties'],'distribution':obj(total=I,included=I,bins=arr(I,minItems=6,maxItems=6,description='同实验同类型合格值分布，分界点为 1、10、100、1000、10000 nM，区间左闭右开。'))}}
mapping=define('Mapping','snapshot_id:i transcript_id isoform_id ref_transcript_version:i? ref_gene_id:? ref_gene_version:i? ref_translation_id:? ref_translation_version:i? file_label accession transcript_version:i? translation_id:? translation_version:i? gene_id gene_version:i? mapping_status gene_version_differs:b? bases:i? sequence_check:? old_cdna_sha256:? new_cdna_sha256:? old_peptide_sha256:? new_peptide_sha256:?')
xref=define('CrossReference','snapshot_id:i accession transcript_id isoform_label ref_version:i? ref_gene:? ref_translation:? file_label')
actpage=define('ActivityPage','more:b',activities=arr(ev,maxItems=100))
targetdetail=define('TargetDetail','more:b',activities=arr(ev,maxItems=100),components=arr(obj(**fields('accession:? description:? component_type:? function_text:?'))),
 maps=arr(mapping),go=arr(obj(**fields('accession go_id name:? qualifier:? evidence:? assigned_by:? reference_id:? gene_product_id evidence_source eco:? annotated_on:?'))),
 related=arr(obj(**fields(rna_base))),mechanisms=arr(obj(**fields('compound_id name:? action_type:? description:?'),source_ids=arr(I))),eligible=arr(T),xrefs=arr(xref))
compound=define('Compound','snapshot_id:i compound_id name:? canonical_smiles:? max_phase:? file_label',
 links=arr(obj(**fields('description:? action_type:? target_id:? name:?'),source_ids=arr(I))))
protein=define('Protein','snapshot_id:i accession name:? taxon_id:i? function_text:? file_label:?',links=arr(obj(**fields('target_id name:?'))))
candidate=define('Member','snapshot_id:i owner_name request_key name version:i target_id standard_type max_nm compound_id reason',evidence=arr(I))
audit=define('Audit','actor action old_value:? new_value:? logged_at')
xid='id name:? context:?'
exportObj=define('ExportObject',xid,kind=enum('gene','target','protein'))
base='snapshot_id:i scope scope_id'
goExport=define('GoExport',base+' accession protein_symbol:? taxon_id:i annotation_id go_id term:? aspect:? qualifier:? evidence:? eco:? assigned_by:? annotated_on:? refs:? gene_product_id evidence_source source_line:i? with_from:? extension:? source_file source_url source_sha256')
tssExport=define('TssExport',base+' gene_id symbol:? species:? assembly:? region:? strand:i? transcript_id version:i? is_canonical:b biotype annotated_tss_1based:i? transcript_source encode_file:? bed_line:i? chrom:? bed_start0:i? bed_end0:i? bed_score:i? experiment:? term_id:? biosample:? genome_annotation:? assay:? source_url:? source_sha256:?')
preview=define('ExportPreview','total:i limit:i overflow:b',object=obj(**fields(xid)),items=arr(anyof(goExport,tssExport),maxItems=20))
def bounded(n=200):return typ(minLength=1,maxLength=n)
S['Login']=obj(username=T,password=typ(format='password',maxLength=256))
S['NewSet']=obj(key=typ(pattern='^[a-zA-Z0-9-]{8,64}$'),name=bounded(),target=bounded(),kind=bounded(),reason=bounded(),
 cap=anyof(typ('number',minimum=1e-12,maximum=1e15),typ(description='可解析的十进制字符串，范围同数值型。')))
S['Revision']=obj(version=I,compound=bounded(),reason=bounded())
codes={400:'参数错误',401:'凭证错误',403:'权限或来源校验失败',404:'对象或路由不存在',405:'方法不匹配',409:'版本冲突或幂等键已用于其他载荷',413:'请求或导出过大',429:'登录尝试过于频繁',500:'服务内部错误',503:'数据库不可用或查询已取消'}
examples={}
def check(schema,data):
    Draft202012Validator({**schema,'components':spec['components']}).validate(data)
def q(name,description,schema=T,example=None,required=False):
    r={'name':name,'in':'query','description':description,'required':required,'schema':schema}
    if example is not None:r['example']=example
    return r
def op(path,title,schema,sample=None,*,method='get',body=None,admin=False,params=(),errors=(),example=None,desc='',csv=False):
    values=dict(sid=10,kind='targets',tid='CHEMBL203',aid=32260,cid='CHEMBL939',accession='P00533',key='study-2026',oid='ENSG00000146648',mode='go')
    export=path.startswith('/{sid}/exports/')
    if export or '/related/' in path:values['kind']='gene'
    labels=dict(sid='数据快照编号',kind='资源类型',tid='ChEMBL 靶点编号',aid='ChEMBL 测定数字编号',cid='ChEMBL 分子编号',accession='UniProt 主登录号',key='候选集请求键',oid='稳定编号',mode='导出内容')
    pathparams=[]
    for name in re.findall(r'{(\w+)}',path):
        t=I if name in ('aid','sid') else T
        if name=='kind':t=enum('gene','target','protein') if export else enum('drugs','targets','go','rna','activity','genes','proteins')
        if name=='kind' and '/related/' in path:t=enum('gene','rna','compound','protein','target')
        if name=='mode':t=enum('go','tss')
        pathparams.append({'name':name,'in':'path','description':labels[name],'required':True,'schema':t,'example':values[name]})
    url=sample or path.format(**values)
    if example is None:
        response=app.test_client().get('/api/v1'+url)
        assert response.status_code==200,(url,response.status_code)
        example=response.json
    check(schema,example)
    content={'application/json':{'schema':schema,'example':example}}
    if csv:content['text/csv']={'schema':typ(),'example':'snapshot_id,scope,scope_id,accession,...\r\n10,gene,ENSG00000146648,P00533,...'}
    if path=='/{sid}/sets':content['text/csv']['example']='snapshot_id,owner_name,request_key,name,version,target_id,standard_type,max_nm,compound_id,reason,activity_id,...\r\n1,alice,study-2026,课堂核对,1,CHEMBL203,IC50,100,CHEMBL68920,查看文献,32260,...'
    responses={'200':{'description':'成功','content':content}}
    if csv:responses['200']['headers']={'X-Row-Count':{'schema':I,'description':'CSV 数据行数，不含表头'},'Content-Disposition':{'schema':T,'description':'CSV 附件名'}}
    if path in ('/login','/logout'):responses['200']['headers']={'Set-Cookie':{'schema':T,'description':'设置或清除本机 HttpOnly 会话'}}
    for code in sorted(set(errors)|{400,404,405,500,503}|({400,403,413} if body else set())|({403} if admin else set())):
        responses[str(code)]={'description':codes[code],'content':{'application/json':{'schema':err,'example':{'error':codes[code]}}}}
    data={'summary':title,'description':('仅管理员。' if admin else '无需管理员权限。')+desc,'operationId':method+'_'+'_'.join(re.findall(r'\w+',path)),'parameters':pathparams+list(params),'responses':responses,'security':[{'localSession':[]}] if admin else []}
    examples[method.upper()+' /api/v1'+url]={'response':example}
    if body:
        name,payload=body
        check(ref(name),payload)
        examples[method.upper()+' /api/v1'+url]['request']=payload
        data['parameters'].append({'name':'X-DTR','in':'header','required':True,'schema':enum('1'),'example':'1'})
        data['requestBody']={'required':True,'content':{'application/json':{'schema':ref(name),'example':payload}}}
    paths.setdefault(path,{})[method]=data
S['Logout']=typ('object')
op('/health','数据库就绪检查',obj(status=T,database=T))
op('/session','当前用户与角色',user,desc='未登录返回 reader 和空用户名。')
op('/login','建立会话',ok,method='post',body=('Login',dict(username='reader',password='仅示意，替换为本地凭证')),errors=(401,429),example={'ok':True})
op('/logout','结束当前会话',ok,method='post',body=('Logout',{}),example={'ok':True})
op('/snapshots','列出可选择快照',arr(snap))
op('/{sid}/resources','资源与导入状态',resources,desc='导入计数加拒绝统计。映射状态来自物化汇总。')
op('/{sid}/overview','兼容旧版的概览',anyof(resources,pilot),sample='/1/overview',desc='教学快照返回 PilotOverview，目录快照返回 Resources。')
gene_row=define('GeneSearch','gene_id symbol:? species:? version:i? assembly:? region:? transcripts:i')
protein_row=define('ProteinSearch','accession symbol:? name:? taxon_id:i? annotated:b has_sequence:b')
match_param=q('match','靶点、蛋白、GO、序列默认优先精确匹配登录号或基因符号。text 也按名称查找。',enum('auto','text'),'auto')
op('/{sid}/find/{kind}','按资源检索并分页',page(target,drug,rna,go,measure,gene_row,protein_row),sample='/10/find/targets?q=CHEMBL203',
 params=[match_param,q('q','名称、基因符号或资源编号，活性搜索使用完整编号。',typ(maxLength=100),'CHEMBL203'),q('type','靶点类型，药物用 phase，RNA 用 linked。',T,''),q('page','从 1 开始，每页 20 行。',typ('integer',minimum=1,maximum=5000000),1)],errors=(400,),desc='用 more 判断是否还有下一页。')
op('/{sid}/targets/{tid}','靶点及证据详情',anyof(targetdetail,actpage),sample='/10/targets/CHEMBL203?measure=IC50&cid=CHEMBL68920&max_nm=41',
 params=[q('offset','测定行偏移，每页 100 行。',typ('integer',minimum=0,maximum=100000000),0),q('only','仅刷新测定列表时传 activities。',enum('activities')),q('measure','标准测定类型',typ(maxLength=100),'IC50'),
 q('exact','仅合格精确值',enum('0','1'),'1'),q('units','标准单位，区分大小写',typ(maxLength=50),'nM'),q('cid','分子编号',typ(maxLength=50),'CHEMBL68920'),
 q('max_nm','换算后的 nM 上限，须同时传 measure，自动开启精确值筛选。',typ('number',minimum=1e-12,maximum=1e15),41)],errors=(400,))
op('/{sid}/activities/{aid}','查看单条测定和同实验分布',ref('DetailEvidence'),desc='无标准类型时略去 distribution。')
op('/{sid}/compound/{cid}','化合物和作用机制',compound)
op('/{sid}/protein/{accession}','蛋白功能和关联靶点',protein)
pagination=[q('page','页码',typ('integer',minimum=1,maximum=1000000),1),q('size','每页条数',typ('integer',minimum=1,maximum=100),20)]
def paged(row,**extra):return obj(total=I,page=I,size=I,more=B,items=arr(row),**extra)
threshold=typ('number',minimum=1e-12,maximum=1e15)
measure=q('measure','单一标准测定类型',T,'IC50',True)
cap_param=q('max_nm','含边界的浓度上限',threshold,100)
cid_param=q('cid','化合物 ID')
op('/{sid}/sets','按快照筛选成员或下载全部匹配证据',paged(candidate),sample='/1/sets',csv=True,errors=(400,413),params=pagination+[q('target','靶点 ID'),cid_param,q('measure','标准类型'),q('q','集合名称片段或完整键'),q('format','CSV 忽略分页',enum('json','csv'))],desc='仅未归档成员，每个成员保留全部证据。CSV 最多 20000 条证据，空结果返回 404。')
op('/{sid}/compare','双靶点化合物覆盖',paged(obj(**fields('compound_id a_n:i b_n:i a_id:i? b_id:i? cohort')),**fields('shared:i only_a:i only_b:i rows_a:i rows_b:i')),sample='/10/compare?a=CHEMBL203&b=CHEMBL1824&measure=IC50&max_nm=100&size=2',params=pagination+[measure,cap_param,q('a','靶点 A',T,'CHEMBL203',True),q('b','靶点 B',T,'CHEMBL1824',True),q('group','明细分组，默认 all',enum('all','a','b','both'))],errors=(400,),desc='跨实验仅按分子统计覆盖，示例是最小合格测定 ID。')
op('/{sid}/distribution','同一实验同类型浓度分布',paged(obj(**fields('compound_id activity_id:i target_id standard_value standard_units value_nm')),bins=arr(I),**fields('compounds:i low:? high:? median:?')),sample='/10/distribution?assay=CHEMBL674637&measure=IC50&size=2',params=pagination+[measure,cap_param,cid_param,q('assay','实验 ID',T,'CHEMBL674637',True),q('min_nm','含边界的浓度下限',threshold),q('units','标准单位')],errors=(400,),desc='只统计合格精确值。六档以 1、10、100、1000、10000 nM 分界，左闭右开，中位数取离散分位。')
op('/admin/{sid}/sets','按规则保存候选集合',obj(count=I,version=I),method='post',admin=True,body=('NewSet',dict(key='study-2026',name='课堂核对',target='CHEMBL203',kind='IC50',cap=100,reason='查看文献')),example=dict(count=4,version=1),sample='/admin/1/sets',errors=(409,),desc='cap 单位 nM。按本人、键幂等，重复内容不新增记录。统计采用教学样例。')
op('/admin/sets/{key}','按版本修改本人集合的某个入选理由',obj(version=I),method='patch',admin=True,body=('Revision',dict(version=1,compound='CHEMBL68920',reason='核对来源')),example=dict(version=2),errors=(409,),desc='冲突后重读集合的 version，核对内容后再提交。')
op('/admin/log','分页查看维护操作',arr(audit,maxItems=100),admin=True,params=pagination+[q('actor','管理员用户名'),q('action','操作类别',enum('create','revise'))],errors=(400,),example=[dict(actor='alice',action='revise',old_value='查看文献',new_value='核对来源',logged_at='Wed, 23 Dec 2026 12:00:00 GMT')],desc='按事件编号倒序，示例为合成记录。')
op('/{sid}/export-objects','查找可下载的基因、蛋白和靶点',obj(items=arr(exportObj,maxItems=50),more=B),sample='/10/export-objects?q=EGFR',params=[q('q','精确符号或对象编号',typ(minLength=1,maxLength=90),'EGFR',True)],errors=(400,))
op('/{sid}/exports/{kind}/{oid}/{mode}','预览或下载 GO 注释与转录起点',preview,csv=True,params=[
 q('format','默认 JSON 预览，CSV 下载全部匹配行。',enum('json','csv'),'json'),q('page','预览页码，每页 20 行。',typ('integer',minimum=1,maximum=1000),1),
 q('aspect','仅限 GO，省略时不限分类。',enum('biological_process','molecular_function','cellular_component')),
 q('hits','TSS 仅保留同链峰重叠记录。',enum('0','1'))],errors=(400,413),desc='单次上限 20,000 行。CSV 带 UTF-8 BOM，空结果 CSV 为 404。TSS 注释点 1 起算，BED 左闭右开 0 起算。')
seqrow=define('SequenceRow','accession description:? chembl_component_id:i symbol:? length:i shared:i')
op('/{sid}/sequences','蛋白序列目录',page(seqrow),params=[match_param,q('q','登录号、基因符号或描述',typ(maxLength=100),'EGFR'),q('mode','长序列或同序列多组件',enum('all','long','shared'),'all'),q('page','每页20条',typ('integer',minimum=1,maximum=99999),1)],sample='/10/sequences?q=EGFR',errors=(400,))
seq=define('Sequence','snapshot_id:i accession chembl_component_id:i description:? source_release file_label aa_sha256 residues length:i model_key:? model_layer:i? embedding_dim:i? window_aa:i? weights_sha256:? encoding_method:?',token_ids=anyof(arr(I),typ('null')),protein_embedding=anyof(arr(typ('number')),typ('null')))
seqpath='/{sid}/sequences/{accession}'
op(seqpath,'蛋白质序列与 ESM-2',seq,params=[q('format','JSON、原始 FASTA 或含残基及蛋白向量的 NPZ',enum('json','fasta','npz'),'json')],errors=(400,409),desc='ChEMBL 组件序列。长序列分段计算，token 不含特殊符号。')
paths[seqpath]['get']['responses']['200']['content'].update({'text/x-fasta':{'schema':T},'application/octet-stream':{'schema':typ(format='binary')}})
context_rna=define('ContextRNA','gene_id transcript_id transcript_version:i? isoform_id translation_id:? mapping_status ref_transcript_version:i? sequence_check:?')
context_mol=define('ContextMolecule','compound_id target_id name:? n:i example_id:i encoded:b')
branch=enum('rna','compounds')
context=define('GoContext','protein:? more:b',term=obj(**fields('go_id name:? aspect:?')),branch=branch,
               proteins=arr(obj(**fields('accession symbol:?'))),items=arr(anyof(context_rna,context_mol),maxItems=20))
op('/{sid}/go-context','按 GO 注释浏览蛋白、转录本、化合物',context,
    sample='/1/go-context?go=GO:0007173&branch=rna',
    params=[q('go','精确 GO ID',typ(pattern='^GO:[0-9]{7}$'),'GO:0007173',True),q('protein','指定已关联蛋白，默认取首个',T,'P00533'),
            q('branch','默认 rna，compounds 表示有测定的分子',branch,'rna'),
            q('page','每页 20 条',typ('integer',minimum=1,maximum=99999),1)],errors=(400,),
    desc='忽略明确否定或已废弃的注释。每页 20 条。')
model_f=define('MoleculeEncoding','smiles_sha model_key rdkit_version algorithm corpus n_train:i explained_variance:n',
              on_bits=arr(typ('integer',minimum=0,maximum=2047),uniqueItems=True),
              embedding=arr(typ('number'),minItems=64,maxItems=64))
op('/{sid}/molecule-features/{cid}','结构指纹与 PCA 表征',
   obj(**fields('snapshot_id:i compound_id name:? canonical_smiles:?'),features=arr(model_f)),
   sample='/1/molecule-features/CHEMBL68920',errors=(400,),
   desc='按来源 SMILES 的摘要和模型版本取回。缺少结构或未编码时 features 为空。')


from related_api import GROUPS,FILES,KINDS
result_shapes={
  'genes':obj(**fields('gene_id symbol:? species:? version:i? assembly:? region:? file_label')),
  'rna':obj(**fields(rna_base+' symbol:? species:? start_pos:i? end_pos:i? strand:i? region:? assembly:? file_label')),
  'proteins':obj(**fields('accession symbol:? name:? taxon_id:i? annotated:b has_sequence:b function_text:?')),
  'targets':obj(**fields('target_id name:? target_type organism:? accessions:? mechanism_link:b')),
  'compounds':obj(**fields('compound_id name:? target_id:? measurements:i mechanisms:i max_phase:?')),
  'mappings':obj(**fields('accession isoform_id transcript_id transcript_version:i? ref_transcript_version:i? gene_id gene_version:i? ref_gene_version:i? translation_id:? translation_version:i? ref_translation_version:i? mapping_status sequence_check:? old_cdna_sha256:? new_cdna_sha256:? old_peptide_sha256:? new_peptide_sha256:? file_label')),
  'go':goExport,'tss':tssExport,
  'activity':obj(**fields(activity+' potential_duplicate:b? data_validity_comment:? file_label')),
  'mechanisms':obj(**fields('mechanism_id:i compound_id target_id:? action_type:? description:? file_label'))
}
result_groups=typ('object',minProperties=1,additionalProperties=False,properties={
     k:obj(items=arr(v,maxItems=10),more=B) for k,v in result_shapes.items()})
related=define('Related','snapshot_id:i page:i',kind=enum(*KINDS),object=obj(id=T,name=nT),groups=result_groups)
op('/{sid}/related/{kind}/{oid}','按稳定编号取关联数据',related,
   sample='/1/related/gene/ENSG00000146648?group=core',
   params=[q('group','省略返回全部组，core 为实体及映射，evidence 为 GO、TSS、机制。',enum(*GROUPS,'core','evidence')),
        q('page','每组每页 10 行',typ('integer',minimum=1,maximum=9999999),1)],errors=(400,),
   desc='每个分组独立判断 more，编号按快照解析。')
S['BatchRequest']=obj(kind=enum(*KINDS),ids=arr(typ(pattern='^[A-Za-z0-9_.-]{1,80}$'),minItems=1,maxItems=50),
     groups=arr(enum(*FILES),minItems=1,maxItems=len(FILES),uniqueItems=True))
batch_req=S['BatchRequest']
batch_req['properties']['part']=typ('integer',minimum=1,maximum=100000,description='单个编号、单个分组时可选。每份 1000 条，从 1 开始。')
batch_req['if']={'required':['part']}
batch_req['then']={'properties':{'ids':{'maxItems':1},'groups':{'maxItems':1}}}
op('/{sid}/batch','打包同类对象的多组数据',T,method='post',errors=(404,413),example='ZIP',
   body=('BatchRequest',dict(kind='compound',ids=['CHEMBL939','CHEMBL68920'],groups=['structures','targets'])),
   desc='ZIP 内含 manifest.json 及 CSV、FASTA 或 JSONL。50 个编号、50000 条数据、64 MiB，超限请分批。未匹配及版本不符见 missing，已匹配但无所选数据见 empty。按份下载查看 X-Has-More，1 表示还有数据。')
batch=paths['/{sid}/batch']['post']['responses']['200']
batch['content']={'application/zip':{'schema':{'type':'string','format':'binary'}}}
batch['headers']={k:{'schema':t} for k,t in [('Content-Disposition',T),('X-Row-Count',I),('X-Missing-Ids',T),('X-Empty-Ids',T),('X-Has-More',enum('0','1'))]}
examples['POST /api/v1/10/batch']['response']='ZIP binary (manifest.json and matching files)'

def verify():
    routes={(method.lower(),re.sub(r'<(?:int:)?(\w+)>',r'{\1}',r.rule[4:])) for r in app.url_map.iter_rules() if r.rule.startswith('/api/') for method in r.methods-{'OPTIONS','HEAD'}}
    documented={(method,path) for path,ops in paths.items() for method in ops}
    assert routes==documented,routes^documented
    validate(spec)
    for name,d in [('openapi.json',spec),('api-examples.json',examples)]:
        (OUT/name).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
    print('OpenAPI verified',len(routes),'operations',len(S),'schemas')
if __name__=='__main__':verify()
