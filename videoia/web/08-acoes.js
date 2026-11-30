'use strict';
/* ====================== ações ====================== */
function avisar(msg, tipo = 'erro') {
  const a = $('#aviso'); a.hidden = !msg; a.className = tipo; $('#avisoTxt').textContent = msg || '';
  const ir = $('#avisoIr'); const m = (msg || '').match(/^Cena (\d+)/);
  ir.hidden = !m; if (m) { ir.textContent = `Ir para a cena ${m[1]}`; ir.onclick = () => selecionar(Number(m[1]) - 1); }
}
function mostrarAviso() { if (ERRO_GER) avisar(ERRO_GER); else if (ERRO_VAL) avisar(ERRO_VAL); else avisar(''); }
function status(msg, ms = 4000) { $('#status').textContent = msg; clearTimeout(STATUS_T); if (ms) STATUS_T = setTimeout(() => { $('#status').textContent = ''; }, ms); }
function marcarSujo(v) { SUJO = v; $('#sujo').hidden = !v; }

function atualizarMixCard() {
  const el = $('#mixCard');
  if (!MIX && !REAL) { el.hidden = true; return; }
  el.hidden = false; el.classList.toggle('velho', !REAL);
  const nomes = [['voz', 'voz'], ['musica', 'música'], ['efeitos', 'efeitos'], ['ambiente', 'ambiente'], ['trilhas', 'trilhas'], ['final', 'final']];
  const linhas = nomes.filter(([k]) => MIX && MIX[k]).map(([k, n]) => {
    const v = MIX[k], largura = Math.max(2, Math.min(100, (v.rms + 60) / 60 * 100));
    return h('div', { class: 'linha-mix', 'data-camada': k }, h('span', {}, n), h('div', { class: 'barra-mix' }, h('i', { class: v.pico > -1 ? 'pico' : '', style: { width: largura + '%' } })),
      h('span', { title: `pico ${v.pico.toFixed(1)} dBFS` }, `${v.rms.toFixed(0)} dB`));
  });
  el.replaceChildren(
    h('h4', {}, h('span', {}, 'Mixagem do último vídeo' + (REAL ? '' : ' (desatualizada: você editou depois)')),
      h('span', {}, MIX && MIX.lufs != null ? `${MIX.lufs.toFixed(1)} LUFS` : '')),
    ...linhas, ...((MIX && MIX.avisos) || []).map(a => h('div', { class: 'aviso-mix' }, '⚠ ' + a)),
    h('div', { class: 'linha-mix vu-ao-vivo' }, h('span', {}, 'agora'), h('div', { class: 'barra-mix' }, h('i', { id: 'vuBarra', style: { width: '0%' } })), h('span', { id: 'vuTxt' }, '—')));
}
/* medidor ao vivo: enquanto o vídeo gerado toca, mostra o volume (dBFS, janela de ~50 ms) do que está saindo */
const VU = { ctx: null, an: null, buf: null, quadro: 0, falhou: false };
function iniciarVU() {
  if (VU.falhou) return false;
  if (VU.an) { if (VU.ctx.state === 'suspended') VU.ctx.resume().catch(() => {}); return true; }
  try {
    const AC = window.AudioContext || window.webkitAudioContext; VU.ctx = new AC();
    VU.an = VU.ctx.createAnalyser(); VU.an.fftSize = 2048; VU.buf = new Float32Array(VU.an.fftSize);
    const src = VU.ctx.createMediaElementSource($('#player')); src.connect(VU.an); VU.an.connect(VU.ctx.destination);
    if (VU.ctx.state === 'suspended') VU.ctx.resume().catch(() => {});
    return true;
  } catch (e) { VU.falhou = true; return false; }
}
function quadroVU() {
  VU.quadro = 0; const pl = $('#player'), barra = $('#vuBarra'), txt = $('#vuTxt');
  if (!barra) { if (!pl.paused) VU.quadro = requestAnimationFrame(quadroVU); return; }
  if (pl.paused || !VU.an) { barra.style.width = '0%'; txt.textContent = '—'; return; }
  VU.an.getFloatTimeDomainData(VU.buf);
  let s = 0; for (let i = 0; i < VU.buf.length; i++) s += VU.buf[i] * VU.buf[i];
  const db = 10 * Math.log10(Math.max(s / VU.buf.length, 1e-10));
  barra.style.width = Math.max(1, Math.min(100, (db + 60) / 60 * 100)) + '%'; txt.textContent = db <= -60 ? '< -60 dB' : `${db.toFixed(0)} dB`;
  VU.quadro = requestAnimationFrame(quadroVU);
}
function ligarVU() { if (iniciarVU() && !VU.quadro) VU.quadro = requestAnimationFrame(quadroVU); }
function redesenhar(inspetor) { desenharLista(); desenharTimeline(); desenharPalco(); if (inspetor) desenharInspetor(); atualizarMixCard(); }
function invalidar() {
  VERSAO++; marcarSujo(true); ERRO_GER = null;
  if (VIDEO && !VELHO) { VELHO = true; MODO = 'cena'; $('#player').pause(); }
  REAL = null; TOCANDO = -1;
}
function mudou(estrutural, forcar) {
  invalidar(); registrar(forcar); redesenhar(estrutural); agendarValidacao();
}
function agendarValidacao() {
  clearTimeout(VAL_T);
  VAL_T = setTimeout(async () => {
    const seq = ++VAL_SEQ; const r = await api('/api/validar', { dados: exportar() });
    if (seq !== VAL_SEQ) return;
    ERRO_VAL = r.ok ? null : (r.erro || null); mostrarAviso();
  }, 500);
}
function selecionar(i) { if (i < 0 || i >= D.cenas.length) return; SEL = i; SELITEM = null; SELMARC = null; ABA = 'cena'; redesenhar(true); }
function mover(de, para) {
  if (de === para || de < 0 || para < 0 || de >= D.cenas.length || para >= D.cenas.length) return;
  const [c] = D.cenas.splice(de, 1); D.cenas.splice(para, 0, c); SEL = para; SELITEM = null; mudou(true, true);
}
function novaCena() { D.cenas.splice(SEL + 1 || 0, 0, normCena({ narracao: '', visual: 'descreva a imagem desta cena' })); SEL = D.cenas.length > 1 ? SEL + 1 : 0; ABA = 'cena'; mudou(true, true); }
function duplicar() { const c = D.cenas[SEL]; if (!c) return; const n = normCena(JSON.parse(JSON.stringify(exportCena(c)))); THUMB[n._id] = THUMB[c._id]; D.cenas.splice(SEL + 1, 0, n); SEL++; mudou(true, true); }
function excluir() {
  const c = D.cenas[SEL]; if (!c) return;
  if (!confirm(`Excluir a cena ${SEL + 1}?\n\n“${resumo(c)}”`)) return;
  const T = calcular();
  D.trilhas.forEach(tr => tr.clipes.forEach(k => { if (k.ancora === c._id) { k.em = Math.round((T.cenas[SEL].ini + k.em) * 100) / 100; k.ancora = null; } }));
  D.cenas.splice(SEL, 1); SEL = Math.max(0, Math.min(SEL, D.cenas.length - 1)); SELITEM = null; mudou(true, true);
}
async function salvar() {
  const r = await api('/api/salvar', { dados: exportar() });
  if (r.erro && !r.ok) { avisar(r.erro); return false; }
  marcarSujo(false); status(r.aviso || 'Salvo.', r.aviso ? 9000 : 3000); return true;
}
function bloquear(sim) { ['btnGerar', 'btnPrevia', 'btnSalvar'].forEach(id => { $('#' + id).disabled = sim; }); }

