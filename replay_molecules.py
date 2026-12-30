"""Compare a stable cross-section of catalog features with a fresh RDKit calculation."""
from bulk_common import db
from encode_molecules import encode, META
def main():
    with db() as c:
        c.execute("SET LOCAL statement_timeout='120s'")
        for sid in [1,10]:
            sample=c.execute("""WITH sample AS MATERIALIZED (
              SELECT compound_id,canonical_smiles FROM compound WHERE snapshot_id=%s
              AND canonical_smiles IS NOT NULL AND (%s=1 OR hashtextextended(compound_id,3514) %% 2048=0)
              ORDER BY compound_id LIMIT 1024)
              SELECT a.compound_id,a.canonical_smiles,f.fingerprint,f.embedding FROM sample a
                LEFT JOIN v_molecule_feature f ON f.snapshot_id=%s AND f.compound_id=a.compound_id
                  AND f.model_key=%s""",(sid,sid,sid,META['weights_sha256'])).fetchall()
            assert len(sample)==(25 if sid==1 else 1024)
            for cid,smiles,fp,emb in sample:
                raw=encode(smiles)
                assert raw and raw[32:288]==fp and raw[288:]==emb,cid
            print('Recomputed, byte-identical',sid,len(sample),flush=True)
if __name__=='__main__':main()
