# Poker entre amigos — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Una mesa privada de Texas Hold'em con fichas en `poker.aidesing.com`.

**Architecture:** Reglas puras (cartas, evaluador, mano) sin red ni reloj; `mesa.js` añade asientos, tiempos y pausa; `servidor.js` expone POST + SSE y sirve la página. El servidor es la única autoridad y cada jugador recibe solo su vista.

**Tech Stack:** Node 22 (ESM), `node:http`, `node:sqlite`, `node:crypto`, `node:test`; HTML/CSS/JS sin framework.

**Spec:** `docs/superpowers/specs/2026-12-27-poker-amigos-design.md`

## Global Constraints

- Todo en `/opt/opciones/poker/`; sin dependencias npm; textos en español.
- 2–9 jugadores; 1,000 fichas; ciegas 5/10; turno 30 s; pausa entre manos 5 s; fichas siempre enteras.
- Azar solo con `crypto.randomInt`. Ninguna carta ajena sale del servidor antes de mostrarse.
- SQL con parámetros; nombres y textos en la página con `textContent`.
- Contenedor: `cpus: "0.5"`, `mem_limit: 128m`, red externa `opciones_default`, sin puertos publicados ni claves.
- Commits por ruta (`git add -- poker/...`): el repo tiene cambios ajenos pendientes.
- Antes de editar `Caddyfile`: respaldo con fecha, diff y confirmación de Orlando. Nunca `docker compose down`.

## Review Focus

1. Doble toque en "Igualar" o toque tardío: cuenta una sola vez, nunca actúa en el turno siguiente (Tarea 4).
2. Teléfono bloqueado y desbloqueado: recupera su asiento, sus cartas y los segundos reales (Tareas 6 y 7).
3. Mismo jugador en dos pestañas: ambas ven lo mismo; cerrar una no lo desconecta (Tarea 6).
4. Subida inválida (decimal, negativa, texto, más que sus fichas): se rechaza y no cambia nada (Tareas 2 y 6).
5. Alguien se va a mitad de mano: se retira, lo apostado queda en el bote y la mano sigue (Tarea 4).

## Archivos

| Archivo (`poker/`) | Responsabilidad |
|---|---|
| `app/cartas.js`, `app/evaluador.js` | Mazo, barajado, comparar manos |
| `app/mano.js`, `app/botes.js` | Una mano: turnos, apuestas, botes, reparto |
| `app/mesa.js` | Asientos, botón, reloj, pausa, recompra, vista privada |
| `app/almacen.js`, `app/crear-anfitrion.js` | Cuentas, sesiones, noches |
| `app/servidor.js` | HTTP, SSE, permisos |
| `app/publico/{index.html,estilo.css,cliente.js}` | Página |
| `pruebas/*.test.js`, `docker-compose.yml` | Pruebas y despliegue |

---

### Task 1: Cartas y evaluador

**Files:** Create `poker/app/package.json` (`{"type":"module","private":true}`), `poker/app/cartas.js`, `poker/app/evaluador.js`; Test `poker/pruebas/evaluador.test.js`

**Interfaces — Produces:**
- Carta: texto `rango+palo`, rangos `23456789TJQKA`, palos `shdc` (`'As'`).
- `crearMazo(): string[]`, `barajar(mazo, entero = crypto.randomInt): string[]` (Fisher–Yates, copia nueva)
- `evaluar(cartas: string[] /*5–7*/): {valor: number[], nombre: string}`, `comparar(a, b): number` (positivo si gana `a`)

- [ ] **Step 1: Pruebas que fallan**

```js
const e = t => evaluar(t.split(' '));
test('orden de las manos', () => {
  const m = ['As Kd 9h 5c 3s','As Ad 9h 5c 3s','As Ad 9h 9c 3s','As Ad Ah 5c 3s','5s 6d 7h 8c 9s',
    'As Js 9s 5s 3s','As Ad Ah 5c 5s','As Ad Ah Ac 3s','5s 6s 7s 8s 9s'].map(e);
  for (let i = 1; i < m.length; i++) assert.ok(comparar(m[i], m[i-1]) > 0);
});
test('A-2-3-4-5 es la escalera más baja', () => assert.ok(comparar(e('As 2d 3h 4c 5s'), e('2d 3h 4c 5s 6d')) < 0));
test('desempata el acompañante', () => assert.ok(comparar(e('As Ad Kh 5c 3s'), e('Ah Ac Qh 5d 3d')) > 0));
test('dos tríos en 7 cartas = full', () => assert.equal(e('As Ad Ah Kc Ks Kd 2h').nombre, 'Full'));
test('la mesa manda: empate', () => assert.equal(comparar(e('Ts Js Qs Ks As 2d 3c'), e('Ts Js Qs Ks As 4d 5c')), 0));
test('barajar conserva 52 cartas', () => assert.equal(new Set(barajar(crearMazo())).size, 52));
```

- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA (módulo no existe)
- [ ] **Step 3:** Implementar; probar las combinaciones de 5 y quedarse con la mayor. Nombres: Carta alta, Pareja, Doble pareja, Trío, Escalera, Color, Full, Póker, Escalera de color.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — cartas y evaluador`

### Task 2: Una mano (turnos y apuestas)

**Files:** Create `poker/app/mano.js`; Test `poker/pruebas/mano.test.js`

**Interfaces — Produces:**
- `iniciarMano({jugadores:[{id,asiento,fichas}], boton /*asiento*/, ciegas:{chica,grande}, mazo}): Mano`
- `accionesLegales(mano, id): null | {pasar:boolean, igualar:number|null, subirMin:number|null, subirMax:number|null}` (`igualar` = fichas a poner; subidas = total de la ronda)
- `actuar(mano, id, {tipo:'retirarse'|'pasar'|'igualar'|'subir', hasta?}): Mano` (no muta; lanza `Error` si es inválida)
- `Mano`: `{fase:'preflop'|'flop'|'turn'|'river'|'fin', comunes, turno:id|null, apuestaActual, subidaMinima, jugadores:[{id,asiento,fichas,cartas,apostado,total,retirado,todoDentro}], resultado:null|Resultado}`

Reparto desde el inicio del mazo: una carta por vuelta empezando a la izquierda del botón, dos vueltas; se quema una antes de flop, turn y river.

- [ ] **Step 1: Pruebas que fallan** (ayudante `j(...fichas)` crea ids `A,B,C…` en asientos `0,1,2…`; botón en 0)
  - `dos jugadores`: el botón A pone 5 y actúa primero; B pone 10; tras el flop `turno === 'B'`.
  - `tres jugadores`: B=5, C=10, `turno === 'A'`.
  - `la ciega grande puede subir`: A y B igualan → `accionesLegales(m,'C')` da `pasar:true, subirMin:20`.
  - `subida mínima`: A sube a 30 → `subirMin === 50` para B.
  - `todo dentro corto no reabre`: A(1000) sube a 100, B(150) sube a 150, C(1000) tiene `subirMin === 240`; C iguala → A tiene `igualar:50, subirMin:null`.
  - `todo dentro por debajo del mínimo`: con 15 fichas ante 10, `subirMin === 15 && subirMax === 15`.
  - `ciega grande con 4 fichas`: `apuestaActual === 10`.
  - `todos dentro`: se reparten las 5 comunes y `fase === 'fin'`.
  - `inválidas`: `hasta` de `10.5`, `-20`, `'50'`, `NaN`, 5000 y actuar fuera de turno → `assert.throws`, y la mano queda `deepEqual` a la original.
- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA
- [ ] **Step 3:** Implementar. La ronda acaba cuando todos los activos con fichas actuaron desde la última subida completa e igualaron.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — turnos y apuestas`

### Task 3: Botes y reparto

**Files:** Create `poker/app/botes.js`; Modify `poker/app/mano.js`; Test `poker/pruebas/botes.test.js`

**Interfaces — Produces:**
- `calcularBotes(jugadores:[{id,total,retirado}]): {botes:[{monto, aspirantes:id[]}], devolver: null|{id,monto}}`
- `Resultado = {botes:[{monto, ganadores:id[], nombre:string|null}], mostradas:id[]}`; las fichas ganadas ya están sumadas en `jugadores`.

- [ ] **Step 1: Pruebas que fallan**
  - Totales 100/300/300 → botes `300 [A,B,C]` y `400 [B,C]`.
  - A apuesta 500 y B solo 200 → `devolver {A,300}`, bote 400.
  - Retirado con 50 y dos con 100 → un solo bote de 250 sin él.
  - Bote de 25 empatado entre dos → 13 y 12; la ficha sobrante va al primero a la izquierda del botón.
  - Todos se retiran → `mostradas` es `[]` y `nombre` es `null`.
  - `conservación`: 2,000 manos con 2–9 jugadores, fichas 1–1000 y acciones legales al azar → la suma de fichas no cambia, ninguna es negativa y toda mano termina en menos de 500 acciones.
- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA
- [ ] **Step 3:** Implementar y usarlo al llegar a `fin`; unir botes contiguos con los mismos aspirantes.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — botes y reparto`

### Task 4: La mesa

**Files:** Create `poker/app/mesa.js`; Test `poker/pruebas/mesa.test.js` (con `mock.timers`)

**Interfaces — Produces:** `class Mesa`
- `constructor({id, anfitrion, config:{fichas,chica,grande,recompras}, alCambiar, alGuardar, mazoNuevo?})`; `static restaurar(datos, opciones)`
- `pedirAsiento(id,nombre)`, `aprobar(por,id)`, `rechazar(por,id)`, `empezar(por)`, `pausar(por)`, `reanudar(por)`, `configurar(por,config)` (rige desde la próxima mano), `recomprar(id)`, `ausentar(id)`, `volver(id)`, `irse(id)`, `reaccionar(id,emoji)`, `cerrar(por): [{id,nombre,comprado,final,neto}]`
- `actuar(id, turnoId, accion)`: `turnoId` cambia en cada turno; si no coincide lanza `Error('Ese turno ya pasó')`
- `vista(id)`: estado visible; incluye `turnoId`, `segundosRestantes`, `legales` y solo las cartas propias o mostradas
- `datos()`: estado para guardar, con las fichas del inicio de la mano en curso

- [ ] **Step 1: Pruebas que fallan**
  - `privacidad`: con mazo fijo, `JSON.stringify(mesa.vista('A'))` no contiene ninguna carta de B ni del mazo; una persona sin asiento no ve ninguna.
  - `doble toque`: dos `actuar` con el mismo `turnoId` → el segundo lanza y las fichas no cambian.
  - `tiempo`: a los 30 s pasa si puede; si debe, se retira. Dos seguidos → `ausente`.
  - `pausa`: con 20 s restantes, pausar 5 min y reanudar → quedan 20 s; mientras, `actuar` lanza.
  - `irse a mitad de mano`: se retira, lo apostado sigue en el bote, el turno avanza y el asiento se libera al terminar.
  - `recompra`: con 0 fichas sube a 1000 y `comprado === 2000`; durante su mano o desactivada lanza.
  - `permisos`: aprobar, pausar, configurar y cerrar por alguien que no es anfitrión lanza; el décimo asiento lanza.
  - `siguiente mano`: empieza a los 5 s con el botón en el siguiente ocupado; con menos de 2 disponibles espera.
  - `restaurar(datos())` a mitad de mano → fichas del inicio de la mano, en pausa.
  - `cerrar`: anula la mano en curso y la suma de `neto` es 0.
- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA
- [ ] **Step 3:** Implementar. Quien se fue conserva su línea para la tabla final; al volver recupera sus fichas.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — mesa, reloj y vista privada`

### Task 5: Cuentas e historial

**Files:** Create `poker/app/almacen.js`, `poker/app/crear-anfitrion.js`; Test `poker/pruebas/almacen.test.js` (base `:memory:`)

**Interfaces — Produces:** `abrirAlmacen(ruta)` devuelve
- `entrar(nombre, pin, ahora=Date.now()): {id,nombre,esAnfitrion,token}` — nombre nuevo crea cuenta; lanza `'PIN incorrecto'` o `'Demasiados intentos'`
- `sesion(token): {id,nombre,esAnfitrion}|null`, `crearAnfitrion(nombre,pin)`
- `guardarMesa(datos)`, `mesaAbierta(): datos|null`, `cerrarNoche(mesaId, tabla, fecha)`, `noches(idJugador): [{fecha, tabla}]` (solo noches donde jugó)

- [ ] **Step 1: Pruebas que fallan:** el PIN y el token no aparecen en claro en la base; `Orlando` y ` orlando ` son la misma cuenta; al 5.º fallo se bloquea aun con el PIN correcto y se libera a los 15 min; PIN distinto de 6 dígitos y nombre fuera de 2–20 caracteres lanzan; una sesión vence a los 30 días; una mesa guardada se recupera idéntica; `noches` no muestra noches ajenas.
- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA
- [ ] **Step 3:** Implementar con `DatabaseSync`, scrypt con sal por cuenta, token de 32 bytes guardado como SHA-256. `crear-anfitrion.js` pide nombre y PIN por teclado, nunca por argumentos.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — cuentas e historial`

### Task 6: Servidor

**Files:** Create `poker/app/servidor.js`; Test `poker/pruebas/servidor.test.js`

**Interfaces — Produces:** `crearServidor({almacen, origen}): http.Server`. Variables: `PUERTO=8900`, `POKER_DB=/datos/poker.db`, `ORIGEN=https://poker.aidesing.com`.
- `POST /api/entrar {nombre,pin}` → cookie `poker` (HttpOnly, Secure, SameSite=Lax, 30 días)
- `POST /api/mesa {fichas,chica,grande,recompras}` → `{id}` de 12 caracteres al azar; `409` si ya hay una abierta
- `POST /api/mesa/:id/:orden` — cada método de `Mesa` de la Tarea 4; la identidad sale siempre de la cookie
- `GET /api/mesa/:id/eventos` — SSE: `vista` completa al conectar y tras cada cambio, latido cada 20 s
- `GET /api/noches`, `GET /salud`, `GET /` y `GET /m/:id` (página)

