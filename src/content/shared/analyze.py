"""Rebuild the reviewed snapshot from cached SEC pages, or collect live EDGAR XML.

Run: python src/content/shared/analyze.py [--fetch]
Live collection requires SEC_USER_AGENT set to a descriptive name and real contact.
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
import os

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / 'src/content/assets'
EVIDENCE = ASSETS / 'evidence'
NUMBER = re.compile(r'^\d[\d,]*(?:\.\d+)?$')
TICKER_PATH = ASSETS / 'tickers.json'
TICKER_MAP = json.loads(TICKER_PATH.read_text(encoding='utf-8')) if TICKER_PATH.exists() else {}


def number(value):
    if not NUMBER.fullmatch(value.strip()):
        raise ValueError(f'Invalid reported number: {value!r}')
    return float(value.replace(',', '')) if '.' in value else int(value.replace(',', ''))


def page_lines(text):
    """Web-tool pagination can overlap; line IDs deduplicate without losing rows."""
    lines = {}
    for n, value in re.findall(r'(?:^|\n)L(\d+): ([^\n]*)', text):
        key = int(n)
        if key in lines and lines[key] != value:
            raise ValueError(f'Conflicting evidence at page line {key}')
        lines[key] = value
    total = re.search(r'Total lines: (\d+)', text)
    if total and set(range(int(total[1]))) - set(lines):
        raise ValueError('Incomplete cached page; retrieve missing lines before analysis')
    return lines


def parse_table(text):
    result = []
    for line, content in sorted(page_lines(text).items()):
        cells = [s.strip() for s in content.split('|')]
        if len(cells) < 12 or not re.fullmatch(r'[A-Z0-9]{9}', cells[2], re.I):
            continue
        # X01 tables omit FIGI; X02 tables retain its often-empty column.
        shift = 1 if len(cells) >= 13 else 0
        result.append(dict(sourceLine=line, issuer=cells[0], securityClass=cells[1],
                           cusip=cells[2].upper(), reportedCusip=cells[2], reportedValue=number(cells[3 + shift]),
                           shares=number(cells[4 + shift]), unit=cells[5 + shift],
                           putCall=cells[6 + shift].title(), discretion=cells[7 + shift],
                           otherManager=cells[8 + shift], figi=cells[3] if shift else '',
                           votingSole=number(cells[9 + shift]), votingShared=number(cells[10 + shift]),
                           votingNone=number(cells[11 + shift])))
    return result


def xml_text(root, tag, default=''):
    node = next((e for e in root.iter() if e.tag.split('}')[-1] == tag), None)
    return node.text.strip() if node is not None and node.text else default


def parse_xml(text):
    root = ET.fromstring(text)
    rows = []
    for i, entry in enumerate(e for e in root.iter() if e.tag.split('}')[-1] == 'infoTable'):
        rows.append(dict(sourceLine=i + 1, issuer=xml_text(entry, 'nameOfIssuer'),
                         securityClass=xml_text(entry, 'titleOfClass'), cusip=xml_text(entry, 'cusip').upper(),
                         reportedValue=number(xml_text(entry, 'value')),
                         shares=number(xml_text(entry, 'sshPrnamt')), unit=xml_text(entry, 'sshPrnamtType'),
                         putCall=xml_text(entry, 'putCall').title(), discretion=xml_text(entry, 'investmentDiscretion'),
                         otherManager=xml_text(entry, 'otherManager'), figi=xml_text(entry, 'figi'),
                         votingSole=number(xml_text(entry, 'Sole', '0')),
                         votingShared=number(xml_text(entry, 'Shared', '0')),
                         votingNone=number(xml_text(entry, 'None', '0'))))
    return rows


def category(row):
    if row['putCall']:
        return 'Option'
    if row['unit'] != 'SH':
        return 'Bond / principal'
    name, cls = row['issuer'].upper(), row['securityClass'].upper()
    if re.search(r'\b(WT|WTS|WARRANTS?|RIGHTS?|NOTE|DEB|PFD|PREF|CONV|BOND)\b', cls) or 'DEP SHS RP' in cls or ('UNIT' in cls and 'COM' not in cls):
        return 'Other security'
    if re.search(r'ISHARES|SPDR|VANGUARD|PROSHARES|INVESCO|DIREXION|EXCHANGE TRADED|\bETF\b|BITCOIN|GOLD TRUST|PERSHING SQUARE USA', name + ' ' + cls):
        return 'ETF / fund'
    return 'Stock'


def prior_quarter(period):
    d = date.fromisoformat(period)
    return f'{d.year - 1}-12-31' if d.month == 3 else {6: f'{d.year}-03-31', 9: f'{d.year}-06-30', 12: f'{d.year}-09-30'}[d.month]


def operative_filings(filings):
    """Choose each CIK's restatement, then retain later additions only."""
    groups = defaultdict(list)
    for f in filings:
        groups[f['manager'], f['cik'], f['period']].append(f)
    selected = []
    for group in groups.values():
        current = []
        for f in sorted(group, key=lambda f: (f['filed'], f['accession'])):
            amendment = f.get('amendment', '')
            if amendment == 'addition':
                if not current:
                    raise ValueError('Addition amendment without its base report')
                current.append(f)
            elif amendment in ('', 'restatement'):
                current = [f]
            else:
                raise ValueError(f'Unknown amendment type for {f["accession"]}')
        selected.extend(current)
    return selected


