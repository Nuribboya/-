"""PUBG 텔레메트리(*.json.gz)에서 원, 착지, 이동 위치만 뽑는다. 결과에는 계정 끝 6자리가 남으니 커밋하지 말 것.
사용: python3 -I extract.py t.json <텔레메트리 폴더>"""
import gzip,json,glob,sys
from multiprocessing import Pool
def f(p):
    try: ev=json.load(gzip.open(p))
    except Exception as e: return {'p':p,'err':str(e)[:80]}
    o={'p':p.split('/')[-1][:44],'map':None,'zones':[],'land':[],'pos':[],'kill':[],'jump':[]};last=None;t0=None;seen=set()
    from datetime import datetime
    ts=lambda s:datetime.fromisoformat(s[:19]).timestamp()
    for e in ev:
        T=e.get('_T')
        if T=='LogMatchStart': o['map']=e.get('mapName');o['start']=e['_D'];t0=ts(e['_D']);o['mode']=e.get('teamSize');o['cv']=e.get('isCustomGame');o['n']=len(e.get('characters') or [])
        elif T=='LogMatchDefinition': o['mid']=e.get('MatchId')
        elif T=='LogGameStatePeriodic':
            g=e['gameState'];w=g.get('poisonGasWarningPosition') or {};r=g.get('poisonGasWarningRadius') or 0;k=(round(w.get('x',0)),round(w.get('y',0)),round(r))
            if r>0 and k!=last: o['zones'].append((g.get('elapsedTime'),)+k+(g.get('numAlivePlayers'),));last=k
        elif T=='LogParachuteLanding':
            c=e['character'];l=c['location'];a=c['accountId']
            if a not in seen: seen.add(a);o['land'].append((round(l['x']),round(l['y']),round(ts(e['_D'])-t0) if t0 else None,int(a.startswith('ai.'))))
        elif T=='LogVehicleLeave' and 'Aircraft' in str((e.get('vehicle') or {}).get('vehicleId')):
            l=e['character']['location'];o['jump'].append((round(l['x']),round(l['y'])))
        elif T=='LogPlayerPosition' and t0:
            c=e['character'];l=c['location'];a=c['accountId'];el=e.get('elapsedTime') or 0
            if el>60 and not a.startswith('ai.') and l['z']<100000: o['pos'].append((a[-6:],round(l['x']/100),round(l['y']/100),el))
        elif T=='LogPlayerKillV2' and t0:
            v=(e.get('victim') or {});l=v.get('location')
            if l: o['kill'].append((round(l['x']/100),round(l['y']/100),round(ts(e['_D'])-t0)))
    return o
if __name__=='__main__':
    fs=glob.glob(sys.argv[2]+'/*.gz')
    with Pool(4) as p: r=p.map(f,fs,4)
    json.dump(r,open(sys.argv[1],'w'))
    from collections import Counter
    print(len(fs),Counter(x.get('map') for x in r),[x for x in r if 'err' in x][:3]);print(Counter((x.get('start') or '')[:10] for x in r));print(Counter(x.get('mode') for x in r),Counter(x.get('cv') for x in r),len({x.get('mid') for x in r}))
    x=next(q for q in r if q.get('zones'));print(x['mid'],x['zones'][:12],len(x['land']),len(x['pos']))
