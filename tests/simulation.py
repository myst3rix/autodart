"""Kuenstliche Kamerabilder: Scheibe + 3D-Darts mit Perspektive, Rauschen, Belichtungsschwankung."""
import sys, math, random
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
import cv2, numpy as np
import autodart as A

W, H = 1280, 720
_n=[np.random.default_rng(i).normal(0,4,(H,W,3)) for i in range(5)]
NOISE=[(np.clip(k,0,99).astype(np.uint8),np.clip(-k,0,99).astype(np.uint8)) for k in _n]
def kamera(az, el, dist=900, f=1050):
    a, e = math.radians(az), math.radians(el)
    C = np.array([dist*math.sin(a)*math.cos(e), dist*math.sin(e), -dist*math.cos(a)*math.cos(e)])
    z = -C/np.linalg.norm(C); x = np.cross([0,1,0], z); x /= np.linalg.norm(x); y = np.cross(z, x)
    R = np.array([x, y, z]); K = np.array([[f,0,W/2],[0,f,H/2],[0,0,1]])
    return K, R, -R@C
def proj(cam, P):
    K, R, t = cam; q = (K@(R@np.atleast_2d(P).T + t[:,None])).T
    return q[:,:2]/q[:,2:]
def szene(cam, darts, rng, gain=1.0, versatz=(0,0)):
    S=2; img = np.full((H*S, W*S, 3), (95,105,110), np.uint8)
    def poly(pts, col): cv2.fillPoly(img, [np.int32(proj(cam, [(x,y,0) for x,y in pts])*S)], col, cv2.LINE_AA)
    poly([A.polar(a,225) for a in range(0,360,4)], (18,18,18))
    for i in range(20):
        dk=i%2==0
        for r0,r1,c in [(107,162,0),(162,170,1),(15.9,99,0),(99,107,1)]:
            col = ((45,40,190) if dk else (70,120,35)) if c else ((28,26,26) if dk else (175,215,228))
            g=[i*18-9+k*3 for k in range(7)]
            poly([A.polar(a,r0) for a in g]+[A.polar(a,r1) for a in g[::-1]], col)
    poly([A.polar(a,15.9) for a in range(0,360,10)], (70,120,35)); poly([A.polar(a,6.35) for a in range(0,360,20)], (45,40,190))
    for d in darts:
        tip=np.array([d['x'],d['y'],0.]); u=d['u']
        def P(s): return proj(cam, tip+u*s)[0]*S
        def ln(a,b,col,w): cv2.line(img, tuple(np.int32(P(a))), tuple(np.int32(P(b))), col, max(1,round(w*S)), cv2.LINE_AA)
        # weicher Schatten
        sh=img.copy(); e=tip+u*110; cv2.line(sh, tuple(np.int32(P(0))), tuple(np.int32(proj(cam,(e[0]+25,e[1]+60,0))[0]*S)), (0,0,0), 8*S)
        img[:]=cv2.addWeighted(sh,.12,img,.88,0)
        ln(0,32,(150,150,155),2.2); ln(32,82,(110,115,120),7); ln(82,115,d['farbe'],4)
        n=np.cross(u,[0,0,1.]) if abs(u[2])<.99 else np.array([1.,0,0]); n/=np.linalg.norm(n); m=np.cross(u,n)
        for k in (n,m):
            q=[tip+u*112, tip+u*122+k*19, tip+u*148+k*19, tip+u*152, tip+u*148-k*19, tip+u*122-k*19]
            cv2.fillPoly(img,[np.int32(proj(cam,q)*S)], d['farbe'], cv2.LINE_AA)
    img=cv2.convertScaleAbs(cv2.resize(img,(W,H),interpolation=cv2.INTER_AREA),alpha=gain)
    if any(versatz): img=cv2.warpAffine(img,np.float32([[1,0,versatz[0]],[0,1,versatz[1]]]),(W,H),borderMode=cv2.BORDER_REPLICATE)
    n1,n2=NOISE[rng.integers(len(NOISE))]; img=cv2.subtract(cv2.add(img,n1),n2)
    return cv2.imencode('.jpg',img,[1,85])[1].tobytes()
