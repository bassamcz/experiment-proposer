// The page works with plain links and forms; this adds saving, the chat and copying.
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const post = (u, b) => fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b || {})})
  .then(async r => { const j = await r.json(); if (!r.ok) throw new Error(j.error || 'That did not work.'); return j; },
        () => { throw new Error('The app is not running. Start it again and reload.'); });
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

// ---- actions on the page ----
async function act(btn, label, work, err) {
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = label; if (err) err.textContent = '';
  try { await work(); location.reload(); }
  catch (e) { btn.disabled = false; btn.textContent = old; if (err) err.textContent = e.message; else alert(e.message); }
}
$$('[data-decide]').forEach(b => b.onclick = () => act(b, 'Saving', () => post('/api/decide', {id: b.dataset.id, status: b.dataset.decide})));
$$('[data-run]').forEach(b => b.onclick = () => act(b, 'Ranking', () => post('/api/run')));
$$('[data-open]').forEach(b => b.onclick = () => $('#' + b.dataset.open).showModal());
$$('[data-goal]').forEach(f => f.onsubmit = e => {
  if (e.submitter && e.submitter.value === 'cancel') return;
  e.preventDefault(); act($('.go', f), 'Saving', () => post('/api/goal', Object.fromEntries(new FormData(f))), $('.err', f));
});
$$('[data-source]').forEach(f => f.onsubmit = e => {
  e.preventDefault(); act($('.go', f), 'Reading', () => post('/api/connect', {source: f.dataset.source, settings: Object.fromEntries(new FormData(f))}), $('.err', f));
});
$$('[data-disconnect]').forEach(b => b.onclick = () => act(b, 'Disconnecting', () => post('/api/disconnect', {source: b.dataset.disconnect}), $('.err', b.form)));
$$('[data-remove]').forEach(b => b.onclick = () => act(b, 'Removing', () => post('/api/remove', {name: b.dataset.remove})));
$$('[data-ai]').forEach(f => f.onsubmit = e => { e.preventDefault(); act($('button:not([data-ai-off])', f), 'Connecting, up to a minute', () => post('/api/ai', Object.fromEntries(new FormData(f))), $('.err', f)); });
$$('[data-ai-off]').forEach(b => b.onclick = () => act(b, 'Removing', () => post('/api/ai-off', {ai: b.dataset.aiOff}), $('.err', b.closest('form, [data-own]'))));
$$('[data-skip]').forEach(b => b.onclick = () => act(b, 'Saving', () => post('/api/skip-database'), $('.err', b.form)));
$$('[data-upload]').forEach(i => i.onchange = async () => {
  const err = $('.err', i.closest('.src')), label = i.parentNode.firstChild; let bad = [];
  label.textContent = 'Reading';
  for (const f of i.files) try {
    const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1] || ''); r.onerror = no; r.readAsDataURL(f); });
    await post('/api/upload', {name: f.name, data});
  } catch (e) { bad.push(e.message || f.name + ' could not be read.'); }
  label.textContent = 'Add files'; if (bad.length) { err.textContent = bad.join(' '); i.value = ''; } else location.reload();
});
$$('[data-copy]').forEach(b => b.onclick = async () => {
  const t = $('#' + b.dataset.copy).textContent, old = b.textContent;
  try { await navigator.clipboard.writeText(t); } catch (e) { const a = document.createElement('textarea'); a.value = t; document.body.append(a); a.select(); document.execCommand('copy'); a.remove(); }
  b.textContent = 'Copied'; setTimeout(() => b.textContent = old, 1500);
});
const openHash = () => { const d = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1))); if (d && d.tagName === 'DETAILS') { const g = d.closest('.grp'); if (g) g.open = true; d.open = true; d.scrollIntoView({block: 'center'}); } };
openHash(); addEventListener('hashchange', openHash);
if ($('#busy')) { const t = setInterval(() => fetch('/api/busy').then(r => r.json()).then(j => { if (!j.busy) { clearInterval(t); if ($('#ranking')) location.reload(); else $('#busy').innerHTML = 'Your AI is done reading. <a href="/">Show the new list</a>'; } }).catch(() => {}), 2000); }

