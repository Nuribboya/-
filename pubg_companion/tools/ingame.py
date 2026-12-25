"""자기장이 뜬 뒤 추천의 근거를 잰다. 매주 돌리지 않고, 자기장 규칙이 크게 바뀌었을 때만 다시 재서 index.html 의 LIVE 에 옮긴다.
1) 자리 점수: 차를 타지 않고 조용히 걷던 사람(최근 3분 이동 5~300m, 잠수 제외)이 단계 중간에 원 안 어디에 있었는지와 세 단계 뒤까지 살았는지
   LIVE 한 줄 = [기본, 다음 원 확률(0.8에서 자름), 인원이 2배 될 때(1명 아래는 1명으로), 1km 걸을 때, 확률×인원(첫 원만)]. 1km 걸을 때는 이동 거리를 넣은 회귀를 보고 정했고 여기서는 재지 않는다. 짝수 번째 경기로 맞추고 홀수 번째 경기로 채점한다
2) 머물기 대 이동: 새 원이 뜬 순간(첫 원은 150초 뒤) 같은 조건이던 사람 중 40초 동안 15m도 안 움직인 쪽과 가운데로 60m 넘게 걸어간 쪽
3) 헤엄 속도: 물 위에서 10초 동안 움직인 거리
사용: python3 tools/ingame.py <refresh 폴더>/raw   (4코어에서 20초)"""
import sys,json,base64
from multiprocessing import Pool
import numpy as np
from crowd import MAP,HERE,data
from zones import rings,ground,share
RIM=np.array([[.81,.85,.94,1.14,1.27],[.69,.84,.95,1.17,1.35],[.71,.85,.98,1.19,1.28],[.74,.87,1.04,1.17,1.18]]) # index.html 의 RIM
def odds(rng,L,X,Y,c,r,r2,e):
    """다음 원에 들 확률: 앱과 같은 방식"""
    u=(r-r2)*rng.random(400)**e;h=rng.random(400)*6.28318;x=c[0]+u*np.cos(h);y=c[1]+u*np.sin(h);s=share(L,x,y,max(r2,.002))>=.5
    if s.sum()<20:s[:]=True
    return (np.hypot(X[:,None]-x[s],Y[:,None]-y[s])<r2).mean(1)
