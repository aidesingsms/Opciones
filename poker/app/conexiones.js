// Pestañas abiertas (SSE): a quién se le escribe y cuándo se corta a quien no lee.
export function crearConexiones({ maxPorUsuario, maxPendiente }) {
  const abiertas = new Set();

  function escribir(c, texto) {
    if (c.res.destroyed) { abiertas.delete(c); return; }
    c.res.write(texto);
    if (c.res.writableLength > maxPendiente) { abiertas.delete(c); c.res.destroy(); }
  }
  /** Deja de escribirle antes de cerrar: end() puede tardar si nadie lee. */
  function despedir(c, texto = '') {
    abiertas.delete(c);
    c.res.end(texto);
  }

  return {
    agregar(res, usuarioId, mesaId) {
      const mias = [...abiertas].filter(c => c.usuarioId === usuarioId);
      if (mias.length >= maxPorUsuario) despedir(mias[0], 'event: reemplazada\ndata: {}\n\n');
      const c = { res, usuarioId, mesaId };
      res.on('close', () => abiertas.delete(c));
      res.on('error', () => abiertas.delete(c)); // cortes de red: el teléfono se reconecta solo
      abiertas.add(c);
      return c;
    },
    mandar(c, datos) { escribir(c, `data: ${JSON.stringify(datos)}\n\n`); },
    difundir(mesaId, vistaPara) {
      for (const c of abiertas) if (c.mesaId === mesaId) this.mandar(c, vistaPara(c.usuarioId));
    },
    latir() { for (const c of abiertas) escribir(c, 'event: latido\ndata: {}\n\n'); },
    cerrarTodas() { for (const c of abiertas) despedir(c); },
  };
}
