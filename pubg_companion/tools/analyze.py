"""PUBG 공식 지도(api-assets, No_Text)에서 엄폐/건물/길/물을 30m급 칸으로 뽑는다.
사용: maps/<Name>_No_Text.png 가 있는 폴더에서 python3 analyze.py <출력 폴더> [미리보기.jpg]
필요: numpy scipy pillow"""
import numpy as np, sys, json, base64, os
from PIL import Image, ImageDraw
from scipy import ndimage as N
MAPS='Erangel Miramar Taego Rondo Sanhok Deston Karakin'.split()
# 플레이 가능 구역 밖(%, 손으로 지정)
OUT={'Miramar':[[(0,0),(100,0),(100,41),(94,41),(90,30),(94,18),(93,8),(85,5),(60,4.5),(36,6),(14,9),(10,14),(5,18),(4.5,40),(9,48),(10,66),(12,72),(9,78),(0,87)]],
'Taego':[[(0,66),(8,68),(20,75),(24,86),(40,90),(60,96),(80,100),(0,100)],[(93,0),(89,10),(91,16),(94,22),(95.5,30),(95,36),(92.5,42),(94,46),(91,52),(88,57),(87,64),(85,68),(84.5,78),(82,88),(80,95),(78,100),(100,100),(100,0)]],
'Rondo':[[(0,0),(100,0),(100,3),(94,2),(60,2.5),(40,2),(20,2),(8,4.5),(3,10),(2,18),(2.5,35),(2,50),(3,65),(2.5,75),(5,80),(3.5,94),(10,95.5),(25,97),(40,97.5),(60,98),(78,97),(88,98),(88,100),(0,100)],[(100,0),(97,3),(98,20),(98,40),(97,48),(99,60),(99.5,78),(100,78)]],
'Deston':[[(0,0),(65,0),(63,7),(55,6),(50,2.5),(35,1),(14,3),(13,12),(9,20),(6,30),(5.5,40),(3,45),(3,52),(5.5,55),(6,70),(9,78),(9,82),(9,100),(0,100)],[(64,0),(76,0),(70,3),(65,2.5),(64,7)]]}
def run(m):
    a=np.asarray(Image.open(f'maps/{m}_No_Text.png').convert('RGB')).astype(float)
    R,G,B=a[...,0],a[...,1],a[...,2];L=a.mean(2);S=819
    sm=np.stack([N.gaussian_filter(a[...,i],1.5) for i in range(3)],2);r,g,b=sm[...,0],sm[...,1],sm[...,2]
    water=(b>r*1.35+4)&(b>g*0.82)
    if m=='Karakin': water=(b>r*1.02)&(g>r)
    if m=='Sanhok': water=(b>r*1.15)&(b>g*0.8)
    water=N.binary_opening(water,iterations=1);lab,n=N.label(water)
    sz=N.sum(water,lab,range(1,n+1));water=np.isin(lab,1+np.where(sz>120)[0])
    if m=='Sanhok': water|=(N.gaussian_filter(L,3)>78)&(g>r*1.04)&(N.generic_gradient_magnitude(L,N.sobel)<60)
    land,n=N.label(~water);sz=N.sum(~water,land,range(1,n+1));water|=~np.isin(land,1+np.where(sz>400)[0])
    out=Image.new('1',(S,S));d=ImageDraw.Draw(out)
    for p in OUT.get(m,[]): d.polygon([(x*8.19,y*8.19) for x,y in p],fill=1)
    out=np.asarray(out);bad=water|out
    bg=N.median_filter(L,15);br=(L-bg>50)&(L>125)&~bad
    # 길: 가늘고 긴 연결 덩어리, 건물: 작은 덩어리
    lab,n=N.label(br,np.ones((3,3)));road=np.zeros_like(br);bld=np.zeros_like(br)
    for i,sl in enumerate(N.find_objects(lab)):
        mk=lab[sl]==i+1;h,w=mk.shape;c=mk.sum()
        warm=(R[sl][mk]-B[sl][mk]).mean()
        if max(h,w)>22 and c/(h*w)<.45: road[sl]|=mk
        elif 2<=c and max(h,w)/min(h,w)<3.2 and c/(h*w)>.35: bld[sl]|=mk
    return a,L,bad,water,road,bld,(r,g,b)

def main(out):
    ims=[]
    for m in MAPS:
        a,L,bad,water,road,bld,(r,g,b)=run(m)
        ok=~bad|road
        lab,n=N.label(ok,np.ones((3,3)));sz=N.sum(ok,lab,range(1,n+1));ok=np.isin(lab,1+np.where(sz>.02*ok.sum())[0])
        # 엄폐: 건물, 길, 물가를 뺀 주변 밝기 변화량 (바위, 나무, 굴곡이 많을수록 큼)
        w=(~(bad|N.binary_dilation(road|bld,iterations=2)|N.binary_dilation(bad,iterations=3))).astype(float)
        hp=(L-N.gaussian_filter(L,4))**2;k=1.8
        t=np.sqrt(N.gaussian_filter(hp*w,k)/np.maximum(N.gaussian_filter(w,k),.05))
        lum=N.gaussian_filter(L,6);t=t/(lum+25)
        n=273;c=lambda z:z.reshape(n,3,n,3)
        okc=c(ok).mean((1,3))>.5;tc=c(t).mean((1,3));wc=c(w).mean((1,3))
        q=np.zeros((n,n));v=tc[okc];q[okc]=np.searchsorted(np.sort(v),v)/len(v);q[wc<.2]*=.4
        cov=np.clip((q*8).astype(int),0,7)
        green=(c(g).mean((1,3))>c(r).mean((1,3))*1.0)
        bc=c(bld).sum((1,3));bl=np.where(bc==0,0,np.where(bc<3,1,np.where(bc<6,2,3)))
        rd=c(road).any((1,3))
        x=(cov|green*8|(bl<<4)|rd*64|(~okc)*128).astype(np.uint8)
        json.dump({"n":n,"g":base64.b64encode(x.tobytes()).decode()},open(f"{out}/{m.lower()}.json","w"))
        v=np.stack([bl*85,cov*36,green*120],2);v[~okc]=[0,0,60];ims.append(Image.fromarray(v.astype("uint8")).resize((546,546)))
        print(m,"land",round(okc.mean(),2),"bld",round((bl>0).mean(),3),"green",round(green[okc].mean(),2))
    return ims
if __name__=="__main__":
    ims=main(sys.argv[1])
    if len(sys.argv)>2:
        W=Image.new("RGB",(546*4,1092))
        for i,x in enumerate(ims): W.paste(x,(i%4*546,i//4*546))
        W.save(sys.argv[2],quality=85)