// ---- chat ----
const box = $('#chat'), log = $('#log'), q = $('#q'), conf = JSON.parse(box.dataset.chat);
let talk = JSON.parse(sessionStorage.talk || '[]'), chatting = false;
const save = () => { try { sessionStorage.talk = JSON.stringify(talk); } catch (e) { sessionStorage.removeItem('talk'); } };
const table = (cols, rows) => `<div class="scroll"><table><thead><tr>${cols.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

// Small markdown: everything is escaped first, so an answer can never put HTML on the page.
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>')
    .replace(/\b([IN]\d{2,})\b/g, (m, i) => ids.has(i) ? `<a href="/experiment/${i}">${i}</a>` : m);
}
function md(text) {
  const out = [], lines = text.replace(/\u2014/g, ', ').replace(/\r/g, '').split('\n');
  for (let i = 0; i < lines.length;) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (l.startsWith('```')) { let c = []; for (i++; i < lines.length && !lines[i].startsWith('```'); i++) c.push(lines[i]); i++; out.push(`<pre>${esc(c.join('\n'))}</pre>`); continue; }
    if (/^\s*\|/.test(l) && /^\s*\|[\s:|-]+$/.test(lines[i + 1] || '')) {
      const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => inline(c.trim())), head = cells(l), rows = [];
      for (i += 2; i < lines.length && /^\s*\|/.test(lines[i]); i++) rows.push(cells(lines[i]));
      out.push(table(head, rows)); continue;
    }
    const h = l.match(/^#+\s+(.*)/); if (h) { out.push(`<h4>${inline(h[1])}</h4>`); i++; continue; }
    const li = /^\s*([-*]|\d+[.)])\s+/;
    if (li.test(l)) { const tag = /^\s*\d/.test(l) ? 'ol' : 'ul', it = []; for (; i < lines.length && li.test(lines[i]); i++) it.push(`<li>${inline(lines[i].replace(li, ''))}</li>`); out.push(`<${tag}>${it.join('')}</${tag}>`); continue; }
    const p = []; for (; i < lines.length && lines[i].trim() && !li.test(lines[i]) && !/^(#|```|\s*\|)/.test(lines[i]) || !p.length; i++) p.push(inline(lines[i])); out.push(`<p>${p.join('<br>')}</p>`);
  }
  return out.join('');
}
const ids = new Set(JSON.parse(box.dataset.ids || '[]'));
const said = e => ({overview: 'Read the list and the goal', get_suggestion: `Opened ${e.input.id}`, search_documents: `Searched your documents for "${e.input.words}"`, size_idea: `Sized a new idea for the ${e.input.page} page`,
  save_idea: e.ok ? `Added ${e.input.title}` : 'Tried to add the idea', run_sql: 'Ran SQL on your data'}[e.tool] || e.tool) + (e.ok ? '' : ', which failed');
