// "Revisar con Claude": the panel's review prompt goes to the Anthropic API with your key; the answer must be JSON.
const KEY = process.env.ANTHROPIC_API_KEY || '';
const MODEL = process.env.ANTHROPIC_MODEL || 'claude-sonnet-5-5';

export const claudeReady = () => !!KEY;

export async function reviewJson(prompt) {
  if (!KEY) { const e = new Error('Falta ANTHROPIC_API_KEY en .env'); e.code = 'sampling_disabled'; throw e; }
  const r = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: { 'x-api-key': KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
    body: JSON.stringify({
      model: MODEL, max_tokens: 2500,
      system: 'Responde únicamente con JSON válido, sin texto antes ni después y sin bloques de código.',
      messages: [{ role: 'user', content: String(prompt).slice(0, 200000) }],
    }),
    signal: AbortSignal.timeout(90000),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error((j.error && j.error.message) || 'Error de la API de Claude (' + r.status + ')');
    e.code = r.status === 429 ? 'rate_limited' : r.status === 401 ? 'sampling_disabled' : 'claude_error'; throw e;
  }
  const text = (j.content || []).filter((c) => c.type === 'text').map((c) => c.text).join('').trim();
  const clean = text.replace(/^```(?:json)?\s*/i, '').replace(/```\s*$/, '');
  try { return JSON.parse(clean); } catch {}
  const m = clean.match(/[[{][\s\S]*[\]}]/);
  if (m) { try { return JSON.parse(m[0]); } catch {} }
  const e = new Error('Claude no devolvió JSON válido'); e.code = 'bad_json'; throw e;
}
