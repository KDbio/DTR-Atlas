"""Shared request rules for the catalog, preview, and file endpoints."""
import re
from flask import abort,request

PARAMS={
    "find":"q type page match",
    "detail":"offset only measure exact units cid max_nm",
    "export_objects":"q",
    "export_data":"format page aspect hits",
    "sequences":"q page mode match",
    "sequence":"format",
    "compare":"a b measure max_nm group page size",
    "distribution":"assay measure cid units min_nm max_nm page size",
    "sets":"q target measure cid format page size",
    "audit":"actor action page size",
    "go_context":"go protein branch page",
    "related":"group page",
}
def check_args():
    args=request.args
    allowed=PARAMS.get(request.endpoint,'').split()
    if any(k not in allowed or len(args.getlist(k))!=1 or len(args[k])>100
           or '\x00' in args[k] for k in args):
        abort(400)
    if any(isinstance(x,str) and ('\x00' in x or len(x)>100) for x in request.view_args.values()):
        abort(400)
    for key in ('max_nm','min_nm'):
        bound=args.get(key,'').strip()
        if bound and not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,4})?',bound):
            abort(400)
    if args.get('match','auto') not in ('auto','text'):abort(400)

def integer(key,default,maximum,minimum=1):
    raw=request.args.get(key,str(default))
    if not re.fullmatch(r'0|[1-9][0-9]{0,9}',raw) or not minimum<=int(raw)<=maximum:
        abort(400)
    return int(raw)

def measurement(s):
    # Common concentration endpoint labels, never fold the unit or the p-prefix.
    # KD is also a literal label in ChEMBL 37. Preserve that distinct spelling.
    if s=='KD':return s
    return {'ic50':'IC50','ec50':'EC50','ki':'Ki','kd':'Kd'}.get(s.lower(),s)

def parse_ensembl(raw):
    """Do not strip arbitrary suffixes. Dotted gene symbols are valid."""
    m=re.fullmatch(r'(ENS[A-Z]*([GTP])[0-9]+)(?:\.([0-9]+))?',raw)
    return m.groups() if m else (raw,None,None)

def stable_id(sid,kind,raw,single):
    """Canonicalize only after validating the requested version in this snapshot."""
    raw=raw.upper()
    ident,entity,version=parse_ensembl(raw)
    if version is None or (kind,entity) not in {('gene','G'),('rna','T'),('translation','P')}:
        return raw
    table,col={'gene':('gene','gene_id'),'rna':('transcript','transcript_id'),
               'translation':('translation','translation_id')}[kind]
    found=single(f'SELECT 1 FROM {table} WHERE snapshot_id=%s AND {col}=%s AND version::text=%s',
                 (sid,ident,version))
    return ident if found else None

def protein_ids(sid,raw,rows):
    """An exact accession wins. Symbols can come from UniProt or a mapped gene."""
    if not raw or request.args.get('match')=='text':return None
    p={'s':sid,'q':raw}
    if rows("""SELECT 1 FROM component WHERE snapshot_id=%(s)s AND accession=%(q)s AND component_type='PROTEIN'
               UNION ALL SELECT 1 FROM protein WHERE snapshot_id=%(s)s AND accession=%(q)s LIMIT 1""",p):
        return [raw]
    ids=rows("""SELECT accession FROM protein_symbol WHERE snapshot_id=%(s)s AND upper(symbol)=%(q)s
        UNION SELECT i.accession FROM gene g JOIN transcript t USING(snapshot_id,gene_id)
        JOIN protein_transcript_map m USING(snapshot_id,transcript_id)
        JOIN isoform i USING(snapshot_id,isoform_id)
        WHERE g.snapshot_id=%(s)s AND m.ref_gene_id=g.gene_id AND upper(g.symbol)=%(q)s""",p)
    return [v['accession'] for v in ids] or None