/* tarefa curta no servidor (prévia de uma cena, retrato de personagem): usa o mesmo trabalho único e o mesmo painel de log */
async function tarefa(rota, corpo, msg) {
  if (JOB) { avisar('Já existe uma geração em andamento. Aguarde terminar.'); return null; }
  ERRO_GER = null; mostrarAviso();
  const r = await api(rota, { dados: exportar(), ...GER, ...corpo });
  if (r.erro) { ERRO_GER = r.erro; mostrarAviso(); return null; }
  JOB = r.id; bloquear(true); $('#btnCancelar').disabled = false;
  $('#progresso').hidden = false; $('#logGer').textContent = ''; $('#preench').style.width = '30%'; status(msg, 0);
  let desde = 0, saida = null;
  try {
    for (;;) {
      const j = await api(`/api/job?id=${r.id}&desde=${desde}`);
      if (j.erro && !j.estado) { ERRO_GER = j.erro; mostrarAviso(); break; }
      desde = j.total_log;
      if (j.log.length) { const lg = $('#logGer'); lg.textContent += j.log.join('\n') + '\n'; lg.scrollTop = lg.scrollHeight; }
      if (j.estado === 'ok') { saida = { id: r.id, res: j.resultado }; $('#preench').style.width = '100%'; status('Pronto.', 4000); break; }
      if (j.estado === 'cancelado') { status('Cancelado.', 4000); break; }
      if (j.estado === 'erro') { ERRO_GER = j.erro || 'Falha na geração.'; mostrarAviso(); status('', 1); break; }
      await sleep(700);
    }
  } finally { JOB = null; bloquear(false); setTimeout(() => { $('#progresso').hidden = true; }, 2500); }
  return saida;
}
async function gerarSoEstaCena(i, comMovimento) {
  const c = D.cenas[i]; if (!c) return;
  const t = await tarefa('/api/gerar-cena', { cena: i + 1, movimento_ia: comMovimento, rapido: false },
    comMovimento ? `Cena ${i + 1}: gerando imagem e movimento por IA...` : `Cena ${i + 1}: gerando a imagem...`);
  if (!t) return;
  const res = t.res;
  if (res.arquivo) PREVIA[c._id] = { url: `/api/arquivo?id=${t.id}&n=${encodeURIComponent(res.arquivo)}`, video: res.video };
  if (res.miniatura) THUMB[c._id] = `/api/arquivo?id=${t.id}&n=${encodeURIComponent(res.miniatura)}`;
  redesenhar(false); desenharInspetor();
}
async function gerarRetrato(p, refazer) {
  const t = await tarefa('/api/referencia', { personagem: p.nome.trim(), refazer }, `Gerando o retrato de ${p.nome}...`);
  if (!t) return;
  REFGER.add(t.res.referencia); REFV = Date.now(); desenharInspetor();
}
const slugPers = n => (n || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'personagem';

async function gerar(rapido) {
  if (JOB) return;
  if (!D.cenas.length) { avisar('Adicione pelo menos uma cena.'); return; }
  const dados = exportar(); const ids = D.cenas.map(c => c._id); const versao = VERSAO;
  ERRO_GER = null; mostrarAviso();
  const r = await api('/api/gerar', { dados, rapido, ...GER });
  if (r.erro) { ERRO_GER = r.erro; mostrarAviso(); const m = r.erro.match(/^Cena (\d+)/); if (m) selecionar(Number(m[1]) - 1); return; }
  JOB = r.id; bloquear(true); $('#btnCancelar').disabled = false;
  $('#progresso').hidden = false; $('#logGer').textContent = ''; $('#preench').style.width = '3%';
  await acompanhar(r.id, ids, versao, rapido);
  JOB = null; bloquear(false);
}
async function acompanhar(id, ids, versao, rapido) {
  let desde = 0; const log = $('#logGer');
  for (;;) {
    const j = await api(`/api/job?id=${id}&desde=${desde}`);
    if (j.erro && !j.estado) { ERRO_GER = j.erro; mostrarAviso(); $('#progresso').hidden = true; return; }
    desde = j.total_log;
    if (j.log.length) { log.textContent += j.log.join('\n') + '\n'; log.scrollTop = log.scrollHeight; }
    const passos = [...log.textContent.matchAll(/\[(\d)\/5\]/g)]; if (passos.length) $('#preench').style.width = Math.min(95, Number(passos[passos.length - 1][1]) * 19) + '%';
    if (j.estado === 'cancelado') { $('#progresso').hidden = true; status('Geração cancelada.', 5000); return; }
    if (j.estado === 'erro') {
      ERRO_GER = j.erro || 'Falha ao gerar o vídeo.'; mostrarAviso(); $('#progresso').hidden = true;
      const m = ERRO_GER.match(/^Cena (\d+)/); if (m) selecionar(Number(m[1]) - 1); return;
    }
    if (j.estado === 'ok') {
      $('#preench').style.width = '100%';
      const res = j.resultado; VIDEO = id; MIX = res.mixagem || MIX;
      ids.forEach((cid, i) => { if (res.miniaturas[i]) THUMB[cid] = `/api/arquivo?id=${id}&n=${encodeURIComponent(res.miniaturas[i])}`; });
      if (versao === VERSAO) { REAL = res; VELHO = false; MODO = 'video'; const pl = $('#player'); pl.src = `/api/video?id=${id}`; pl.load(); }
      else { VELHO = true; MODO = 'cena'; }
      redesenhar(false); status(`Pronto: ${fmt(res.duracao)} ${rapido ? '(prévia)' : ''}`, 8000);
      setTimeout(() => { $('#progresso').hidden = true; }, 2500); return;
    }
    await sleep(700);
  }
}

