"""숨을 자리: 실제 경기에서 사람들이 가만히 숨어 있던 자리를 1m 단위로 찾아 data/<map>.json 의 h 에 넣는다 (crowd.py 다음에 실행)
stay: 경기 하나에서 반경 5m 안에 40초 넘게 머문 기록 [x, y, 시작, 끝, 적에게 맞았나, 사망 시각(-1 생존)]. fetch.py 가 부른다
      차 안, 기절, 잠수, 직전 1분에 쏘거나 맞은 사람, 죽었다가 돌아온 사람은 뺀다
자리: 서로 다른 2판 이상이 6m 안에서 겹친 곳. 열쇠로 여는 비밀방은 뺀다
h: 한 자리 7바이트 = x, y(맵 폭의 1/65536, 2바이트씩), 숨은 판 수, 안 맞고 떠난 비율 %, 종류
   종류: 0 트인 곳(바위, 수풀), 1 문이나 창문 8m 안, 2 문이나 창문 25m 안이거나 구조물 옆, 3 길가나 다리(ground.npz)
   비율은 기록이 적을수록 근처 120m 평균 쪽으로 당긴다(20명만큼. 다른 경기로 채점했을 때 예상과 실제가 맞는 값). ha: 맵 평균 %
사용: python3 hides.py <fetch 폴더> <map> [시작 비율 끝 비율 출력 폴더]"""
import sys,json,glob,base64
import numpy as np
from scipy.spatial import cKDTree
from crowd import MAP,HERE
DT=[('x','<u2'),('y','<u2'),('n','u1'),('q','u1'),('b','u1')]
def stay(ev,ts,t0):
    P={};fire={};hit={};down={};die={};land={};far=lambda e:(e.get('attacker') or {}).get('accountId') and (e.get('victim') or {}).get('accountId') and e['attacker'].get('teamId')!=e['victim'].get('teamId')
    for e in ev:
        T=e['_T']
        if T=='LogPlayerPosition':
            c=e['character'];l=c['location'];t=e.get('elapsedTime') or 0
            if t>30 and l['z']<150000 and c['accountId'][:3]!='ai.':P.setdefault(c['accountId'],[]).append((t,l['x']/100,l['y']/100,bool(c.get('isInVehicle') or c.get('isDBNO'))))
        elif T=='LogPlayerAttack':
            if (e.get('weapon') or {}).get('category')=='Weapon' and (e.get('attacker') or {}).get('accountId'):fire.setdefault(e['attacker']['accountId'],[]).append(ts(e['_D'])-t0)
        elif T in('LogPlayerTakeDamage','LogPlayerMakeGroggy'):
            if far(e):(hit if T=='LogPlayerTakeDamage' else down).setdefault(e['victim']['accountId'],[]).append(ts(e['_D'])-t0)
        elif T=='LogPlayerKillV2':
            v=(e.get('victim') or {}).get('accountId');k=(e.get('killer') or e.get('finisher') or {}).get('accountId')
            if v:die.setdefault(v,[]).append((ts(e['_D'])-t0,bool(k) and k!=v))
        elif T=='LogParachuteLanding':
            c=e['character'];land.setdefault(c['accountId'],(ts(e['_D'])-t0,c['location']['x']/100,c['location']['y']/100))
    o=[]
    for a,p in P.items():
        if a not in land:continue
        p.sort();n=len(p);j=0;lt,lx,ly=land[a];dead=die.get(a,[(1e9,False)])[0];h=hit.get(a,[])+down.get(a,[]);f=fire.get(a,[])
        while j<n:
            if p[j][3]:j+=1;continue
            sx,sy=p[j][1:3];k=j+1
            while k<n and not p[k][3] and p[k][0]-p[k-1][0]<=25 and (p[k][1]-sx/(k-j))**2+(p[k][2]-sy/(k-j))**2<=25:sx+=p[k][1];sy+=p[k][2];k+=1
            b,e=p[j][0],p[k-1][0]
            if e-b<38:j+=1;continue
            x,y=sx/(k-j),sy/(k-j);j=k
            if b<=lt+20 or b>dead[0] or b<lt+60 and np.hypot(x-lx,y-ly)<15 or any(b-60<=t<b-2 for t in h) or any(b-60<=t<b for t in f):continue
            o.append((x,y,b,e,any(b-2<=t<=e+12 for t in h) or dead[1] and dead[0]<=e+15,dead[0] if dead[0]<1e9 else -1))
    return np.array(o,np.float32).reshape(-1,6)
