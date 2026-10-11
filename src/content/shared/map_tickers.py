"""Build CUSIP-to-ticker enrichment from cached SEC company ticker records.

Only unique exact/normalized or high-confidence issuer-name matches are used.
Ambiguous share classes require a reviewed override; unmatched rows stay null.
"""
from collections import defaultdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[3]
ASSETS=ROOT/'src/content/assets'
SOURCE='https://www.sec.gov/files/company_tickers.json'
WORDS={'INTL':'INTERNATIONAL','FINL':'FINANCIAL','MGMT':'MANAGEMENT','HLDGS':'HOLDINGS','HLDG':'HOLDINGS','HLDNGS':'HOLDINGS','HOLD':'HOLDINGS','HOLDING':'HOLDINGS','SVCS':'SERVICES','SYS':'SYSTEMS','TECHN':'TECHNOLOGY','TECHS':'TECHNOLOGY','TECHNOLOGIES':'TECHNOLOGY','PPTY':'PROPERTY','RLTY':'REALTY','TR':'TRUST','CMNTYS':'COMMUNITIES','ENTMT':'ENTERTAINMENT','RESH':'RESEARCH','MATLS':'MATERIALS','LABS':'LABORATORIES','MTRS':'MOTORS','INDL':'INDUSTRIAL','INDS':'INDUSTRIES','ELEC':'ELECTRIC','MKTS':'MARKETS','ENRGY':'ENERGY','COMMUN':'COMMUNICATIONS','PHARMACEUTIC':'PHARMACEUTICAL','PHARMA':'PHARMACEUTICALS','COR':'CORPORATION','INCORPORATED':'INC','BK':'BANK','INVT':'INVESTMENT','INVSTMNT':'INVESTMENT','COS':'COMPANIES','RES':'RESOURCES','AIRLS':'AIRLINES','PAC':'PACIFIC','PETE':'PETROLEUM','RUBR':'RUBBER','INS':'INSURANCE','SECD':'SECURED','FD':'FUND','FND':'FUND','SVS':'SERVICES','MFG':'MANUFACTURING','MANUFAC':'MANUFACTURING','PLUS':'AND'}
DROP={'THE','INC','CORPORATION','CORP','CO','COMPANY','COMPANIES','LTD','PLC','LP','NV','SA','N','V','NEW','DEL','DE','HOLDINGS','GROUP','FORMERLY','LIMITED'}
def normalized(s):
    s=re.sub(r'/.*','',s.upper()).replace("'",'').replace('&',' AND ')
    return ' '.join(x for x in (WORDS.get(x,x) for x in re.findall('[A-Z0-9]+',s)) if x not in DROP)

def main():
    records=json.loads((ASSETS/'sec-tickers-combined.json').read_text(encoding='utf-8'))
    companies=[(int(k),r,normalized(r['title'])) for k,r in records.items()]
    companies.sort()
    index=defaultdict(set)
    for i,(_,r,name) in enumerate(companies):
        for word in name.split():
            if len(word)>=2:index[word[:4]].add(i)
    q=json.loads((ROOT/'src/data.json').read_text(encoding='utf-8'))['queries']
    rows={r['cusip']:r for r in q['changes']['rows']}
    overrides_path=ASSETS/'ticker-overrides.json'
    overrides=json.loads(overrides_path.read_text(encoding='utf-8')) if overrides_path.exists() else {}
    result,review={},[]
    for cusip,row in rows.items():
        name=normalized(row['issuer']); ids=set()
        for word in name.split():ids.update(index[word[:4]])
        ranked=[]
        for i in ids:
            k,r,n=companies[i]
            score=SequenceMatcher(None,name,n).ratio()
            if len(name)>=12 and (n.startswith(name) or name.startswith(n)) and min(len(name),len(n))/max(len(name),len(n))>.65:score=max(score,.98)
            if set(name.split())==set(n.split()):score=1
            ranked.append((score,k,r,n))
        ranked.sort(key=lambda x:(-x[0],x[1]))
        if not ranked and cusip not in overrides:review.append([cusip,row['issuer'],row['securityClass'],[]]);continue
        best=ranked[0] if ranked else (0,None,{},'')
        second=next((c for c in ranked[1:] if c[2]['cik_str']!=best[2]['cik_str']),(.0,))
        if cusip in overrides:
            ov=overrides[cusip]; selected=next((r for _,r,_ in companies if r['ticker']==ov['ticker']),None)
            if not selected:
                if not ov.get('source') or ov['source']==SOURCE:raise ValueError(f'Override ticker lacks specific verification: {cusip} {ov}')
                selected={'ticker':ov['ticker'],'title':row['issuer'],'cik_str':ov.get('cik')}
            result[cusip]={'ticker':ov['ticker'],'issuer':row['issuer'],'matchedTitle':selected['title'],'cik':selected['cik_str'],'source':ov.get('source',SOURCE),'method':'Reviewed share-class / issuer alias','note':ov.get('note','')}
        elif (best[0]==1 and second[0]<1) or (best[0]>=.93 and best[0]-second[0]>=.08):
            result[cusip]={'ticker':best[2]['ticker'],'issuer':row['issuer'],'matchedTitle':best[2]['title'],'cik':best[2]['cik_str'],'source':SOURCE,'method':'Unique SEC normalized issuer-name match','matchScore':best[0]}
        else:review.append([cusip,row['issuer'],row['securityClass'],[(round(c[0],3),c[2]['ticker'],c[2]['title']) for c in ranked[:3]]])
        if re.search(r'\*W\b|\bWTS?\b|WARRANT',row['securityClass']):result.pop(cusip,None)
    (ASSETS/'tickers.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (ASSETS/'ticker-review.json').write_text(json.dumps(review,indent=2),encoding='utf-8')
    print(json.dumps({'matchedStockClasses':len(result),'unresolvedStockClasses':len(rows)-len(result)}))
    print('\n'.join(str(r) for r in review))
if __name__=='__main__':main()