- [ ] **Step 1: Pruebas que fallan:** sin cookie → 401; `Origin` ajeno en POST → 403; cuerpo de más de 4 KB → 413; JSON roto o `hasta:"50"` → 400 sin cambiar la mesa; quien no es anfitrión crea mesa → 403; más de 20 entradas por minuto desde una IP → 429; dos conexiones del mismo jugador reciben la misma vista y cerrar una lo deja conectado; reconectar a mitad de mano devuelve sus mismas cartas; `/../almacen.js` → 404; error inesperado → 500 con texto genérico; los registros no contienen cartas ni PIN.
- [ ] **Step 2:** `node --test poker/pruebas/` → FALLA
- [ ] **Step 3:** Implementar. La IP se toma del último valor de `X-Forwarded-For` (lo pone Caddy). Archivos públicos por lista fija. Cabecera CSP `default-src 'self'`.
- [ ] **Step 4:** `node --test poker/pruebas/` → PASA
- [ ] **Step 5:** Commit `feat: poker — servidor`

### Task 7: Página

**Files:** Create `poker/app/publico/index.html`, `estilo.css`, `cliente.js`; Test `poker/pruebas/pagina.mjs` (Playwright)

Teléfono vertical primero:

```
  Ciegas 5/10          ⏸  ☰
      Ana 980    Luis 1,250
   Beto 700        Caro 1,070
        [K♠][7♥][2♦][ ][ ]
             Bote 120
   Tú 940    [A♠][K♦]   ⏱ 22
 [Retirarse] [Igualar 40] [Subir]
```

"Subir" abre un control con mínimo, ½ bote, bote, todo y monto escrito; "Todo" pide confirmar. Palos en cuatro colores. Pantallas: entrar, espera de aprobación, mesa, menú del anfitrión, tabla final, noches.

- [ ] **Step 1: Prueba que falla:** tres navegadores a 390×844 entran, el anfitrión aprueba, juegan una mano completa y se cierra la mesa; se comprueba que el HTML de A no contiene las cartas de B, que recargar conserva asiento y cartas, que los botones se desactivan al tocar, que un nombre `<b>x</b>` sale como texto y que a 390 y 1280 px no hay desplazamiento horizontal.
- [ ] **Step 2:** `node poker/pruebas/pagina.mjs` → FALLA
- [ ] **Step 3:** Implementar; reconectar al volver a primer plano (`visibilitychange`) y mostrar "Reconectando…".
- [ ] **Step 4:** `node poker/pruebas/pagina.mjs` → PASA; revisar capturas de teléfono y escritorio.
- [ ] **Step 5:** Commit `feat: poker — página`

### Task 8: Publicar

**Files:** Create `poker/docker-compose.yml`; Modify `Caddyfile`, `.gitignore` (solo si `poker/datos/` no está ya ignorado)

- [ ] **Step 1:** `bash ops/verificar.sh` y anotar el resultado previo.
- [ ] **Step 2:** Compose con `name: poker`, imagen `node:22-alpine`, `./app:/app:ro`, `./datos:/datos` y las restricciones globales. `cd poker && docker compose up -d`; comprobar `/salud` desde la red interna y la memoria con `docker stats --no-stream poker`.
- [ ] **Step 3:** Orlando crea el DNS; `getent hosts poker.aidesing.com` da la misma IP que `opciones.aidesing.com`.
- [ ] **Step 4:** Respaldo del `Caddyfile`, bloque nuevo igual al de `callput.aidesing.com` hacia `poker:8900` con `flush_interval -1`; mostrar diff y **esperar confirmación**.
- [ ] **Step 5:** Escribir sin cambiar el inodo, `caddy validate` y `caddy reload` dentro de `opciones-caddy-1`; comprobar que `opciones.` y `callput.` siguen respondiendo igual.
- [ ] **Step 6:** Orlando crea su cuenta con `docker exec -it poker node /app/crear-anfitrion.js`; partida de prueba con dos teléfonos.
- [ ] **Step 7:** `bash ops/verificar.sh` y commit por ruta `feat: poker — publicado`.
