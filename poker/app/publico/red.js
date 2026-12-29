// Pedidos al servidor y avisos cortos en pantalla.
const aviso = document.getElementById('aviso');
let relojAviso;
export function avisar(texto) {
  aviso.textContent = texto;
  aviso.hidden = false;
  clearTimeout(relojAviso);
  relojAviso = setTimeout(() => { aviso.hidden = true; }, 3500);
}

export async function pedir(ruta, cuerpo) {
  let r;
  try {
    r = await fetch(ruta, cuerpo && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  } catch { throw Object.assign(new Error('Sin conexión. Intenta otra vez'), { estado: 0 }); }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(datos.error ?? 'Algo falló'), { estado: r.status });
  return datos;
}
/** Ejecuta algo que puede fallar y muestra el motivo. */
export async function intentar(fn) {
  try { return await fn(); } catch (error) { avisar(error.message); return null; }
}
/** Aviso que se queda hasta quitarlo. */
export function avisoFijo(texto) {
  clearTimeout(relojAviso);
  aviso.textContent = texto;
  aviso.hidden = false;
}
/** Quita el aviso; con `texto`, solo si es ese el que se ve. */
export function quitarAviso(texto = aviso.textContent) { if (aviso.textContent === texto) aviso.hidden = true; }
