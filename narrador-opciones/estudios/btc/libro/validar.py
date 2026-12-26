import sys,random,math
sys.argv=['x','ml','0.05']
sys.path.insert(0,'/opt/opciones/narrador-opciones/estudios/btc/libro')
import escalera_y_desequilibrio as M
from statistics import NormalDist
Phi=NormalDist().cdf
random.seed(7)
print("== control: mercado justo simulado (BTC browniano, spread 1c); esperado ~0 a -1c por contrato")
for paso in (0.25,3):
    acc={m:[0,0,0] for m in("atraviesa","toca","primero_en_fila")}
    for _ in range(1500 if paso<1 else 4000):
        x=0;f=[];t=300.0;k=0
        while t>0:
            p=Phi(x/math.sqrt(t)); b=min(max(math.floor(p*100),1),98)/100
            f.append((t,b,b+0.01,b,b+0.01,0,"","d"))
            x+=random.gauss(0,math.sqrt(paso)); t-=paso
        g=x>0
        for m in acc:
            r=M.escalera(f,g,m); acc[m][0]+=r[0];acc[m][1]+=r[1];acc[m][2]+=1
    print("paso",paso,{m:(round(a[0]/a[2],3),round(a[0]/a[1],4)) for m,a in acc.items()})
L,liq=M.cargar('ml')
print("== spread y huecos reales"); 
for ven,dur in M.DUR.items():
    todas=[(f,liq[s]==1.0) for (v,s),f in L.items() if v==ven and liq.get(s) in(0.0,1.0)]
    est=[w for w in todas if M.util(w[0],dur)]
    ids={id(w[0]) for w in est}
    def laxa(f):
        s=[r[0] for r in f]; return s[0]>=dur*.8 and s[-1]<=90
    otras=[w for w in todas if id(w[0]) not in ids and laxa(w[0])]
    print(f"== {ven} muestra INDEPENDIENTE (con huecos): {len(otras)}")
    for m in("atraviesa","toca","primero_en_fila"):
        R=[(f[0][7],*M.escalera(f,g,m)) for f,g in otras]
        print("  ",m,M.stats([(r[0],r[1]) for r in R]),"por contrato %+.4f"%(sum(r[1] for r in R)/max(1,sum(r[2] for r in R))))
    for mo in M.MOMENTOS[ven]:
        sg=[]
        for f,g in otras:
            c=min(f,key=lambda x:abs(x[0]-mo))
            if abs(c[0]-mo)>15 or c[5] is None or abs(c[5])<.3: continue
            la="UP" if c[5]>0 else "DOWN"; p=M.compra(c,la)
            if p: sg.append((c[7],(g==(la=="UP"))-p[0]-p[1]))
        print("   deseq",mo,M.stats(sg))
    # calibracion: mid vs resultado, todas las ventanas
    for mo in M.MOMENTOS[ven]:
        cub={}
        for f,g in todas:
            c=min(f,key=lambda x:abs(x[0]-mo))
            if abs(c[0]-mo)>15 or None in(c[1],c[2]): continue
            mid=(c[1]+c[2])/2; fav=max(mid,1-mid); w=g==(mid>.5)
            k=min(int(fav*10),9); cub.setdefault(k,[]).append((fav,w))
        print("   calib",mo," ".join(f"{k/10:.1f}:{sum(a for a,_ in v)/len(v):.2f}->{sum(b for _,b in v)/len(v):.2f}(n{len(v)})" for k,v in sorted(cub.items())))
