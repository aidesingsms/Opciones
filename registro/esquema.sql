-- Registro de gatillos v2 · adaptado al motor de opciones.aidesing.com (SQLite)
PRAGMA journal_mode = WAL;

-- Un trade por cada activación del motor (ACTIVADO), con todo su contexto
CREATE TABLE IF NOT EXISTS gatillos (
  id             INTEGER PRIMARY KEY,
  clave          TEXT NOT NULL UNIQUE,   -- TICKER|LADO|hora de activación del motor
  ts             TEXT NOT NULL,          -- activación, hora ET
  ticker         TEXT NOT NULL,
  direccion      TEXT NOT NULL CHECK (direccion IN ('CALL','PUT')),
  modo           TEXT,                   -- RETESTEO / RUPTURA / ...
  ruta           TEXT,                   -- path del motor (p. ej. retesteo-bloqueo)
  conviccion     TEXT,                   -- ALTA / MEDIA / BAJA
  regimen        TEXT,                   -- GEX positivo / negativo
  squeeze        INTEGER,
  volx           REAL,
  espera         INTEGER,                -- barras de espera (wait)
  entrada        REAL NOT NULL,          -- fill real
  entrada_plan   REAL,
  stop           REAL,
  parcial        REAL,
  final          REAL,
  atr            REAL,
  bloqueo        TEXT,                   -- block / lastWhy del plan
  gex_viejo      INTEGER,                -- 1 si el plan avisaba "GEX de hace N min"
  fuentes        TEXT,                   -- JSON: de dónde sale cada nivel
  gex            TEXT,                   -- JSON gexSig: flip, muro CALL, muro PUT, OB
  contrato       TEXT,
  prima          REAL,
  prima_stop     REAL,
  modo_global    TEXT,                   -- MIXTO, etc.
  version_reglas TEXT,
  snapshot       TEXT,                   -- JSON crudo del trade al activarse
  -- Seguimiento
  estado         TEXT NOT NULL DEFAULT 'ABIERTO',  -- ABIERTO / CERRADO
  ts_parcial     TEXT,                   -- cuándo tocó el parcial
  best           REAL,                   -- mejor precio según el motor
  stop_actual    REAL,
  mfe_pct        REAL NOT NULL DEFAULT 0,
  mfe_r          REAL,
  mae_pct        REAL NOT NULL DEFAULT 0, -- solo si hay precio en vivo
  mae_r          REAL,
  ts_salida      TEXT,                   -- cuándo dejó de verse activo
  resultado      TEXT,                   -- el del motor (FALLIDA, ...) o SIN_LOG / FIN_DIA
  r_final        REAL,                   -- R oficial del motor
  mov_final_pct  REAL,
  motivo_cierre  TEXT,
  ts_cierre      TEXT
);
CREATE INDEX IF NOT EXISTS ix_gat_abiertos ON gatillos(estado, ticker, direccion);

-- Cada cambio de estado del motor (VIGILANDO → RETESTEO → ACTIVADO → PARCIAL ...)
CREATE TABLE IF NOT EXISTS transiciones (
  ts        TEXT NOT NULL,
  ticker    TEXT NOT NULL,
  direccion TEXT NOT NULL,
  de        TEXT,
  a         TEXT,
  modo      TEXT,
  ruta      TEXT,
  PRIMARY KEY (ts, ticker, direccion, a)
);

-- Último estado visto (sobrevive a reinicios del registro)
CREATE TABLE IF NOT EXISTS estado_actual (
  ticker    TEXT NOT NULL,
  direccion TEXT NOT NULL,
  estado    TEXT,
  ts        TEXT,
  PRIMARY KEY (ticker, direccion)
);

-- Copia del log del motor (cierres, fallidas, recuperaciones...)
CREATE TABLE IF NOT EXISTS log_motor (
  clave    TEXT PRIMARY KEY,
  ts_visto TEXT NOT NULL,
  t        TEXT,
  ticker   TEXT,
  txt      TEXT
);

-- Precio a 5/15/30/60 min (solo si el motor publica precios en vivo)
CREATE TABLE IF NOT EXISTS horizontes (
  gatillo_id INTEGER NOT NULL REFERENCES gatillos(id),
  minutos    INTEGER NOT NULL,
  ts         TEXT NOT NULL,
  precio     REAL NOT NULL,
  mov_pct    REAL NOT NULL,
  r          REAL,
  PRIMARY KEY (gatillo_id, minutos)
);

CREATE TABLE IF NOT EXISTS precios (
  ticker TEXT NOT NULL,
  ts     TEXT NOT NULL,
  precio REAL NOT NULL,
  PRIMARY KEY (ticker, ts)
);
