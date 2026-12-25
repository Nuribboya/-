"""fetch.py 결과로 사람이 다닌 정도를 data/<map>.json 에 넣는다 (analyze.py 다음에 실행).
137x137 칸, 1바이트씩. e: 1분 15초~10분, m: 10~20분에 200m 안을 지난 한 판 평균 사람 수 = (b/32)^2
s: 250m 안에 내린 사람 중 t분 넘게 산 비율(%), 255 = 자료 부족. l: 그 표본 수 = (b/4)^2. 내린 뒤 4분 동안 15m도 안 움직인 사람(잠수)은 뺀다
p: 그 자리의 예상 생존 비율(%) x2. 150m 가우시안 평균을 붐빔 순위별 생존 비율 쪽으로 50명만큼 당긴 값
f: 비행기 경로에서 250m 멀어질 때마다의 인원 배수. k: 판 수, a: 맵 평균 생존 비율
z, sh, gap: 자기장 값(zones.py). 여기서는 그대로 둔다
사용: python3 crowd.py <fetch 폴더> <map> [시작 비율 끝 비율 출력 폴더]   (경기를 시간순으로 놓고 그 구간만 쓴다)"""
import sys,os,json,glob,base64
import numpy as np
from scipy import ndimage as N
from scipy.signal import fftconvolve
T0={'karakin':10}
HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));n=137
MAP={'erangel':('Baltic_Main',8160),'taego':('Tiger_Main',8160),'miramar':('Desert_Main',8160),'rondo':('Neon_Main',8160),'deston':('Kiki_Main',8160),'sanhok':('Savage_Main',4080),'karakin':('Summerland_Main',2040)}
def data(src,m):
    for f in sorted(glob.glob(f'{src}/b_{MAP[m][0]}_*.npz')):
        z=np.load(f);M=json.loads(str(z['meta']));p=z['p'];b=np.searchsorted(p[:,0],np.arange(len(M)+1))
        for i,x in enumerate(M):
            yield x,p[b[i]:b[i+1],1:]
def disc(r,w):
    q=r/(w/n);k=int(np.ceil(q));y,x=np.mgrid[-k:k+1,-k:k+1];return (x*x+y*y<=q*q).astype(float)
