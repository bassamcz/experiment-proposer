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
    .replace(/\b([A-Za-z]+-?\d+)\b/g, (m, i) => link(i) || m);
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
const ids = new Set(JSON.parse(box.dataset.ids || '[]')), tests = new Set(JSON.parse(box.dataset.tests || '[]'));
const link = i => ids.has(i) ? `<a href="/experiment/${encodeURIComponent(i)}">${esc(i)}</a>` : tests.has(i) ? `<a href="/test/${encodeURIComponent(i)}">${esc(i)}</a>` : '';

// ---- Advise and Propose: the answer the app checked, drawn from its data ----
const pct = x => (x > 0 ? '+' : '') + (100 * x).toFixed(1) + '%', whole = x => (x > 0 ? '+' : '') + Math.round(x);
const WORD = {won: 'Won', lost: 'Lost', inconclusive: 'Too close to call', live: 'Live'};
const source = r => `<li>${link(r.id) || esc(r.id)} ${esc(r.title)}<small>${r.kind === 'test' ? `<b class="${r.result}">${WORD[r.result]}</b> ${pct(r.lift)} orders per visitor, range ${pct(r.range[0])} to ${pct(r.range[1])}. ${esc(r.audience === 'all' ? 'All visitors' : r.audience + ' visitors')}, ended ${esc(r.to)}` : r.kind === 'release' ? `Live since ${esc(r.to)}` : 'On your list, not tested'}${r.difference ? `<br>Different: ${esc(r.difference)}` : ''}</small></li>`;
const part = (head, rows) => rows.length ? `<h5>${head}</h5><ul class="found">${rows.map(source).join('')}</ul>` : '';
const docs = list => list.map(d => `<div class="doc ${d.fit}"><b>${d.fit === 'against' ? 'Speaks against it' : 'Supports it'}</b><blockquote>${esc(d.quote)}</blockquote><small>${esc(d.title)}</small></div>`).join('');
const HEAD = {tested: 'Yes, you ran this before', live: 'This is already live', listed: 'Not tested, but already on your list', close: 'Not this one, but something close', new: 'Nothing like it was found'};
function card(m, n) {
  const c = m.card;
  if (m.mode === 'advise') return `<div class="answer"><h4>${HEAD[c.verdict]}</h4>${part('The same change', c.same)}<p>${inline(c.think)}</p>${docs(c.quotes)}${part('Close to it', c.close)}${c.sure ? `<p class="sure"><b>How sure: ${c.sure}.</b> ${inline(c.sure_why)}</p>` : ''}</div>`;
  const add = m.saved ? `<a class="plain" href="/?new=${m.saved}#${m.saved}">See ${m.saved} in the list</a>` : `<button type="button" class="go" data-add="${n}">Add to the list</button>`;
  return `<div class="answer"><h4>${esc(c.title)}</h4><p>${esc(c.change)}</p><p class="guess"><b>${whole(c.orders[1])} orders a week</b>, between ${whole(c.orders[0])} and ${whole(c.orders[2])}. A guess, for the ${esc(c.page)} page${c.audience === 'all' ? '' : ', ' + esc(c.audience) + ' visitors'}. ${c.weeks > 8 ? 'Too few visitors: it needs ' + c.weeks + ' weeks to test.' : c.weeks + (c.weeks === 1 ? ' week' : ' weeks') + ' to test.'}</p>
<p><b>Why.</b> ${inline(c.why)}</p><p><b>Against it.</b> ${inline(c.against)}</p><div class="acts">${add}</div><p class="err" role="alert"></p>${docs(c.quotes)}${part('Closest to it', c.closest)}${c.tests.length ? `<details class="did"><summary>${c.tests.length === 1 ? 'The past test' : `The ${c.tests.length} past tests`} behind the guess</summary>${part('It rests on', c.tests)}</details>` : '<p>No past test is like it, so the guess starts at zero.</p>'}</div>`;
}
const said = e => ({search_past: 'Searched past tests, ideas and releases', advise: e.ok ? 'Checked every source' : 'Sent an answer back', propose: e.ok ? 'Checked every source and worked out the size' : 'Sent a proposal back', overview: 'Read the list and the goal', get_suggestion: `Opened ${e.input.id}`, search_documents: `Searched your documents for "${e.input.words}"`, size_idea: `Sized a new idea for the ${e.input.page} page`,
  save_idea: e.ok ? `Added ${e.input.title}` : 'Tried to add the idea', run_sql: 'Ran SQL on your data'}[e.tool] || e.tool) + (e.ok || e.tool in HEADS ? '' : ', which failed');
