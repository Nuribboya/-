"""PUBG 공식 API에서 최근 2주 표본 경기를 받아 원, 착지, 이동 위치만 뽑는다.
계정 정보는 저장하지 않고 경기 안에서만 쓰는 번호로 바꾼다.
사용: PUBG_API_KEY=... python3 fetch.py <저장 폴더> [경기 수 제한]   (필요: numpy orjson)"""
import orjson,json,zlib,sys,os,time,urllib.request,urllib.error,random
import numpy as np
from multiprocessing import Pool
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from collections import Counter
API='https://api.pubg.com/shards/steam/'
def api(path):
    q=urllib.request.Request(API+path,headers={'Accept':'application/vnd.api+json','Authorization':'Bearer '+os.environ.get('PUBG_API_KEY','')})
    for k in range(6):
        try:
            with urllib.request.urlopen(q,timeout=30) as f:return json.load(f)
        except urllib.error.HTTPError as e:
            if e.code in(400,404):return None
            if e.code in(401,403):raise SystemExit('API 키를 확인하세요')
            time.sleep(12)
        except OSError:time.sleep(2)
def match(m):
    d=api('matches/'+m)
    if not d:return None
    a=d['data']['attributes'];u=[x['attributes']['URL'] for x in d['included'] if x['type']=='asset']
    return dict(id=m,map=a['mapName'],type=a['matchType'],mode=a['gameMode'],at=a['createdAt'],cust=a['isCustomMatch'],url=u[0] if u else None)
ts=lambda s:datetime.fromisoformat(s[:19]).timestamp()
def load(u):
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers={'Accept-Encoding':'gzip'}),timeout=60) as f:b=f.read()
            return len(b),orjson.loads(zlib.decompress(b,31) if b[:2]==b'\x1f\x8b' else b)
        except Exception as e:er=e;time.sleep(1+k)
    raise er
def one(m):
    try:nb,ev=load(m['url'])
    except Exception as e:return {'id':m['id'],'err':str(e)[:80]}
    t0=next((ts(e['_D']) for e in ev if e['_T']=='LogMatchStart'),None)
    if t0 is None:return {'id':m['id'],'err':'no start'}
    ix={};num=lambda a:ix.setdefault(a,len(ix));Z=[];J=[];L={};P=[];K={};last=None;end=0
    for e in ev:
        T=e['_T']
        if T=='LogPlayerPosition':
            c=e['character'];a=c['accountId'];el=e.get('elapsedTime') or 0
            if 60<el<=1800 and a[:3]!='ai.':
                l=c['location']
                if l['z']<100000:P.append((num(a),round(l['x']/100),round(l['y']/100),round(el)))
        elif T=='LogGameStatePeriodic':
            g=e['gameState'];w=g.get('poisonGasWarningPosition') or {};q=g.get('poisonGasWarningRadius') or 0;k=(round(w.get('x',0)),round(w.get('y',0)),round(q));end=g.get('elapsedTime') or end
            if q>0 and k!=last:Z.append((g.get('elapsedTime'),)+k+(g.get('numAlivePlayers'),));last=k
        elif T=='LogParachuteLanding':
            c=e['character'];a=c['accountId'];l=c['location']
            if a[:3]!='ai.' and a not in L:L[a]=(round(l['x']/100),round(l['y']/100),round(ts(e['_D'])-t0))
        elif T=='LogVehicleLeave':
            if 'Aircraft' in str((e.get('vehicle') or {}).get('vehicleId')):
                l=e['character']['location'];J.append((round(l['x']/100),round(l['y']/100)))
        elif T=='LogPlayerKillV2':
            v=e.get('victim') or {}
            if v.get('accountId'):K[v['accountId']]=round(ts(e['_D'])-t0)
    return dict(id=m['id'],map=m['map'],type=m['type'],mode=m['mode'],at=m['at'],z=Z,j=J,l=[(num(a),)+v+(K.get(a,-1),) for a,v in L.items()],p=np.array(P,np.int32).reshape(-1,4),end=end,nb=nb)
if __name__=='__main__':
    out=sys.argv[1];lim=int(sys.argv[2]) if len(sys.argv)>2 else 10**9;ids=set();T=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0)-timedelta(days=1)
    for i in range(13):
        d=api(f"samples?filter[createdAt-start]={(T-timedelta(days=i)).strftime('%Y-%m-%dT%H:%M:%SZ')}")
        if d:ids|={m['id'] for m in d['data']['relationships']['matches']['data']}
    ids=sorted(ids);random.Random(7).shuffle(ids);ids=ids[:lim*2]
    with ThreadPoolExecutor(8) as p:M=[x for x in p.map(match,ids) if x and x['type'] in('official','competitive') and x['url'] and not x['cust']]
    M=M[:lim];print(len(M),Counter(x['map'] for x in M),flush=True)
    for k in range(0,len(M),1500):
        P=[];meta=[]
        with Pool(8) as p:
            for x in p.imap_unordered(one,M[k:k+1500],2):
                if 'err' in x:continue
                q=x.pop('p');P.append(np.column_stack([np.full(len(q),len(meta),np.int32),q]));meta.append(x)
        np.savez_compressed(f'{out}/b_{k//1500}.npz',p=np.concatenate(P),meta=json.dumps(meta));print(k+len(meta),flush=True)
