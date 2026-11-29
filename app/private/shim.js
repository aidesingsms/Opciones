// Gives the panel the same `window.claude` interface it had inside Claude, backed by this server:
//   use('mcp')    -> callTool / watchTool through /api/tool (Webull data via the server)
//   use('sample') -> Claude review through /api/claude (admin only; null for read-only users)
//   use('db'), use('user') -> the shared trade journal through /api/db (writes: admin only)
(function () {
  const mkErr = (o) => { const e = new Error((o && o.message) || 'Error'); e.code = (o && o.code) || 'error'; return e; };
  async function req(method, url, body) {
    const r = await fetch(url, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined, credentials: 'same-origin' });
    if (r.status === 401) { location.href = '/login'; throw mkErr({ code: 'no_session', message: 'Sesión vencida' }); }
    let j = null; try { j = await r.json(); } catch (e) {}
    if (!r.ok || (j && j.error)) throw mkErr((j && j.error) || { code: 'http_' + r.status, message: 'Error del servidor (' + r.status + ')' });
    return j;
  }
  const me = req('GET', '/api/yo').catch(() => null);
  // The server's 24/7 engine opens the panel as user "motor" with ?motor=1: it computes and publishes; screens follow it.
  window.__MOTOR = new URLSearchParams(location.search).get('motor') === '1';

  const mcp = {
    async callTool(server, tool, args) {
      const j = await req('POST', '/api/tool', { server, tool, args: args || {} });
      return { payload: j.data, cache: { storedAt: j.at } };
    },
    watchTool(server, tool, args, cb, opts) {
      let stop = false, timer = null;
      const ms = (opts && opts.refetchInterval) || 30000;
      const run = async () => {
        if (stop) return;
        try { const res = await mcp.callTool(server, tool, args); if (!stop) cb({ type: 'result', result: res }); }
        catch (e) { if (!stop) cb({ type: 'error', error: e }); }
        if (!stop) timer = setTimeout(run, ms);
      };
      run();
      return () => { stop = true; clearTimeout(timer); };
    },
  };

  const sample = { json: async (prompt) => (await req('POST', '/api/claude', { prompt })).data };

  // Minimal document store with the calls the journal uses.
  const snapDoc = (id, data) => ({ id, exists: data != null, data: () => data });
  function collection() {
    const where = (field, op, value) => {
      const q = { field, op, value };
      const get = async () => ({ docs: (await req('POST', '/api/db/query', q)).docs.map((d) => snapDoc(d.id, d.data)), metadata: { fromCache: false } });
      return {
        get,
        onSnapshot(cb, errCb) {
          let stop = false, timer = null;
          const run = async () => { if (stop) return; try { cb(await get()); } catch (e) { if (errCb) errCb(e); } if (!stop) timer = setTimeout(run, 15000); };
          run(); return () => { stop = true; clearTimeout(timer); };
        },
      };
    };
    return {
      doc: (id) => ({
        get: async () => { const j = await req('GET', '/api/db/doc/' + encodeURIComponent(id)); return snapDoc(id, j.data); },
        set: (data) => req('PUT', '/api/db/doc/' + encodeURIComponent(id), data),
        delete: () => req('DELETE', '/api/db/doc/' + encodeURIComponent(id)),
      }),
      where,
    };
  }

  window.claude = {
    async use(cap) {
      if (cap === 'mcp') return mcp;
      if (cap === 'sample') { const u = await me; return u && u.role === 'admin' && u.claude ? sample : null; } // no key on the server: review UI stays hidden
      if (cap === 'db') return { collection };
      if (cap === 'user') return { id: async () => 'principal' };
      return null;
    },
  };

  // Small session bar: who is signed in + log out.
  document.addEventListener('DOMContentLoaded', async () => {
    const u = await me; if (!u) return;
    const bar = document.createElement('form');
    bar.method = 'post'; bar.action = '/salir';
    bar.style.cssText = 'position:fixed;right:10px;bottom:10px;z-index:50;display:flex;gap:8px;align-items:center;padding:6px 10px;border-radius:8px;font:12px system-ui;background:rgb(21 28 38 / .92);color:#8b97a8;border:1px solid #253041';
    const who = document.createElement('span'); who.textContent = u.username + (u.role === 'admin' ? ' · admin' : ' · solo lectura');
    const b = document.createElement('button'); b.type = 'submit'; b.textContent = 'Salir';
    b.style.cssText = 'padding:3px 10px;border-radius:6px;border:1px solid #253041;background:transparent;color:#e6ebf2;cursor:pointer';
    bar.append(who, b); document.body.append(bar);
  });
})();