const HEADS = {advise: 1, propose: 1};
function steps(list) {
  return list.map(e => {
    let more = '';
    if (e.tool === 'run_sql') more = `<pre>${esc(e.input.sql)}</pre>` + (e.ok && e.result && e.result.columns ? table(e.result.columns.map(esc), e.result.rows.slice(0, 20).map(r => r.map(c => esc(c ?? '')))) + (e.result.rows.length > 20 ? '<p>First 20 rows.</p>' : '') : e.ok ? '' : `<p>${esc(e.result)}</p>`);
    else if (e.tool === 'search_past' && e.ok) more = `<p>${[].concat(e.input.phrasings).map(esc).join('<br>')}</p>`;
    else if (!e.ok) more = `<p>${esc(e.result)}</p>`;
    return more ? `<details class="did"><summary>${esc(said(e))}<span class="cv"></span></summary><div>${more}</div></details>` : `<div class="did">${esc(said(e))}</div>`;
  }).join('');
}
function draw(live) {
  const open = $$('.did', log).map(d => d.open);
  log.innerHTML = talk.map((m, n) => m.role === 'user' ? `<div class="me">${m.mode ? `<small>${NAME[m.mode]}</small>` : ''}${esc(m.text)}</div>` : `<div class="ai">${steps(m.steps || [])}${m.card ? card(m, n) : m.text ? md(m.text) : ''}${m.error ? `<div class="problem">${esc(m.error)}</div>` : ''}${m.by ? `<p class="by">${esc(m.by)}</p>` : ''}</div>`).join('');
  if (live) log.insertAdjacentHTML('beforeend', '<div class="thinking"><span class="spin"></span>Looking at your data</div>');
  if (conf.off) log.innerHTML = '<div class="starters"><p>' + esc(conf.off) + '</p></div>';
  else if (!talk.length) log.innerHTML = `<div class="starters">${conf.jobs ? `<button type="button" data-job="advise"><b>Advise</b>I have an idea. Did we run it before?</button><button type="button" data-job="propose"><b>Propose</b>Suggest a new experiment for me</button><p>Or ask something</p>` : '<p>Try one of these</p>'}${conf.starters.map(s => `<button type="button">${esc(s)}</button>`).join('')}</div>`;
  else if (!live && talk.at(-1).role === 'user') log.insertAdjacentHTML('beforeend', '<div class="starters"><p>You left before the answer came.</p><button type="button" data-again>Ask again</button></div>');
  $$('.did', log).forEach((d, n) => { if (open[n]) d.open = true; });
  $$('.starters button', log).forEach(b => b.onclick = () => { if (b.dataset.job) return pick(b.dataset.job); if ('again' in b.dataset) { const m = talk.pop(); mode = m.mode || null; return send(m.text); } pick(null); send(b.textContent); });
  $$('[data-add]', log).forEach(b => b.onclick = async () => {
    const m = talk[b.dataset.add], c = m.card; b.disabled = true; b.textContent = 'Adding';
    try { m.saved = (await post('/api/add', {title: c.title, page: c.page, audience: c.audience, tests: c.tests.map(t => t.id), why: c.why})).id; ids.add(m.saved); save(); draw(); }
    catch (e) { b.disabled = false; b.textContent = 'Add to the list'; $('.err', b.closest('.answer')).textContent = e.message; }
  });
  $('#newchat').hidden = !talk.length || live;
  const top = talk.length && talk[talk.length - 1].card && $$('.answer', log).pop();  // a checked answer is read from its headline down
  log.scrollTop = top ? log.scrollTop + top.getBoundingClientRect().top - log.getBoundingClientRect().top - 14 : log.scrollHeight;
}
const NAME = {advise: 'Advise', propose: 'Propose'}, plainHint = q.placeholder; let mode = null;
function pick(m) {
  mode = m; $$('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
  q.placeholder = {advise: 'Describe your idea in your own words', propose: 'A page, a goal or a wish. Or leave it empty'}[m] || plainHint;
  $('#modehint').textContent = {advise: 'Did we run this before?', propose: 'Start something new'}[m] || ''; $('#send').textContent = m ? NAME[m] : 'Send';
  if (m) q.focus();
}
$$('[data-mode]').forEach(b => b.onclick = () => pick(mode === b.dataset.mode ? null : b.dataset.mode));
async function send(text) {
  text = text.trim() || (mode === 'propose' ? 'Anything. You choose.' : ''); if (!text || chatting) return;
  chatting = true; $('#send').disabled = true; q.value = '';
  const job = mode; talk.push({role: 'user', text, mode: job}); pick(null); save(); draw(true);
  const a = {role: 'assistant', text: '', steps: []}; let saved = false;
  const see = e => { if (e.type === 'step') { a.steps.push(e); if (e.tool === 'save_idea' && e.ok && e.result) { saved = e.result.id; ids.add(saved); } } if (e.type === 'card') { a.card = e.card; a.mode = e.mode; } if (e.type === 'text') a.text = e.text; if (e.type === 'done') a.by = 'Answered by ' + e.by; if (e.type === 'error') a.error = e.text; };
  try {
    const r = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({about: conf.about, mode: job, messages: talk.map(m => ({role: m.role, text: m.text, sized: (m.steps || []).filter(e => e.tool === 'size_idea' && e.ok).map(e => e.input)})).filter(m => m.text)})});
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
const sheet = on => { box.classList.toggle('shown', on); document.body.classList.toggle('chatting', on); (on ? q : $('#openchat')).focus(); };
$('#openchat').onclick = () => sheet(true); $('#closechat').onclick = () => sheet(false);
$$('[data-ask]').forEach(b => b.onclick = () => { if (getComputedStyle(box).display === 'none') sheet(true); send(b.dataset.ask); });
addEventListener('keydown', e => { if (e.key === 'Escape' && box.classList.contains('shown')) sheet(false); });
draw();