def near(p,w,a,c,D):
    """칸마다 200m 안을 지난 서로 다른 사람 수"""
    s=(p[:,3]>=a)&(p[:,3]<c);p=p[s];o=np.zeros((n,n));k=D.shape[0]//2;dy,dx=np.nonzero(D);dy-=k;dx-=k
    X=(p[:,1]*n//w).astype(int);Y=(p[:,2]*n//w).astype(int);u=np.unique(p[:,0].astype(np.int64)*10**6+(Y+50)*1000+X+50)
    if not len(u):return o
    who=u//10**6;Y=u//1000%1000-50;X=u%1000-50
    A=(who[:,None]*10**6+(Y[:,None]+dy+50)*1000+X[:,None]+dx+50).ravel();A=np.unique(A);Y=A//1000%1000-50;X=A%1000-50;ok=(X>=0)&(Y>=0)&(X<n)&(Y<n)
    return np.bincount(Y[ok]*n+X[ok],minlength=n*n).reshape(n,n).astype(float)
def landed(x,p):
    """잠수를 뺀 착지 (x, y, 사망 시각)"""
    q=p[np.argsort(p[:,0],kind='stable')];o=[]
    for i,X,Y,t,d in x['l']:
        a,b=np.searchsorted(q[:,0],[i,i+1]);z=q[a:b];z=z[(z[:,3]>t+20)&(z[:,3]<t+240)]
        if len(z) and np.hypot(z[:,1]-X,z[:,2]-Y).max()>=15:o.append((X,Y,d))
    return o
def main(folder,m,a=0.,b=1.,out=HERE+'/data'):
    w=MAP[m][1];km=w/1020;L=sorted(data(folder,m),key=lambda a:a[0]['at']);L=L[int(len(L)*a):int(len(L)*b)];k=len(L)
    D=disc(200,w);E=np.zeros((n,n));Q=np.zeros((n,n));l=[]
    for x,p in L:E+=near(p,w,75,600,D);Q+=near(p,w,600,1200,D);l+=landed(x,p)
    E/=k;Q/=k
    a=np.array(l,float);X=(a[:,0]*n//w).astype(int).clip(0,n-1);Y=(a[:,1]*n//w).astype(int).clip(0,n-1);tm=T0.get(m,15);ok=(a[:,2]<0)|(a[:,2]>tm*60);B=disc(250,w)
    T=np.round(fftconvolve(np.bincount(Y*n+X,minlength=n*n).reshape(n,n).astype(float),B,'same')).clip(0);A=np.round(fftconvolve(np.bincount((Y*n+X)[ok],minlength=n*n).reshape(n,n).astype(float),B,'same')).clip(0)
    s=np.where(T>=30,np.round(100*A/np.maximum(T,1)),255)
    src=json.load(open(f'{HERE}/data/{m}.json'));g=np.frombuffer(base64.b64decode(src['g']),np.uint8).reshape(273,273)&128;land=np.pad(g==0,((0,1),(0,1)),'edge').reshape(n,2,n,2).mean((1,3))>.5
    v=np.sort(E[land]);R=np.searchsorted(v,E)/len(v);b=(R[Y,X]*10).astype(int).clip(0,9);mu=ok.mean();cur=[(ok[b==i].sum()+200*mu)/((b==i).sum()+200) for i in range(10)];pr=np.interp(R,(np.arange(10)+.5)/10,cur)
    c=150/(w/n);q=int(np.ceil(3*c));gy,gx=np.mgrid[-q:q+1,-q:q+1];Gk=np.exp(-(gx**2+gy**2)/(2*c*c));gs=lambda u:fftconvolve(np.bincount((Y*n+X)[u],minlength=n*n).reshape(n,n).astype(float),Gk,'same').clip(0);PS=(gs(ok)+50*pr)/(gs(ok|~ok)+50)
    yy,xx=(np.mgrid[:n,:n]+.5)/n;nu=np.zeros(16);de=np.zeros(16);one=disc(1,w)
    for x,p in L[::max(1,k//400)]:
        j=np.array(x['j'],float)/w
        if len(j)<8:continue
        c=np.median(j,0);v=np.linalg.svd(j-c)[2][0];d=(abs((xx-c[0])*v[1]-(yy-c[1])*v[0])*km/.25).astype(int).clip(0,15);u=near(p,w,75,600,one);nu+=np.bincount(d.ravel(),u.ravel(),16);de+=np.bincount(d.ravel(),E.ravel(),16)
    f=nu/np.maximum(de,1e-9);f=np.where(de>de.sum()*.002,f,np.nan);f/=np.nanmax(f);last=.02
    for i in range(16):last=f[i]=last if np.isnan(f[i]) else max(.02,f[i])
    f=np.minimum.accumulate(f);b64=lambda z:base64.b64encode(np.round(z).clip(0,255).astype(np.uint8).tobytes()).decode()
    j={'n':src['n'],'g':src['g'],'e':b64(32*np.sqrt(E)),'m':b64(32*np.sqrt(Q)),'s':b64(s),'l':b64(4*np.sqrt(T)),'p':b64(200*PS),'t':tm,'f':[round(float(v),2) for v in f],'k':k,'a':round(100*ok.mean()),'d':[L[0][0]['at'][:10],L[-1][0]['at'][:10]]}|{q:src[q] for q in('z','sh','gap') if q in src}
    json.dump(j,open(f'{out}/{m}.json','w'));print(m,k,'판, 착지',len(l),'생존',j['a'],'% 경로배수',j['f'],j['d'],flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],*[float(v) if i<2 else v for i,v in enumerate(sys.argv[3:])])
