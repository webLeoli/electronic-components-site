"""Read-only live/GSC audit; writes only local evidence, never site settings."""
import json, re, csv
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from urllib.parse import quote, unquote, urlsplit
import requests
from bs4 import BeautifulSoup
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

OUT = Path('output/seo/audit-2026-09-06')
OUT.mkdir(parents=True, exist_ok=True)
def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
def part(url):
    chunks = urlsplit(url).path.split('/', 3)
    return unquote(chunks[3]) if len(chunks) == 4 and chunks[1] == 'product' else None
new = json.loads(Path('output/gsc/gsc-priority-2026-09-02.json').read_text(encoding='utf-8'))['selected'][:50]
source = Path('src/data/core-product-seo.js').read_text(encoding='utf-8')
members = re.findall(r"'([^']+)'", source.split('new Set([', 1)[1].split(']);', 1)[0])
deep = re.findall(r"^  '([^']+)':", source.split('const EDITORIAL_DETAILS = {', 1)[1].split('const clean', 1)[0], re.M)
historical = {}
with Path('output/gsc/pages.csv').open(encoding='utf-8-sig') as f:
    for row in csv.DictReader(f):
        if part(row['page']) in members: historical[part(row['page'])] = row['page']
for row in new: historical[row['partNumber']] = row['url']
targets = []
for pn in members:
    if pn not in historical: continue
    u = historical[pn]
    prefix = u.split('/product/',1)[0]+'/product/'+u.split('/product/',1)[1].split('/')[0]+'/'
    targets.append({'part':pn,'url':prefix+quote(pn,safe=''), 'cohort':'new50' if pn in {x['partNumber'] for x in new} else 'original50'})
save('targets.json', targets)

c = Credentials.from_authorized_user_file('output/gsc/token.json', ['https://www.googleapis.com/auth/webmasters.readonly'])
if c.expired: c.refresh(Request())
headers = {'Authorization':'Bearer '+c.token}
base = 'https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Afpgacenter.com'
def gsc(body):
    r = requests.post(base+'/searchAnalytics/query',headers=headers,json=body,timeout=45)
    r.raise_for_status()
    return r.json()
daily = gsc({'startDate':'2026-08-01','endDate':'2026-09-05','dimensions':['date'],'type':'web','dataState':'final'})
save('daily.json', daily)
last = max(r['keys'][0] for r in daily.get('rows',[]))
pages = gsc({'startDate':'2026-08-24','endDate':last,'dimensions':['date','page'],'rowLimit':25000,'type':'web','dataState':'final'})
save('page-daily.json', pages)
r = requests.get(base+'/sitemaps',headers=headers,timeout=30)
save('gsc-sitemaps.json',r.json())
print('GSC final through',last, 'targets',len(targets),flush=True)

def inspect(t):
    result = dict(t)
    try:
        r=requests.post('https://searchconsole.googleapis.com/v1/urlInspection/index:inspect',headers=headers,json={'inspectionUrl':t['url'],'siteUrl':'sc-domain:fpgacenter.com','languageCode':'en-US'},timeout=40)
        r.raise_for_status()
        result['gsc']=r.json().get('inspectionResult',{}).get('indexStatusResult',{})
        r=requests.get(t['url'],timeout=25)
        s=BeautifulSoup(r.content,'html.parser')
        sec=s.find(id='product-description')
        text=sec.get_text(' ',strip=True) if sec else ''
        result['live']={'http':r.status_code,'url':r.url,'title':s.title.get_text() if s.title else '', 'canonical':(s.find('link',rel='canonical') or {}).get('href'), 'robots':(s.find('meta',attrs={'name':'robots'}) or {}).get('content','default'), 'overviewChars':len(text),'engineering':'Engineering notes' in text,'source':'Technical reference:' in text,'genericDuplicate':'is listed under' in text}
        if t['part'] in deep: result['overview']=text
    except Exception as e: result['error']=str(e)[:300]
    return result
results=[]
with ThreadPoolExecutor(max_workers=3) as pool:
    for f in as_completed([pool.submit(inspect,t) for t in targets]):
        results.append(f.result())
        if len(results)%20==0:
            save('inspection-live.json',results)
            print('Inspected',len(results),flush=True)
save('inspection-live.json',results)
raw=json.loads(Path('output/gsc/discovered-not-indexed-2026-09-02.json').read_text())
raw=[r['url'] for r in raw if len(urlsplit(r['url']).path.split('/'))>4]
def check_redirect(url):
    try:
        r=requests.get(url,timeout=20)
        return {'url':url,'chain':[h.status_code for h in r.history],'final':r.status_code,'destination':r.url}
    except Exception as e: return {'url':url,'error':str(e)[:160]}
with ThreadPoolExecutor(max_workers=4) as pool: redirects=list(pool.map(check_redirect,raw))
save('redirects.json',redirects)
summary={'checkedAt':datetime.now(timezone.utc).isoformat(),'finalDataThrough':last,'targets':len(targets),'deepEditorialCount':len(deep),'cohorts':{},'redirects':dict(Counter(str((x.get('chain'),x.get('final'))) for x in redirects))}
for group in ['original50','new50']:
    rr=[r for r in results if r['cohort']==group]
    summary['cohorts'][group]={'coverage':dict(Counter(r.get('gsc',{}).get('coverageState','ERROR') for r in rr)), 'live':dict(Counter(str(r.get('live',{}).get('http')) for r in rr)), 'crawledSinceSep2':sum(r.get('gsc',{}).get('lastCrawlTime','')>='2026-09-02' for r in rr)}
save('summary.json',summary)
print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
