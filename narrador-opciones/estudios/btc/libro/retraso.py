import sys
sys.argv=['x','ml','0.05']
sys.path.insert(0,'/opt/opciones/narrador-opciones/estudios/btc/libro')
import escalera_y_desequilibrio as M
L,liq=M.cargar('ml')
T=[(f,liq[s]==1.0) for (v,s),f in L.items() if v=="5m" and liq.get(s) in(0.0,1.0)]
print("ventanas 5m liquidadas",len(T))
for mo in (210,195,180,165,150):
    for ret in (0,6,15):
        sg=[]
        for f,g in T:
            c=min(f,key=lambda x:abs(x[0]-mo)); d=min(f,key=lambda x:abs(x[0]-(mo-ret)))
            if abs(c[0]-mo)>5 or abs(d[0]-(mo-ret))>5 or c[5] is None or abs(c[5])<.3: continue
            la="UP" if c[5]>0 else "DOWN"; p=M.compra(d,la)
            if p: sg.append((c[7],(g==(la=="UP"))-p[0]-p[1]))
        print(mo,"retraso",ret,M.stats(sg))
