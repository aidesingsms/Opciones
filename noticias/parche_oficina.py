#!/usr/bin/env python3
"""Agrega el escritorio 📰 Noticias a la oficina del VPS y el acceso /oficina/noticias/.
Uso: python3 parche_oficina.py /opt/opciones/oficina
Cada cambio busca un texto exacto; si alguno no aparece, no escribe nada (deja los archivos como están)."""
import os, sys

D = sys.argv[1]
MARCA = "/* noticias-agente v1 */"

SERV = [
    # proxy de solo lectura hacia el servicio noticias (GET), detrás del mismo login de /oficina
    ('''    def do_GET(self):  # noqa: N802
        ruta = self.path.split("?")[0]
''',
     '''    def do_GET(self):  # noqa: N802
        ruta = self.path.split("?")[0]
        if ruta == "/oficina/noticias" or ruta.startswith("/oficina/noticias/"):  # noticias-agente v1
            return self._noticias()
'''),
    ('''    def _json(self, codigo, d):''',
     '''    def _noticias(self):
        """Pasa la página y la API del agente de noticias (servicio 'noticias', solo lectura)."""
        if self.path.split("?")[0] == "/oficina/noticias":
            self.send_response(302)
            self.send_header("Location", "/oficina/noticias/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        url = os.environ.get("NOTICIAS_URL", "http://noticias:8200") + self.path
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return self._enviar(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            return self._enviar(e.code, e.read(), "application/json")
        except Exception as ex:  # noqa: BLE001
            return self._enviar(502, json.dumps({"error": f"Agente de noticias sin respuesta: {ex}"}).encode(),
                                "application/json")

    def _json(self, codigo, d):'''),
    ('import urllib.request\n', 'import urllib.request\nimport urllib.error\n'),
]