def data(folder,m,a=0.,b=1.):
    """[판 번호, x, y, 시작, 끝, 맞았나, 사망]과 문, 창문 위치. a~b: 경기를 시간순으로 놓고 그 구간만"""
    H=[];O=[];at=[]
    for f in sorted(glob.glob(f'{folder}/b_{MAP[m][0]}_*.npz')):
        z=np.load(f);h=z['h'].astype(float);h[:,0]+=len(at);H.append(h);O.append(z['o']);at+=[x['at'] for x in json.loads(str(z['meta']))]
    r=np.empty(len(at));r[np.argsort(at,kind='stable')]=np.arange(len(at));H=np.concatenate(H);O=np.concatenate(O);q=r[H[:,0].astype(int)];return H[(q>=int(len(at)*a))&(q<int(len(at)*b))],O
def clean(H,O):
    key=O[O[:,2]==2,:2];return H[cKDTree(key).query(H[:,1:3])[0]>12] if len(key) else H
def kind(m,P,O):
    G=np.load(HERE+'/tools/ground.npz')[m];w=MAP[m][1];i=(P/w*len(G)).astype(int).clip(0,len(G)-1);v=G[i[:,1],i[:,0]];D=O[O[:,2]<2,:2];d=cKDTree(D).query(P)[0] if len(D) else np.full(len(P),1e9)
    return np.where(d<=8,1,np.where((d<=25)|(v==1),2,np.where(v==2,3,0)))
def spots(m,H,O):
    """한 줄: x, y, 판 수, 맞은 비율, 종류"""
    H=clean(H,O);P=H[:,1:3];K=cKDTree(P);g=H[:,0].astype(int);A=H[:,5];mu=A.mean();games=lambda i:len(set(g[i].tolist()));N=K.query_ball_point(P,6);c=np.array([games(i) for i in N]);used=np.zeros(len(P),bool);o=[]
    for i in np.argsort(-c,kind='stable'):
        if c[i]<2:break
        if used[i]:continue
        q=np.median(P[N[i]],0);v=K.query_ball_point(q,6)
        if games(v)<2:q=P[i];v=N[i]
        used[K.query_ball_point(q,10)]=used[i]=True;f=K.query_ball_point(q,120);pr=(A[f].sum()+100*mu)/(len(f)+100);o.append((*q,games(v),(A[v].sum()+20*pr)/(len(v)+20)))
    o=np.array(o).reshape(-1,4);return np.column_stack([o,kind(m,o[:,:2],O)]),mu
def test(m,j,H,O):
    """자료 j 의 자리를, 그 자리를 만들 때 쓰지 않은 경기로 잰다. 시작 4분 뒤부터 1분 넘게 숨은 사람. [아는 자리, 그 밖] x [인원, 맞은 사람, 4분 뒤에도 산 사람]"""
    r=np.frombuffer(base64.b64decode(j['h']),DT);S=np.column_stack([r['x'],r['y']])/65536*MAP[m][1];H=clean(H,O);H=H[(H[:,3]>240)&(H[:,4]-H[:,3]>=58)];d=cKDTree(S).query(H[:,1:3])[0];al=(H[:,6]<0)|(H[:,6]>H[:,3]+240);return [[int(q.sum()),int(H[q,5].sum()),int(al[q].sum())] for q in(d<=6,d>10)]
def main(folder,m,a=0.,b=1.,out=HERE+'/data'):
    w=MAP[m][1];H,O=data(folder,m,a,b);S,mu=spots(m,H,O);r=np.zeros(len(S),DT)
    r['x'],r['y']=np.round(S[:,:2]/w*65536).clip(0,65535).T;r['n']=S[:,2].clip(0,255);r['q']=np.round(100*(1-S[:,3]));r['b']=S[:,4]
    j=json.load(open(f'{out}/{m}.json'));j['h']=base64.b64encode(r.tobytes()).decode();j['ha']=round(100*(1-mu));json.dump(j,open(f'{out}/{m}.json','w'));print(m,'숨을 자리',len(S),'곳(트인 곳, 건물, 건물 옆, 길가',*np.bincount(S[:,4].astype(int),minlength=4),'), 숨은 기록',len(H),'안 맞은 비율',j['ha'],'%',flush=True);return S
if __name__=='__main__':main(sys.argv[1],sys.argv[2],*[float(v) if i<2 else v for i,v in enumerate(sys.argv[3:])])