def fetch_live(managers):
    """Read all current roots, choose latest adjacent quarters, and cache originals."""
    agent = os.environ.get('SEC_USER_AGENT', '')
    if '@' not in agent:
        raise ValueError('Set SEC_USER_AGENT to an application name and your real contact email before --fetch')
    def get(url):
        time.sleep(.15)
        req = urllib.request.Request(url, headers={'User-Agent': agent, 'Accept-Encoding': 'identity'})
        with urllib.request.urlopen(req, timeout=40) as response:
            return response.read().decode('utf-8-sig')
    filings = []
    for manager in managers:
        candidates = []
        for cik in manager['ciks']:
            url = f'https://data.sec.gov/submissions/CIK{cik:010}.json'
            raw = get(url)
            (EVIDENCE / f'CIK{cik:010}-submissions.json').write_text(raw, encoding='utf-8')
            recent = json.loads(raw)['filings']['recent']
            for i, form in enumerate(recent['form']):
                if form not in ('13F-HR', '13F-HR/A'):
                    continue
                candidates.append(dict(manager=manager['id'], name=manager['name'], cik=cik,
                                       accession=recent['accessionNumber'][i], period=recent['reportDate'][i],
                                       filed=recent['filingDate'][i], primaryDocument=recent['primaryDocument'][i]))
        if not candidates:
            raise ValueError(f'No holdings reports found for {manager["name"]}; inspect notice-only relationships')
        latest = max(f['period'] for f in candidates)
        for f in candidates:
            if f['period'] not in (latest, prior_quarter(latest)):
                continue
            base = f'https://www.sec.gov/Archives/edgar/data/{f["cik"]}/{f["accession"].replace("-", "")}/'
            cover = get(base + f['primaryDocument'])
            root = ET.fromstring(cover)
            f['amendment'] = ('addition' if 'NEW HOLDINGS' in xml_text(root, 'amendmentType').upper() else 'restatement') if xml_text(root, 'isAmendment') == 'true' else ''
            f['entryTotal'] = number(xml_text(root, 'tableEntryTotal'))
            f['valueTotal'] = number(xml_text(root, 'tableValueTotal'))
            files = json.loads(get(base + 'index.json'))['directory']['item']
            table = None
            for item in files:
                filename = item['name']
                if not filename.endswith('.xml') or filename == f['primaryDocument']:
                    continue
                content = get(base + filename)
                if 'infoTable' in content:
                    table = (filename, content)
                    break
            if table is None:
                raise ValueError(f'No information table found: {f["accession"]}')
            f.update(url=base + f['accession'] + '-index.html', coverUrl=base + f['primaryDocument'],
                     tableUrl=base + table[0], format='xml', latestChecked='SEC submissions API')
            (EVIDENCE / (f['accession'] + '-cover.xml')).write_text(cover, encoding='utf-8')
            (EVIDENCE / (f['accession'] + '-table.xml')).write_text(table[1], encoding='utf-8')
            filings.append(f)
    # Commit the manifest only after all managers collect successfully.
    (ASSETS / 'filings.json').write_text(json.dumps(filings, indent=2), encoding='utf-8')
    return filings


