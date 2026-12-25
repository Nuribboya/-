"""PUBG 공식 API에서 최근 2주 표본 경기를 받아 원, 착지, 이동 위치, 숨은 기록(hides.py), 문과 창문 위치만 뽑는다.
계정 정보는 저장하지 않고 경기 안에서만 쓰는 번호로 바꾼다. 중간에 끊기면 같은 명령으로 이어서 받는다.
결과: <폴더>/b_<맵>_<묶음>.npz, 경기 목록 list.json
사용: PUBG_API_KEY=... python3 fetch.py <저장 폴더> [경기 수 제한]   (필요: numpy orjson)"""
import orjson,json,zlib,sys,os,time,urllib.request,urllib.error
import numpy as np
import hides
from multiprocessing import Pool
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from collections import Counter
API='https://api.pubg.com/shards/steam/'
KEY=os.environ.get('PUBG_API_KEY') or 'proxy-injected' # 키를 저장해 둔 클로드 환경에서는 프록시가 진짜 키로 바꿔 넣는다
def api(path):
    q=urllib.request.Request(API+path,headers={'Accept':'application/vnd.api+json','Authorization':'Bearer '+KEY})
    for k in range(6):
        try:
            with urllib.request.urlopen(q,timeout=30) as f:return json.load(f)
        except urllib.error.HTTPError as e:
            if e.code in(400,404):return None
            if e.code in(401,403):raise SystemExit('API 키를 확인하세요')
            time.sleep(12)
        except OSError:time.sleep(2+3*k)
    raise ConnectionError(path)
def match(m):
    try:d=api('matches/'+m)
    except ConnectionError:return {'fail':1}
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
    reg=next((e.get('MatchId') or '' for e in ev if e['_T']=='LogMatchDefinition'),'').split('.')
    ix={};num=lambda a:ix.setdefault(a,len(ix));Z=[];J=[];L={};P=[];K={};O=set();last=None;end=0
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
        elif T=='LogObjectInteraction' and e.get('objectType')=='Door' or T=='LogObjectDestroy' and e.get('objectType')=='Window':
            l=e.get('objectLocation') or e['character']['location'];O.add((round(l['x']/100),round(l['y']/100),2 if 'KeyItem' in str(e.get('objectTypeAdditionalInfo')) else 0))
    return dict(id=m['id'],map=m['map'],type=m['type'],mode=m['mode'],at=m['at'],reg=reg[6] if len(reg)>6 else '',z=Z,j=J,l=[(num(a),)+v+(K.get(a,-1),) for a,v in L.items()],p=np.array(P,np.int32).reshape(-1,4),h=hides.stay(ev,ts,t0),o=np.array(sorted(O),np.int16).reshape(-1,3),end=end,nb=nb)
def cached(path,make):
    if not os.path.exists(path):
        v=make();json.dump(v,open(path+'.tmp','w'));os.replace(path+'.tmp',path)
    return json.load(open(path))
AGAIN='같은 명령을 다시 실행하면 이어서 받습니다'
def sample_ids():
    ids=set();T=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0)-timedelta(days=1)
    for i in range(13):
        try:d=api(f"samples?filter[createdAt-start]={(T-timedelta(days=i)).strftime('%Y-%m-%dT%H:%M:%SZ')}")
        except ConnectionError:raise SystemExit('표본 목록을 받지 못했습니다. '+AGAIN)
        if d:ids|={m['id'] for m in d['data']['relationships']['matches']['data']}
    return sorted(ids)
def listing(ids):
    with ThreadPoolExecutor(8) as p:L=[x for x in p.map(match,ids) if x]
    bad=sum('fail' in x for x in L)
    if bad>.03*len(ids):raise SystemExit(f'경기 정보 {len(ids)}개 중 {bad}개를 받지 못했습니다. '+AGAIN)
    return [x for x in L if 'fail' not in x and x['type'] in('official','competitive') and x['url'] and not x['cust']]
def main(out,lim=None,size=1000):
    os.makedirs(out,exist_ok=True);ids=cached(out+'/ids.json',sample_ids)
    M=cached(out+'/list.json',lambda:listing(ids[:lim*2] if lim else ids))[:lim];print('대상',len(M),dict(Counter(x['map'] for x in M)),flush=True)
    for k in range(0,len(M),size):
        done=f'{out}/done_{k//size}'
        if os.path.exists(done):continue
        by={};bad=0;t=time.time()
        with Pool(8) as p:
            for x in p.imap_unordered(one,M[k:k+size],2):
                if 'err' in x:bad+=1;continue
                P,H,O,meta=by.setdefault(x['map'],([],[],[],[]))
                for v,k_ in((P,'p'),(H,'h')):q=x.pop(k_);v.append(np.column_stack([np.full(len(q),len(meta),q.dtype),q]))
                O.append(x.pop('o'));meta.append(x)
        if bad>.1*len(M[k:k+size]):raise SystemExit(f'경기 기록 {len(M[k:k+size])}개 중 {bad}개를 받지 못했습니다. '+AGAIN)
        for name,(P,H,O,meta) in by.items():np.savez_compressed(f'{out}/b_{name}_{k//size}.npz',p=np.concatenate(P),h=np.concatenate(H),o=np.unique(np.concatenate(O),axis=0),meta=json.dumps(meta))
        open(done,'w').close();print(f'{min(k+size,len(M))}/{len(M)}판, 못 받음 {bad}, {time.time()-t:.0f}초',flush=True)
if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else None)
