import importlib.util
import json
from pathlib import Path
import unittest

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location('analysis',HERE/'analyze.py')
a=importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

class AnalysisChecks(unittest.TestCase):
    def test_adjacent_quarter_across_years(self):
        self.assertEqual(a.prior_quarter('2026-03-31'),'2025-12-31')
        self.assertEqual(a.prior_quarter('2026-09-30'),'2026-06-30')
    def test_overlapping_page_lines_and_incomplete_capture(self):
        self.assertEqual(a.page_lines('Total lines: 2\nL0: A\nL1: B\nL1: B'),{0:'A',1:'B'})
        with self.assertRaises(ValueError):a.page_lines('Total lines: 2\nL0: A')
    def test_security_exclusions_do_not_exclude_netflix(self):
        row=dict(issuer='NETFLIX INC',securityClass='COM',putCall='',unit='SH')
        self.assertEqual(a.category(row),'Stock')
        self.assertEqual(a.category({**row,'putCall':'Call'}),'Option')
        self.assertEqual(a.category({**row,'issuer':'ISHARES TRUST'}),'ETF / fund')
        self.assertEqual(a.category({**row,'securityClass':'DEP SHS RP CL A'}),'Other security')
    def test_amendment_replaces_base_then_adds(self):
        base=dict(manager='x',cik=1,period='2026-06-30')
        filings=[dict(base,filed='2026-08-01',accession='1'),dict(base,filed='2026-08-02',accession='2',amendment='restatement'),dict(base,filed='2026-08-03',accession='3',amendment='addition')]
        self.assertEqual([f['accession'] for f in a.operative_filings(filings)],['2','3'])
    def test_missing_prior_is_not_a_new_purchase(self):
        self.assertEqual(a.change({'shares':10},None,False),'No prior quarter')
        self.assertEqual(a.change({'shares':10},{'shares':10}),'Unchanged')
    def test_actual_snapshot_reconciliation_weights_and_adjustments(self):
        d=json.loads((a.ROOT/'src/data.json').read_text(encoding='utf-8'))['queries']
        self.assertEqual(len(d['filings']['rows']),31)
        self.assertEqual(sum(f['parsedRows'] for f in d['filings']['rows']),2136)
        for f in d['filings']['rows']:
            self.assertEqual(f['entryTotal'],f['parsedRows'])
            self.assertLessEqual(abs(f['valueDifference']),f['entryTotal']/2)
        for m in d['coverage']['rows']:
            self.assertEqual(m['priorPeriod'],a.prior_quarter(m['latestPeriod']))
            self.assertAlmostEqual(sum(r['currentWeight'] for r in d['changes']['rows'] if r['managerId']==m['id']),1)
        self.assertTrue(any(r['included'] and 'NETFLIX' in r['issuer'] for r in d['holdings']['rows']))
        for r in d['changes']['rows']:
            if r['cusip']=='146869102' and r['priorShares']:
                self.assertEqual(r['adjustedPriorShares'],r['priorShares']*5)
                self.assertTrue(r['rankEligible'])
            if r['managerId'] in ('baupost','duquesne') and r['currentShares']:
                self.assertIsNone(r['currentValueUSD'])
            if r['warning']:
                self.assertFalse(r['rankEligible'])
        hhh=[r for r in d['changes']['rows'] if r['managerId']=='pershing' and 'HOWARD' in r['issuer']]
        self.assertTrue(hhh)
        self.assertEqual(hhh[0]['shareChangePct'],0)

if __name__=='__main__':unittest.main()