def read_filing(f):
    ext = 'xml' if f.get('format') == 'xml' else 'txt'
    table = (EVIDENCE / (f['accession'] + '-table.' + ext)).read_text(encoding='utf-8')
    cover = (EVIDENCE / (f['accession'] + '-cover.' + ext)).read_text(encoding='utf-8')
    rows = parse_xml(table) if ext == 'xml' else parse_table(table)
    if ext == 'xml':
        count, total = f['entryTotal'], f['valueTotal']
    else:
        clean = '\n'.join(page_lines(cover).values())
        count = number(re.search(r'Information Table Entry Total:\s*\|\s*([\d,]+)', clean)[1])
        total = number(re.search(r'Information Table Value Total:\s*\|\s*([\d,]+)', clean)[1])
    difference = sum(r['reportedValue'] for r in rows) - total
    if len(rows) != count or abs(difference) > count / 2:
        raise ValueError(f'Reconciliation failed {f["accession"]}: rows {len(rows)}/{count}, value {sum(r["reportedValue"] for r in rows)}/{total}')
    f.update(entryTotal=count, valueTotal=total, parsedRows=len(rows), parsedValue=sum(r['reportedValue'] for r in rows), valueDifference=difference,
             reconciliation='Passed' if not difference else f'Within row rounding tolerance ({difference:+g} reported units)')
    for r in rows:
        r.update(managerId=f['manager'], manager=f['name'], period=f['period'],
                 accession=f['accession'], filingUrl=f['url'], sourceUrl=f['tableUrl'])
        r['category'] = category(r)
        r['included'] = r['category'] == 'Stock'
        r['issuerId'] = r['cusip'][:6]
        ticker = TICKER_MAP.get(r['cusip'], {})
        r.update(ticker=ticker.get('ticker'), tickerLabel=ticker.get('ticker') or 'Ticker unavailable',
                 tickerSource=ticker.get('source'), tickerMethod=ticker.get('method'),
                 tickerNote=ticker.get('note', ''))
    return rows


def aggregate(rows):
    groups = {}
    for r in rows:
        key = (r['cusip'], r['putCall'], r['unit'])
        if key not in groups:
            groups[key] = {**r, 'reportedValue': 0, 'shares': 0, 'originalRows': 0,
                           'votingSole': 0, 'votingShared': 0, 'votingNone': 0}
        groups[key]['reportedValue'] += r['reportedValue']
        groups[key]['shares'] += r['shares']
        groups[key]['originalRows'] += 1
        for field in ('votingSole', 'votingShared', 'votingNone'):
            groups[key][field] += r.get(field, 0)
    return list(groups.values())


def change(current, prior, has_prior=True):
    if not has_prior:
        return 'No prior quarter'
    if not prior:
        return 'New'
    if not current:
        return 'Exited'
    if current['shares'] > prior['shares']:
        return 'Increased'
    if current['shares'] < prior['shares']:
        return 'Reduced'
    return 'Unchanged'


