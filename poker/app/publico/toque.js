const DOBLE_TOQUE_MS = 600;
const DOBLE_TOQUE_PX = 60;

// Doble toque: el botón puede cambiar bajo el dedo, así que el segundo toque en el mismo punto no cuenta.
let ultimoToque = { x: -1e4, y: -1e4, cuando: -1e4 };
addEventListener('click', e => {
  const tocado = e.target.closest?.('button');
  if (!tocado || tocado.matches('.ficha, .atajo')) return; // poner fichas rápido es lo normal
  const cerca = Math.hypot(e.clientX - ultimoToque.x, e.clientY - ultimoToque.y) < DOBLE_TOQUE_PX;
  if (cerca && e.timeStamp - ultimoToque.cuando < DOBLE_TOQUE_MS) {
    e.preventDefault();
    e.stopImmediatePropagation();
    return;
  }
  ultimoToque = { x: e.clientX, y: e.clientY, cuando: e.timeStamp };
}, true);