IDX = [
    # 1. el agente en la sala (fila de arriba, entre Precios y el Motor)
    (" {id:'jefe',name:'Mensajero',",
     " {id:'noticias',name:'Noticias',svc:'noticias · webull + haiku',c:'#ffb547',x:8.2,y:4.2,d:1,role:'Lee titulares de Webull (Fed, petróleo, aranceles, guerra, compras grandes) y el calendario macro; Haiku juzga el impacto y deja el sesgo por ticker para el motor. Solo contexto.'},\n"
     " {id:'jefe',name:'Mensajero',"),
    # 2. lugar en la reunión de cierre
    ("SPOTS=[[9.2,2.4],[10.4,2.7],[11.6,2.4],[12.8,2.7],[14,2.4],[15.2,2.7]];",
     "SPOTS=[[9.2,2.4],[10.4,2.7],[11.6,2.4],[12.8,2.7],[14,2.4],[15.2,2.7],[16.4,2.4]];"),
    # 3. su pantalla: líneas que corren como un teletipo
    ("else if(a.id==='registro'){", "else if(a.id==='registro'||a.id==='noticias'){"),
    # 4. siguiente paso / encontró / pantalla del panel de detalle
    ("    case'jefe':return'Mandar la próxima señal a Telegram y avisar parcial y cierre.';",
     "    case'jefe':return'Mandar la próxima señal a Telegram y avisar parcial y cierre.';\n"
     "    case'noticias':{const c=NW&&NW.contexto,ev=c&&c.eventos_proximos&&c.eventos_proximos[0];return c&&c.evento_en_30min?`Vigilar el dato de las ${hhmm(ev.ts)}: ${ev.nombre}`:'Leer titulares cada 2 min y avisar si el impacto llega a 70.'}"),
    ("    case'registro':{const g=(D&&D.gatillos||[])[0];return g?",
     "    case'noticias':{const n=NW&&NW.ultimas&&NW.ultimas[0];return n?`${hhmm(n.ts_pub||n.ts_visto)} [${n.impacto}] ${n.titulo_es||n.titulo}`:'Sin titulares todavía.'}\n"
     "    case'registro':{const g=(D&&D.gatillos||[])[0];return g?"),
    ("    case'registro':return{t:'R de los gatillos de hoy',canvas:'registro'};",
     "    case'registro':return{t:'R de los gatillos de hoy',canvas:'registro'};\n"
     "    case'noticias':{const L=(NW&&NW.ultimas||[]).slice(0,5),c=NW&&NW.contexto,S=c?['SPY','QQQ','TSLA','NVDA'].map(t=>{const v=c.por_ticker[t];return v?`${t} <span style=\"color:${v.score>=25?'var(--call)':v.score<=-25?'var(--put)':'inherit'}\">${v.score>0?'+':''}${v.score}</span>`:''}).join(' · '):'';"
     "return{t:'Titulares y sesgo por ticker',html:`<div style=\"font:12px var(--mono);margin:2px 0 6px\">${S}</div>`+(L.length?`<ul class=\"mini\">${L.map(n=>`<li>${hhmm(n.ts_pub||n.ts_visto)} <b>[${n.impacto}]</b> <span class=\"${esc(n.sesgo)}\">${esc(n.sesgo)}</span> ${esc((n.titulo_es||n.titulo).slice(0,90))}</li>`).join('')}</ul>`:'<p class=\"mini\">Sin titulares todavía.</p>')+'<p class=\"mini\"><a href=\"/oficina/noticias/\" style=\"color:var(--cyan)\">Abrir el panel de noticias →</a></p>'}}"),
    # 5. leer el agente en cada ronda
    ("    D=await r.json();RONDA++;update(D);",
     "    D=await r.json();RONDA++;update(D);pollNoticias();"),
    ("function motorAge(){",
     MARCA + "\nlet NW=null,NW_VISTAS=new Set(),NW_PRIMERA=true;\n"
     "async function pollNoticias(){const a=A.noticias;if(!a)return;\n"
     "  try{const r=await fetch('/oficina/noticias/api/estado',{cache:'no-store',credentials:'same-origin'});if(!(r.headers.get('content-type')||'').includes('json'))throw 0;NW=await r.json()}\n"
     "  catch(e){NW=null;setState(a,'alert','Sin respuesta del agente de noticias');return}\n"
     "  const ult=NW.ultimo_ciclo?(Date.now()-new Date(NW.ultimo_ciclo))/1000:null,c=NW.contexto;\n"
     "  if(ult!=null&&ult>(NW.en_sesion?400:1500)){setState(a,'alert',`Sin leer noticias hace ${Math.round(ult/60)} min`);return}\n"
     "  const al=NW.ultima_alta,reciente=al&&(Date.now()-new Date(al.ts_visto))<10*60000;\n"
     "  setState(a,NW.trabajando?'work':reciente?'alert':'idle',`Hoy ${NW.hoy.noticias} titulares · ${NW.hoy.altas} de alto impacto${c&&c.evento_en_30min?' · ⏰ '+c.evento_cerca:''}`);\n"
     "  for(const n of (NW.ultimas||[]).slice().reverse()){if(NW_VISTAS.has(n.id))continue;NW_VISTAS.add(n.id);if(NW_PRIMERA)continue;\n"
     "    if(n.impacto>=50){const af=JSON.parse(n.afecta||'[]').join(', ');say(a,`[${n.impacto}] ${(n.titulo_es||n.titulo).slice(0,70)}`,n.sesgo==='CALL'?'call':n.sesgo==='PUT'?'put':'warn',n.impacto>=70?9000:5000);\n"
     "      log(a,`${n.sesgo} ${af} · ${(n.titulo_es||n.titulo).slice(0,60)} (impacto ${n.impacto})`,hhmm(n.ts_pub||n.ts_visto));\n"
     "      if(n.impacto>=70&&here(a)&&!busy)lock(async()=>{await goTo(a,A.motor);say(a,'📨 Contexto al motor: '+n.sesgo,n.sesgo==='CALL'?'call':n.sesgo==='PUT'?'put':'',3500);await sleep(2000);await goHome(a)})}}\n"
     "  NW_PRIMERA=false;\n"
     "}\n"
     "function motorAge(){"),
]


def aplicar(ruta, cambios, marca_ya):
    s = open(ruta, encoding="utf-8").read()
    if marca_ya in s:
        print(f"  {os.path.basename(ruta)}: ya tenía el parche, sin cambios")
        return None
    for viejo, nuevo in cambios:
        n = s.count(viejo)
        if n != 1:
            raise SystemExit(f"ERROR: en {os.path.basename(ruta)} el texto de referencia aparece {n} veces:\n  {viejo[:90]!r}\n"
                             "No se cambió nada.")
        s = s.replace(viejo, nuevo)
    return s


serv = os.path.join(D, "servidor.py")
idx = os.path.join(D, "index.html")
s1 = aplicar(serv, SERV, "noticias-agente v1")
s2 = aplicar(idx, IDX, MARCA)
for ruta, s in ((serv, s1), (idx, s2)):
    if s is not None:
        tmp = ruta + ".nuevo"
        open(tmp, "w", encoding="utf-8").write(s)
        os.replace(tmp, ruta)
        print(f"  {os.path.basename(ruta)}: escritorio de Noticias agregado")