def hand(jpg, finger):
    """Hand mit ausgestrecktem Finger vor dem Bild, der Arm kommt von rechts unten. finger: Bildpunkt der Fingerspitze"""
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    f = np.array(finger); v = np.array([W + 60, H + 40]) - f; v = v / np.linalg.norm(v)
    for a, b, dick in ((0, 90, 22), (80, 190, 95), (180, 1500, 75)):
        cv2.line(img, *(tuple(int(k) for k in f + v * (s + dick / 2)) for s in (a, b)), (120, 150, 205), dick, cv2.LINE_AA)
    return cv2.imencode('.jpg', img, [1, 85])[1].tobytes()
def flight(cam, d):
    """Bildpunkt am hinteren Ende des Darts: hier fasst man ihn an"""
    return proj(cam, np.array([d['x'], d['y'], 0.]) + d['u']*120)[0]
def dart(rd):
    r=175*math.sqrt(rd.random()); w=rd.random()*360; x,y=A.polar(w,r)
    u=np.array([math.tan(math.radians(rd.gauss(0,5))), math.tan(math.radians(rd.gauss(-3,7))), -1.]); u/=np.linalg.norm(u)
    return dict(x=x,y=y,u=u,farbe=rd.choice([(40,40,220),(230,230,230),(200,90,30),(35,35,35),(40,200,240)]))
if __name__=='__main__':
    ARG=[tuple(map(int,sys.argv[1:3]))] if len(sys.argv)>2 else [(35,0)]
    wackeln=float(sys.argv[4]) if len(sys.argv)>4 else 0      # Kamera verrutscht je Wurf um so viele Pixel
    for az,el in ARG:
        rd=random.Random(1); rng=np.random.default_rng(1); cam=kamera(az,el)
        e=A.Erkennung(); uhr=0.0; px=0.8/W
        pts=[(proj(cam,(*A.polar(a,170),0))[0]/[W,H]+[rd.gauss(0,px),rd.gauss(0,px)]).tolist() for a in A.KALIB_WINKEL]
        e.kalibrieren(pts,W,H)
        ok=n=erk=zieh=falsch=0; fehl=[]
        for runde in range(20):
            ds=[]; ev=[]
            def lauf(k=5):
                global uhr
                out=[]; v=rd.gauss(0,wackeln),rd.gauss(0,wackeln)
                for _ in range(k):
                    uhr+=.15; r=e.bild(szene(cam,ds,rng,1+rd.gauss(0,.01),v),uhr)
                    if r: out.append(r)
                return out
            if lauf(): falsch+=1
            for _ in range(3):
                d=dart(rd); ds.append(d); n+=1; r=lauf()
                if len(r)==1 and r[0][0]=='wurf':
                    erk+=1; w=r[0][1]; z=math.hypot(w["x"]-d["x"],w["y"]-d["y"]); z>8 and print("  weit",runde,len(ds),round(z),d["farbe"]); fehl.append(math.hypot(w['x']-d['x'],w['y']-d['y'])); ok+=w['name']==A.werten(d['x'],d['y'])['name']
            e.ziehen_abwarten()
            ds.pop(0); falsch+=len(lauf()); ds.clear(); zieh+=lauf()==[('gezogen',)]
        print(f"az{az:4} el{el:4}: erkannt {erk}/{n} Feld richtig {ok}/{n} Fehler median {np.median(fehl):.1f}mm p90 {np.percentile(fehl,90):.1f} gezogen {zieh}/20 falsche {falsch} fuss {e.fuss.round()}")
        if len(sys.argv)>3 and ok/n*100<float(sys.argv[3]): sys.exit(f"Nur {ok/n:.0%} der Felder richtig, mindestens {sys.argv[3]} % verlangt")