def one(a):
    folder,m,part=a;w=MAP[m][1];j=json.load(open(f'{HERE}/data/{m}.json'));L=ground(m);rng=np.random.default_rng(5);A=[];B=[];sw=[]
    E,Q=[((np.frombuffer(base64.b64decode(j[k]),np.uint8)/32.)**2).reshape(137,137) for k in 'em']
    for k,(x,p) in enumerate(data(folder,m)):
        if k%4!=part or not len(p) or not x['l']:continue
        q=rings(x,w);T=[]
        for t,_,_,r,_ in x['z']:
            if not T or r<T[-1][1]*.95:T.append((t,r))
        T=[t for t,_ in T]
        if len(q)<3:continue
        ids,lx,ly,lt,d=np.array(sorted(x['l']),float).T;ids=ids.astype(int);d=np.where(d<0,1e9,d);p=p[np.argsort(p[:,0]*100000+p[:,3])];p=p[np.isin(p[:,0],ids)]
        if not len(p):continue
        key=p[:,0]*100000+p[:,3];o=np.searchsorted(ids,p[:,0]);st=np.r_[0,np.hypot(np.diff(p[:,1]),np.diff(p[:,2]))];dt=np.r_[99,np.maximum(1,np.diff(p[:,3]))];off=np.r_[True,p[1:,0]!=p[:-1,0]]|(p[:,3]<lt[o]+15);st[off]=0
        cum=np.cumsum(st);car=np.cumsum((st/dt>8.5)&(dt<=15));act=np.isin(ids,p[(p[:,3]>lt[o]+20)&(p[:,3]<lt[o]+240)&(np.hypot(p[:,1]-lx[o],p[:,2]-ly[o])>=15),0])
        g=lambda i:~L[np.clip(p[i,2]*273//w,0,272).astype(int),np.clip(p[i,1]*273//w,0,272).astype(int)];i=np.nonzero((dt>=8)&(dt<=12)&~off)[0];i=i[g(i)&g(i-1)];v=st[i]/dt[i];sw+=list(v[(v>.8)&(v<7)])
        def at(t):
            i=np.clip(np.searchsorted(key,ids*100000+t),0,len(p)-1);return i,(p[i,0]==ids)&(abs(p[i,3]-t)<=12)
        for n in range(min(len(q)-1,7)):
            c,r=q[n][:2],q[n][2];r2=q[n+1][2];e=.75 if n==6 else .5;later=lambda s,h:s>(T[n+h] if n+h<len(T) else x['end'])
            def feat(i):
                X=p[i,1]/w;Y=p[i,2]/w;rho=np.hypot(X-c[0],Y-c[1])/r;C=(Q if n else E)[np.clip(Y*137,0,136).astype(int),np.clip(X*137,0,136).astype(int)]
                return odds(rng,L,X,Y,c,r,r2,e),C*RIM[min(n,6)-3][np.minimum(4,(rho**2*5).astype(int))] if n>2 else C,(rho-1)*r*w
            tm=(T[n]+T[n+1])//2;i,a=at(tm);b,_=at(tm-180);z0,_=at(T[n]);ok=a&act&(d>tm)&(car[i]==car[z0])&(cum[i]-cum[b]>=5)&(cum[i]-cum[b]<300)
            if ok.any():z,C,out=feat(i[ok]);A.append(np.column_stack([np.full(len(z),n+1),z,C,out,later(d[ok],3 if n<6 else 2),np.full(len(z),k//4%2)]))
            t0=T[n]+(150 if n==0 else 5);i,a=at(t0);i1,b=at(t0+40);ib,s=at(t0-120);ok=a&b&s&(lt<t0-125)&(d>t0+40)&(car[i1]==car[ib])&(cum[i]-cum[ib]>=3)&(cum[i]-cum[ib]<300)
            if ok.any():
                i,i1=i[ok],i1[ok];z,_,out=feat(i);go=np.hypot(p[i,1]/w-c[0],p[i,2]/w-c[1])-np.hypot(p[i1,1]/w-c[0],p[i1,2]/w-c[1]);B.append(np.column_stack([np.full(len(z),n+1),z,out,go*w,np.hypot(p[i1,1]-p[i,1],p[i1,2]-p[i,2]),later(d[ok],2),later(d[ok],3)]))
    return np.concatenate(A or [np.zeros((0,6))]),np.concatenate(B or [np.zeros((0,7))]),sw
def logit(X,y):
    X=np.column_stack([np.ones(len(X)),X]);b=np.zeros(X.shape[1])
    for _ in range(12):p=1/(1+np.exp(-X@b));b+=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-3*np.eye(len(b)),X.T@(y-p))
    return b
if __name__=='__main__':
    with Pool(4) as p:R=p.map(one,[(sys.argv[1],m,i) for m in MAP for i in range(4)],chunksize=1)
    A,B=[np.concatenate([r[i] for r in R]) for i in(0,1)];sw=np.concatenate([r[2] for r in R]);A=A[A[:,3]<=0]
    def f(a,n):z=np.minimum(a[:,1],.8);c=np.log2(np.maximum(a[:,2],1)+.2);return np.column_stack([z]+([c] if n<4 else [])+([z*c] if n==1 else []))
    print('LIVE: 단계 [기본, 다음 원 확률, 인원 2배, 첫 원만 확률×인원] 표본 | 채점용 경기에서 예상→실제 %')
    for n in range(1,8):
        a=A[A[:,0]==n];b=logit(f(a,n),a[:,4]);h=a[a[:,5]==0];c=logit(f(h,n),h[:,4]);t=a[a[:,5]==1];s=1/(1+np.exp(-(c[0]+f(t,n)@c[1:])));q=np.digitize(s,np.quantile(s,[.2,.4,.6,.8]));print(n,np.round(b,2).tolist(),len(a),' '.join(f'{100*s[q==i].mean():.0f}→{100*t[q==i,4].mean():.0f}' for i in range(5) if (q==i).any()))
    print('머물기 대 이동: 두 단계 / 세 단계 뒤까지 산 비율 %, 차이±오차');stay=B[:,4]<15;go=B[:,3]>60
    for ns in((1,),(2,3),(4,5,6),(7,)):
        for nm,s in [('원 밖 300m 넘게',B[:,2]>300),('원 밖 300m 이내',(B[:,2]>0)&(B[:,2]<=300))]+[(f'원 안, 다음 원 확률 {lo:.0%}~{hi:.0%}',(B[:,2]<=0)&(B[:,1]>=lo)&(B[:,1]<hi)) for lo,hi in((0,.15),(.15,.4),(.4,1.01))]:
            s=s&np.isin(B[:,0],ns);a,b=B[s&stay],B[s&go]
            if min(len(a),len(b))>=100:print(ns,nm,' / '.join(f'{100*(x:=a[:,k].mean()):.0f} 대 {100*(y:=b[:,k].mean()):.0f} ({100*(y-x):+.0f}±{100*np.sqrt(x*(1-x)/len(a)+y*(1-y)/len(b)):.0f})' for k in(5,6)),len(a),len(b))
    h,e=np.histogram(sw,np.arange(.8,7.01,.15));print(f'헤엄 속도: 가장 많은 구간 {e[h.argmax()]:.2f}~{e[h.argmax()+1]:.2f} m/s (표본 {len(sw)})')