function steps(list) {
  return list.map(e => {
    let more = '';
    if (e.tool === 'run_sql') more = `<pre>${esc(e.input.sql)}</pre>` + (e.ok && e.result && e.result.columns ? table(e.result.columns.map(esc), e.result.rows.slice(0, 20).map(r => r.map(c => esc(c ?? '')))) + (e.result.rows.length > 20 ? '<p>First 20 rows.</p>' : '') : e.ok ? '' : `<p>${esc(e.result)}</p>`);
    else if (!e.ok) more = `<p>${esc(e.result)}</p>`;
    return more ? `<details class="did"><summary>${esc(said(e))}<span class="cv"></span></summary><div>${more}</div></details>` : `<div class="did">${esc(said(e))}</div>`;
  }).join('');
}
function draw(live) {
  const open = $$('.did', log).map(d => d.open);
  log.innerHTML = talk.map(m => m.role === 'user' ? `<div class="me">${esc(m.text)}</div>` : `<div class="ai">${steps(m.steps || [])}${m.text ? md(m.text) : ''}${m.error ? `<div class="problem">${esc(m.error)}</div>` : ''}${m.by ? `<p class="by">${esc(m.by)}</p>` : ''}</div>`).join('');
  if (live) log.insertAdjacentHTML('beforeend', '<div class="thinking"><span class="spin"></span>Looking at your data</div>');
  if (conf.off) log.innerHTML = '<div class="starters"><p>' + esc(conf.off) + '</p></div>';
  else if (!talk.length) log.innerHTML = `<div class="starters"><p>Try one of these</p>${conf.starters.map(s => `<button type="button">${esc(s)}</button>`).join('')}</div>`;
  else if (!live && talk.at(-1).role === 'user') log.insertAdjacentHTML('beforeend', '<div class="starters"><p>You left before the answer came.</p><button type="button" data-again>Ask again</button></div>');
  $$('.did', log).forEach((d, n) => { if (open[n]) d.open = true; });
  $$('.starters button', log).forEach(b => b.onclick = () => 'again' in b.dataset ? send(talk.pop().text) : send(b.textContent));
  $('#newchat').hidden = !talk.length || live;
  log.scrollTop = log.scrollHeight;
}
async function send(text) {
  text = text.trim(); if (!text || chatting) return;
  chatting = true; $('#send').disabled = true; q.value = '';
  talk.push({role: 'user', text}); save(); draw(true);
  const a = {role: 'assistant', text: '', steps: []}; let saved = false;
  const see = e => { if (e.type === 'step') { a.steps.push(e); if (e.tool === 'save_idea' && e.ok && e.result) { saved = e.result.id; ids.add(saved); } } if (e.type === 'text') a.text = e.text; if (e.type === 'done') a.by = 'Answered by ' + e.by; if (e.type === 'error') a.error = e.text; };
  try {
    const r = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({about: conf.about, messages: talk.map(m => ({role: m.role, text: m.text, sized: (m.steps || []).filter(e => e.tool === 'size_idea' && e.ok).map(e => e.input)})).filter(m => m.text)})});
    const rd = r.body.pipeThrough(new TextDecoderStream()).getReader(); let buf = '';
    for (;;) {
      const {value, done} = await rd.read(); if (done) break;
      buf += value; const parts = buf.split('\n'); buf = parts.pop(); parts.filter(Boolean).forEach(p => see(JSON.parse(p)));
      talk.push(a); draw(!a.text && !a.error); talk.pop();
    }
  } catch (e) { if (!a.text) a.error = 'The connection to the app was lost. Is it still running?'; }
  if (!a.text && !a.error) a.error = 'No answer came back. Ask again.';
  talk.push(a); save(); chatting = false; $('#send').disabled = false; draw();
  fetch('/api/ai').then(r => r.json()).then(j => $('#aistate').innerHTML = j.html).catch(() => {});
  if (saved) { log.insertAdjacentHTML('beforeend', `<a class="plain" href="/?new=${saved}#${saved}">See it in the list</a>`); log.scrollTop = log.scrollHeight; }
}
$('#ask').onsubmit = e => { e.preventDefault(); send(q.value); };
q.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(q.value); } };
$('#newchat').onclick = () => { talk = []; save(); draw(); q.focus(); };
const sheet = on => { box.classList.toggle('open', on); document.body.classList.toggle('chatting', on); (on ? q : $('#openchat')).focus(); };
$('#openchat').onclick = () => sheet(true); $('#closechat').onclick = () => sheet(false);
$$('[data-ask]').forEach(b => b.onclick = () => { if (getComputedStyle(box).display === 'none') sheet(true); send(b.dataset.ask); });
addEventListener('keydown', e => { if (e.key === 'Escape' && box.classList.contains('open')) sheet(false); });
draw();