def rebuild():
    managers = json.loads((ASSETS / 'managers.json').read_text())
    filings = operative_filings(json.loads((ASSETS / 'filings.json').read_text()))
    rows = [r for f in filings for r in read_filing(f)]
    # Compare same-security implied prices across filers, without guessing a multiplier.
    prices = defaultdict(list)
    for r in rows:
        if r['included'] and r['shares']:
            prices[r['period'], r['cusip']].append(r['reportedValue'] / r['shares'])
    suspect = set()
    for f in filings:
        matched = anomalous = 0
        for r in rows:
            if r['accession'] != f['accession'] or not r['included'] or not r['shares']:
                continue
            peer = max(prices[r['period'], r['cusip']], default=0)
            if peer and peer > r['reportedValue'] / r['shares'] * 100:
                anomalous += 1
            if len(prices[r['period'], r['cusip']]) > 1:
                matched += 1
        if anomalous >= 3 and anomalous / max(1, matched) > .5:
            suspect.add(f['accession'])
        f['valueStatus'] = 'Scale unresolved; dollar amounts withheld' if f['accession'] in suspect else 'Reported dollars'
    overrides_path = ASSETS / 'corporate-actions.json'
    overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
    holdings, changes, coverage = [], [], []
    for m in managers:
        own = [f for f in filings if f['manager'] == m['id']]
        latest = max((f['period'] for f in own), default=None)
        if not latest:
            coverage.append({**m, 'status': 'Unavailable', 'latestPeriod': None, 'priorPeriod': None})
            continue
        prior = prior_quarter(latest)
        latest_rows = aggregate([r for r in rows if r['managerId'] == m['id'] and r['period'] == latest])
        prior_rows = aggregate([r for r in rows if r['managerId'] == m['id'] and r['period'] == prior])
        has_prior = any(f['period'] == prior for f in own)
        latest_total = sum(r['reportedValue'] for r in latest_rows if r['included'])
        prior_total = sum(r['reportedValue'] for r in prior_rows if r['included'])
        latest_issuers = {r['issuerId'] for r in latest_rows if r['included']}
        prior_issuers = {r['issuerId'] for r in prior_rows if r['included']}
        current_map = {r['cusip']: r for r in latest_rows if r['included']}
        prior_map = {r['cusip']: r for r in prior_rows if r['included']}
        scale_unknown = any(f['accession'] in suspect for f in own)
        for r in latest_rows:
            r['weight'] = r['reportedValue'] / latest_total if r['included'] and latest_total else None
            r['valueUSD'] = None if r['accession'] in suspect else r['reportedValue']
            holdings.append(r)
        for cusip in sorted(current_map.keys() | prior_map.keys()):
            current, previous = current_map.get(cusip), prior_map.get(cusip)
            row = {**(current or previous)}
            action = change(current, previous, has_prior)
            previous_shares = previous['shares'] if previous else 0
            adjustment = overrides.get(cusip, {})
            if adjustment.get('shareMultiplier') and adjustment.get('period') == latest:
                previous_shares *= adjustment['shareMultiplier']
                action = change(current, {**previous, 'shares': previous_shares} if previous else None, has_prior)
            current_shares = current['shares'] if current else 0
            pct = current_shares / previous_shares - 1 if previous_shares and has_prior else None
            prior_weight = previous['reportedValue'] / prior_total if previous and prior_total else 0 if has_prior else None
            weight = current['reportedValue'] / latest_total if current and latest_total else 0
            adjustment_note = adjustment.get('note', '') if adjustment.get('period') == latest else ''
            warning = adjustment_note if adjustment.get('exclude') and adjustment.get('period') == latest else ''
            # Detect probable class/identifier replacements; never count them as purchases/exits.
            if action in ('New', 'Exited'):
                other = prior_map.values() if action == 'New' else current_map.values()
                normalized = re.sub(r'[^A-Z0-9]', '', row['issuer'].upper())
                for candidate in other:
                    other_name = re.sub(r'[^A-Z0-9]', '', candidate['issuer'].upper())
                    if candidate['cusip'] != cusip and (other_name == normalized or other_name[:15] == normalized[:15]):
                        warning = warning or 'Possible identifier or share-class change; excluded from activity rankings'
                        break
            # Large inverse share/price jumps are candidates for splits, not proven trades.
            if current and previous and current_shares and previous_shares:
                ratio = current_shares / previous_shares
                value_ratio = current['reportedValue'] / previous['reportedValue'] if previous['reportedValue'] else 0
                if not adjustment and (ratio >= 1.8 or ratio <= .55) and abs(value_ratio - 1) < .15:
                    warning = 'Possible split or corporate action; excluded pending verification'
            is_new = has_prior and row['issuerId'] not in prior_issuers and row['issuerId'] in latest_issuers and not warning
            sell_fraction = max(0, -pct) if pct is not None else 0
            row.update(id=m['id'] + ':' + cusip, period=latest, priorPeriod=prior,
                       action=action, newStock=is_new, currentShares=current_shares,
                       priorShares=previous['shares'] if previous and has_prior else None,
                       adjustedPriorShares=previous_shares if has_prior else None,
                       shareChange=current_shares - previous_shares if has_prior else None,
                       shareChangePct=pct, currentWeight=weight, priorWeight=prior_weight,
                       weightChange=weight - prior_weight if prior_weight is not None else None,
                       currentValueUSD=current['reportedValue'] if current and not scale_unknown else 0 if not current else None,
                       priorValueUSD=previous['reportedValue'] if previous and not scale_unknown else 0 if not previous and has_prior else None,
                       removedShare=(prior_weight or 0) * sell_fraction,
                       currentFilingUrl=next(f['url'] for f in own if f['period'] == latest),
                       priorFilingUrl=previous['filingUrl'] if previous else next((f['url'] for f in own if f['period'] == prior), None),
                       valueStatus='Scale unresolved' if scale_unknown else 'Reported dollars',
                       adjustmentNote=adjustment_note, adjustmentSource=adjustment.get('source'),
                       warning=warning, rankEligible=has_prior and not warning)
            changes.append(row)
        current_filings = [f for f in own if f['period'] == latest]
        prior_filings = [f for f in own if f['period'] == prior]
        coverage.append({**m, 'latestPeriod': latest, 'priorPeriod': prior if has_prior else None,
                         'status': 'Comparable' if has_prior else 'Prior quarter unavailable',
                         'stockCount': len(current_map), 'reportedRowCount': sum(f['entryTotal'] for f in current_filings),
                         'stockValueUSD': None if scale_unknown else latest_total,
                         'topFiveWeight': sum(sorted((r['weight'] for r in latest_rows if r['included']), reverse=True)[:5]),
                         'filed': max(f['filed'] for f in current_filings),
                         'currentFilingUrl': current_filings[0]['url'], 'priorFilingUrl': prior_filings[0]['url'] if prior_filings else None,
                         'valueStatus': 'Scale unresolved; weights usable' if scale_unknown else 'Reported dollars',
                         'identityNote': 'DME Capital Management, LP d/b/a Greenlight Capital' if m['id'] == 'greenlight' else
                         'Q1 combines the adviser and parent reports; Q2 parent reports the adviser holdings per its 13F-NT' if m['id'] == 'pershing' else '',
                         'latestCheck': 'SEC submissions API' if any(f.get('latestChecked') for f in own) else 'Latest located via public filing discovery; complete live index unavailable'})
    now = datetime.now(timezone.utc).isoformat()
    snapshot_path = ROOT / 'src/data.json'
    snapshot = json.loads(snapshot_path.read_text())
    caveats = ['Quarter-end disclosed holdings; no individual trades, shorts, cash, or total fund assets.',
               'Changes measure adjusted share counts, not changes in market value or sale proceeds.',
               'Each manager uses its latest located quarter and immediately preceding quarter. Mixed reporting periods must be filtered for contemporaneous comparisons.',
               'Direct SEC API access was unavailable during this collection. No selected-manager Q3 filing was located; exhaustive newest-filing/amendment coverage is unverified.',
               'Duquesne and Baupost report values with apparent unit inconsistencies; absolute dollar figures are withheld, while within-book weights remain usable.',
               'Tickers are enriched from SEC issuer records and reviewed share-class aliases. Unmatched securities show Ticker unavailable with the issuer name; no symbol is guessed. Original CUSIPs remain in source evidence. Symbols are not proof of current listing status.',
               'New means newly disclosed relative to the prior quarter. Spin-offs and identifier changes may create holdings without purchases; flagged cases are excluded from activity rankings.']
    methods = [{'language': 'Python', 'code': 'python src/content/shared/analyze.py\nRead cached complete SEC pages, reconcile rows and values, select latest and adjacent prior quarter, combine verified manager relationships, classify securities, aggregate CUSIPs, calculate shares/weights, flag corporate actions and unit inconsistencies.'}]
    sources = [{'label': f['name'] + ' · ' + f['period'], 'url': f['url']} for f in filings]
    sources += [{'label': 'SEC ticker enrichment', 'url': url} for url in sorted({v['source'] for v in TICKER_MAP.values()})]
    def query(name, data, grain, definitions):
        return {'name': name, 'rows': data, 'methods': methods, 'source': {
            'provider': 'SEC EDGAR', 'classification': 'primary-source public filings', 'executedAt': now,
            'grain': grain, 'links': sources, 'files': [f['accession'] + '-table.' + ('xml' if f.get('format') == 'xml' else 'txt') for f in filings],
            'caveats': caveats, 'metricDefinitions': definitions,
            'evidenceFlow': [{'title': 'Primary filing pages', 'detail': 'Complete SEC information tables and filing covers were retrieved with the web research tool, paginated to completeness, and cached with original URLs and line numbers.'},
                             {'title': 'Reconciliation', 'detail': f'All {len(filings)} tables match cover-page row counts. Values reconcile within at most half a reported unit per row; any difference is preserved in filing reconciliation.'},
                             {'title': 'Reproduce', 'detail': 'Run python src/content/shared/analyze.py for the cached snapshot. For a fresh SEC collection, set SEC_USER_AGENT with a real contact email and add --fetch.'}]}}
    snapshot.update(title='13F manager activity', surface='dashboard', generatedAt=now,
                    status='reviewed', buildStatus='creating',
                    filters=[{'id': 'manager', 'label': 'Managers', 'field': 'manager', 'multiple': True,
                              'defaultValue': [], 'queryIds': ['changes', 'holdings', 'raw_holdings']},
                             {'id': 'period', 'label': 'Latest report', 'field': 'period', 'defaultValue': 'all',
                              'queryIds': ['changes', 'holdings']}],
                    queries={
                        'changes': query('Latest versus previous holdings', changes, 'manager × stock class × latest reporting period', [
                            {'label': 'Current weight', 'definition': 'Current stock value divided by all included current stock holdings; excludes ETFs, options, preferred shares and bonds.'},
                            {'label': 'Prior weight removed', 'definition': 'Prior stock portfolio weight multiplied by the fraction of adjusted shares reduced; a size indicator, not sale proceeds.'},
                            {'label': 'Big sell', 'definition': 'Full exit, or at least 25% of shares reduced from a position at least 1% of the previous stock portfolio. Dashboard thresholds are adjustable.'},
                            {'label': 'Shared favorites', 'definition': 'Each manager counts once per six-character CUSIP issuer identifier; positive and negative actions across classes count as mixed, not a buyer and seller simultaneously.'}]),
                        'holdings': query('Latest holdings', holdings, 'manager × security × latest reporting period', []),
                        'raw_holdings': query('Original filing rows', rows, 'filing accession × original information-table row', []),
                        'coverage': query('Manager filing coverage', coverage, 'manager', []),
                        'filings': query('Filing reconciliation', filings, 'filing accession', [])})
    snapshot_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding='utf-8')
    (ASSETS / 'analysis-review.json').write_text(json.dumps({'generatedAt': now, 'filings': len(filings), 'rawRows': len(rows),
        'managers': len(coverage), 'changes': len(changes), 'scaleUnresolved': sorted(suspect),
        'flaggedChanges': [{k: r[k] for k in ('manager', 'issuer', 'cusip', 'action', 'warning')} for r in changes if r['warning']]}, indent=2), encoding='utf-8')
    print(json.dumps({'filings': len(filings), 'rawRows': len(rows), 'managers': len(coverage), 'changes': len(changes),
                      'newStocks': sum(r['newStock'] for r in changes), 'valueScaleWarnings': len(suspect)}))
    return snapshot


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true', help='Collect current SEC XML; requires SEC_USER_AGENT and SEC network access')
    args = parser.parse_args()
    if args.fetch:
        fetch_live(json.loads((ASSETS / 'managers.json').read_text()))
    rebuild()
