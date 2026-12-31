"""Read-only evidence checks for the pinned QuickGO/Ensembl snapshot."""
import csv
import io
import unittest
import zipfile
from psycopg import connect
from server import app, options


class AnnotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()
        cls.db = connect(**options())
        cls.addClassCleanup(cls.db.close)
        cls.db.execute("SET TRANSACTION READ ONLY")
        cls.db.execute("SET search_path=drugtarget,pg_catalog")

    def fetch(self, path, status=200):
        reply = self.client.get('/api/v1/10/' + path)
        self.assertEqual(reply.status_code, status, path)
        return reply.json if reply.is_json else reply.data

    def test_coverage_and_provenance(self):
        row = self.db.execute("""SELECT count(*),count(DISTINCT accession),count(DISTINCT go_id),
            count(qualifier),count(eco),count(annotated_on),count(assigned_by),count(evidence),
            count(form_suffix),count(*) FILTER(WHERE qualifier LIKE '%NOT%'),count(DISTINCT file_label)
            FROM annotation WHERE snapshot_id=10 AND annotation_id LIKE 'QG:%'""").fetchone()
        self.assertEqual(row, (649278,12106,16968,649278,649278,649278,649278,649273,1032,893,117))
        self.assertFalse(self.db.execute("""SELECT 1 FROM annotation a WHERE snapshot_id=10
            AND annotation_id LIKE 'QG:%' AND NOT EXISTS (SELECT FROM annotation_reference r
              WHERE (r.snapshot_id,r.annotation_id)=(a.snapshot_id,a.annotation_id)) LIMIT 1""").fetchone())

    def test_dr_fallback_and_distinct_assertions(self):
        self.assertEqual(self.db.execute("""SELECT count(*),count(distinct (accession,go_id)),
           count(*) filter(where evidence_source='UniProt DR') FROM v_annotation
           WHERE snapshot_id=10""").fetchone(), (650912,273292,1634))
        self.assertFalse(self.db.execute("""SELECT 1 FROM v_annotation a JOIN annotation b
            USING(snapshot_id,accession,go_id) WHERE a.snapshot_id=10 AND a.evidence_source='UniProt DR'
            AND b.annotation_id LIKE 'QG:%' LIMIT 1""").fetchone())
        fallback = self.db.execute("""SELECT accession FROM v_annotation WHERE snapshot_id=10
            AND evidence_source='UniProt DR' LIMIT 1""").fetchone()[0]
        data = self.fetch(f'exports/protein/{fallback}/go?format=csv')
        summaries = [r for r in csv.DictReader(io.StringIO(data.decode('utf-8-sig')))
                     if r['evidence_source']=='UniProt DR']
        self.assertTrue(summaries)
        self.assertTrue(all(not r['eco'] and not r['qualifier'] and not r['annotated_on'] for r in summaries))

    def test_negation_and_isoform(self):
        # This pair has only a negated assertion. Retain it in the evidence file.
        self.fetch('go-context?go=GO:0006511&protein=A4D1P6',404)
        records = self.fetch('exports/protein/A4D1P6/go?format=csv')
        neg = [r for r in csv.DictReader(io.StringIO(records.decode('utf-8-sig'))) if r['go_id']=='GO:0006511']
        self.assertTrue(neg and all('NOT' in r['qualifier'] for r in neg))
        found = self.fetch('find/go?q=A2AJ88-1')['items']
        self.assertTrue(found and all(r['gene_product_id']=='A2AJ88-1' for r in found))

    def test_component_with_new_evidence(self):
        protein = self.fetch('protein/F8W4B7')
        self.assertTrue(protein['name'])
        self.assertEqual(self.fetch('find/proteins?q=F8W4B7')['items'][0]['name'],protein['name'])
        obj = self.fetch('exports/protein/F8W4B7/go')
        self.assertEqual(obj['total'],36)
        self.assertTrue(all(r['evidence_source']=='QuickGO' and r['refs'] for r in obj['items']))

    def test_all_discordant_transcripts(self):
        actual = self.db.execute("""SELECT g.species,count(*),count(distinct m.transcript_id)
            FROM v_checked_mapping m JOIN gene g USING(snapshot_id,gene_id)
            WHERE m.snapshot_id=10 AND m.mapping_status='version_mismatch'
            AND m.sequence_check='rna_changed_same_protein'
            AND m.old_cdna_sha256<>m.new_cdna_sha256 AND m.old_peptide_sha256=m.new_peptide_sha256
            AND m.ref_transcript_version<>m.transcript_version GROUP BY 1 ORDER BY 1""").fetchall()
        self.assertEqual(actual,[('homo_sapiens',22872,22872),('mus_musculus',1595,1595)])
        self.assertEqual(self.db.execute("""SELECT count(*) FROM v_checked_mapping
            WHERE snapshot_id=10 AND mapping_status='verified' AND sequence_check IS NULL""").fetchone(),(13645,))

    def test_versions_and_batch(self):
        self.assertFalse(self.fetch('find/rna?q=ENST00000420316.6')['items'])
        self.assertEqual(self.fetch('find/rna?q=ENST00000420316.7')['items'][0]['version'],7)
        mapping = self.fetch('related/rna/ENST00000420316.7?group=mappings')['groups']['mappings']['items'][0]
        self.assertEqual((mapping['ref_transcript_version'],mapping['transcript_version']),(6,7))
        reply = self.client.post('/api/v1/10/batch',json=dict(kind='rna',ids=['ENST00000420316.7'],
                                  groups=['mappings']),headers={'X-DTR':'1'})
        self.assertEqual(reply.status_code,200)
        with zipfile.ZipFile(io.BytesIO(reply.data)) as z:
            exported = list(csv.DictReader(io.StringIO(z.read('mappings.csv').decode('utf-8-sig'))))
        self.assertEqual(len(exported),1)
        for col in ['sequence_check','transcript_id','old_cdna_sha256','new_cdna_sha256',
                    'old_peptide_sha256','new_peptide_sha256','mapping_status']:
            self.assertEqual(mapping[col],exported[0][col])

    def test_large_compound_relation(self):
        data = self.fetch('related/compound/CHEMBL939?group=core')
        self.assertTrue(data['groups']['mappings']['more'])
        self.assertEqual(len(data['groups']['mappings']['items']),10)
