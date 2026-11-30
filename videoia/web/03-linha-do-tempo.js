'use strict';
/* ====================== linha do tempo ====================== */
const IMA_PX = 8;
const ICONE = { imagem: '🖼', video: '🎞', audio: '🔊' };
const r2 = v => Math.round(v * 100) / 100;
const ppsAtual = () => Number($('#zoomTl').value);
const extDe = a => { const k = (a || '').lastIndexOf('.'); return k < 0 ? '' : a.slice(k).toLowerCase(); };
function tipoMidia(a) {
  const e = extDe(a);
  if ((OP.ext_imagem || []).includes(e)) return 'imagem';
  if ((OP.ext_video || []).includes(e)) return 'video';
  if ((OP.ext_audio || []).includes(e)) return 'audio';
  return '';
}
const aceitaMidia = (faixa, m) => faixa === 'audio' ? (m === 'audio' || m === 'video') : (m === 'imagem' || m === 'video');
const nomeArq = a => (a || '').split('/').pop();
const trilhaDoClipe = k => D.trilhas.find(t => t.clipes.includes(k));
const cenaEm = (t, T) => { let j = 0; T.cenas.forEach((a, k) => { if (a.ini <= t + 1e-6) j = k; }); return j; };

/* duração dos arquivos de mídia (ffprobe no servidor); undefined = ainda carregando, null = sem duração */
const MIDIA_DUR = {};
document.addEventListener('pointerdown', e => { ULTMOD = !!(e.shiftKey || e.ctrlKey || e.metaKey); }, true);
let ARRASTANDO = false, REDESENHAR_DEPOIS = false, PPS_ANT = 0, AREA = null, QUADRO_TOCAR = 0, SELMARC = null;
function durMidia(arq) {
  if (!arq) return null;
  if (arq in MIDIA_DUR) return MIDIA_DUR[arq];
  MIDIA_DUR[arq] = undefined;
  api('/api/duracao?p=' + encodeURIComponent(arq)).then(r => {
    MIDIA_DUR[arq] = typeof r.duracao === 'number' ? r.duracao : null;
    if (ARRASTANDO) REDESENHAR_DEPOIS = true; else desenharTimeline();
  });
  return undefined;
}

/* posição e duração de cada item, em segundos absolutos (mesmas regras do backend) */
function geomTexto(c, i, t, T) {
  const a = T.cenas[i]; const ini = a.ini + (t.em ?? 0.3);
  const fim = Math.min(a.ini + a.dur, t.duracao ? ini + t.duracao : a.ini + a.dur - 0.15);
  return { ini, fim, dur: Math.max(0.3, fim - ini) };
}
function geomClipe(k, tr, T) {
  const i = k.ancora ? D.cenas.findIndex(c => c._id === k.ancora) : -1;
  const ini = (i >= 0 ? T.cenas[i].ini : 0) + k.em;
  const resto = Math.max(0.1, T.total - ini);
  let dur = Math.min(k.duracao ?? resto, resto);
  const d = durMidia(k.arquivo); const c0 = k.corte ? k.corte[0] : 0;
  let nat = null;
  if (typeof d === 'number') { nat = d - c0; if (k.corte && k.corte[1] != null) nat = Math.min(nat, k.corte[1] - c0); }
  else if (k.corte && k.corte[1] != null) nat = k.corte[1] - c0;
  if (nat != null && !(tr.tipo === 'audio' && k.repetir)) dur = Math.min(dur, Math.max(0.1, nat));
  else nat = null;
  return { ini, dur: Math.max(0.1, dur), nat };
}

/* pontos de "ímã": bordas de cenas, clipes e textos, mais o cursor */
function pontosIma(T, excl = {}) {
  const p = [0, T.total, CURSOR];
  T.cenas.forEach((a, i) => { if (excl.cena !== i) p.push(a.ini, a.ini + a.dur); });
  D.trilhas.forEach(tr => tr.clipes.forEach(k => { if (k === excl.obj) return; const g = geomClipe(k, tr, T); p.push(g.ini, g.ini + g.dur); }));
  D.cenas.forEach((c, i) => c.textos.forEach(t => { if (t === excl.obj || !t.texto.trim()) return; const g = geomTexto(c, i, t, T); p.push(g.ini, g.fim); }));
  return p;
}
function ima(t, pts, pps, ev) {
  if (!$('#imaTl').checked || (ev && ev.altKey)) return t;
  let m = t, d = IMA_PX / pps;
  for (const p of pts) if (Math.abs(p - t) < d) { d = Math.abs(p - t); m = p; }
  return m;
}
function imaBloco(ini, dur, pts, pps, ev) {
  const a = ima(ini, pts, pps, ev), b = ima(ini + dur, pts, pps, ev) - dur;
  const ca = a - ini, cb = b - ini;
  if (Math.abs(ca) < 1e-9 && Math.abs(cb) < 1e-9) return ini;
  if (Math.abs(ca) < 1e-9) return b;
  if (Math.abs(cb) < 1e-9) return a;
  return Math.abs(ca) <= Math.abs(cb) ? a : b;
}

/* arrasto genérico com captura de ponteiro; `mover(dx, dy, ev)` e `fim(moveu, ev)` */
function arrastar(e, el, o) {
  if (e.button !== 0) return;
  e.preventDefault(); e.stopPropagation();
  const x0 = e.clientX, y0 = e.clientY, id = e.pointerId, marca = o.marca || el; let moveu = false;
  const corpo = $('#tlCorpo'), rol0 = corpo ? corpo.scrollLeft : 0; let ultimo = null, quadro = 0;
  try { el.setPointerCapture(id); } catch (_) { /* ok */ }
  ARRASTANDO = true;
  // o arrasto conta também o quanto a linha do tempo rolou desde o início
  const aplicar = ev => o.mover(ev.clientX - x0 + (corpo ? corpo.scrollLeft - rol0 : 0), ev.clientY - y0, ev);
  const rolar = () => {   // perto da borda, a linha do tempo rola sozinha (mesmo com o mouse parado)
    quadro = 0; if (!ultimo || !moveu || !corpo) return;
    const r = corpo.getBoundingClientRect(), ini = r.left + 100 + 36, fim = r.right - 36, x = ultimo.clientX;
    const v = x < ini ? -Math.ceil((ini - x) / 3) : x > fim ? Math.ceil((x - fim) / 3) : 0;
    if (v) { const antes = corpo.scrollLeft; corpo.scrollLeft = Math.max(0, antes + v); if (corpo.scrollLeft !== antes) aplicar(ultimo); }
    quadro = requestAnimationFrame(rolar);
  };
  const mv = ev => {
    if (!moveu && Math.abs(ev.clientX - x0) < 4 && Math.abs(ev.clientY - y0) < 4) return;
    if (!moveu) { moveu = true; marca.classList.add('arrastando'); }
    ultimo = ev; aplicar(ev); if (!quadro) quadro = requestAnimationFrame(rolar);
  };
  const up = ev => {
    cancelAnimationFrame(quadro); quadro = 0; ultimo = null;
    el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up);
    marca.classList.remove('arrastando'); try { el.releasePointerCapture(id); } catch (_) { /* ok */ }
    ARRASTANDO = false; o.fim(moveu, ev);
    if (REDESENHAR_DEPOIS) { REDESENHAR_DEPOIS = false; desenharTimeline(); }
  };
  el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
}

function desenharTimeline() {
  const T = calcular(), pps = ppsAtual(), area = $('#tlArea'), rot = $('#tlRotulos');
  const GS = new Set(grupo().map(x => x.obj)), haSolo = D.trilhas.some(x => x.solo);
  const emSel = o => (GS.has(o) ? ' sel' + (GS.size > 1 ? ' multi' : '') : '');
  PPS_ANT = pps;
  area.replaceChildren(); rot.replaceChildren(); botoesHist();
  area.style.width = (Math.ceil(T.total * pps) + 70) + 'px';
  $('#tlInfo').textContent = D.cenas.length ? `${fmt(T.total)}${T.real ? '' : ' (estimado)'}` : '';
  if (!D.cenas.length) { area.append(h('p', { class: 'vazio' }, 'Adicione cenas para ver a linha do tempo.')); $('#tlCursor').textContent = ''; return; }
  const tt = e => (e.clientX - area.getBoundingClientRect().left) / pps;
  const pos = (ini, dur) => ({ left: ini * pps + 'px', width: Math.max(6, dur * pps - 2) + 'px' });
  const alcas = (el, esq, dir) => { if (esq) el.prepend(h('span', { class: 'alca esq' })); if (dir) el.append(h('span', { class: 'alca dir' })); return el; };
  const faixa = (nome, alt, filhos, o = {}) => {
    const tr = o.trilha;
    rot.append(h('div', { class: (o.tr ? 'tr' : '') + (o.sel ? ' sel' : ''), title: o.titulo || nome,
      style: { height: alt + 'px' }, onclick: o.aoRotulo },
      h('span', { style: { opacity: o.mudo ? .5 : '', overflow: 'hidden', textOverflow: 'ellipsis' } }, nome),
      o.tr && tr ? h('button', { class: 'mudar' + (tr.mudo ? ' on' : ''), 'data-mudo': String(!!tr.mudo),
        title: tr.mudo ? 'Trilha muda: clique para ligar o som/imagem de novo' : 'Silenciar (ou ocultar) esta trilha',
        onclick: ev => { ev.stopPropagation(); tr.mudo = !tr.mudo; mudou(true, true); } }, 'M') : null,
      o.tr && tr ? h('button', { class: 'mudar solo' + (tr.solo ? ' on' : ''), 'data-solo': String(!!tr.solo),
        title: tr.solo ? 'Solo ligado: clique para desligar' : 'Solo: só esta trilha (e as outras em solo) entram no vídeo',
        onclick: ev => { ev.stopPropagation(); tr.solo = !tr.solo; mudou(true, true); } }, 'S') : null,
      o.tr && tr ? h('button', { class: 'mudar trava' + (tr.bloqueada ? ' on' : ''), 'data-bloqueada': String(!!tr.bloqueada),
        title: tr.bloqueada ? 'Trilha bloqueada: clique para destravar' : 'Bloquear: impede mover, aparar, apagar ou colar clipes nesta trilha',
        onclick: ev => { ev.stopPropagation(); tr.bloqueada = !tr.bloqueada; mudou(true, true); } }, tr.bloqueada ? '🔒' : '🔓') : null));
    const f = h('div', { class: 'faixa', style: { height: alt + 'px' } }, filhos);
    if (o.tipo) ligarDrop(f, o.tipo, o.trilha, tt);
    return f;
  };

  const passo = pps >= 180 ? 0.5 : pps >= 90 ? 1 : pps >= 45 ? 2 : pps >= 22 ? 5 : pps >= 10 ? 10 : pps >= 5 ? 30 : 60;
  const regua = h('div', { class: 'regua', title: 'Clique ou arraste para posicionar o cursor' });
  for (let t = 0; t <= T.total; t += passo) regua.append(h('span', { style: { left: t * pps + 'px' } }, fmt(t)));
  regua.addEventListener('pointerdown', e => {
    e.preventDefault(); regua.setPointerCapture(e.pointerId); definirCursor(tt(e), true);
    const mv = ev => definirCursor(tt(ev), true);
    const up = () => { regua.removeEventListener('pointermove', mv); regua.removeEventListener('pointerup', up); };
    regua.addEventListener('pointermove', mv); regua.addEventListener('pointerup', up);
  });
  D.marcadores.forEach(m => {
    const el = h('div', { class: 'marcador' + (m === SELMARC ? ' sel' : ''), style: { left: m.em * pps + 'px' },
      title: `${m.nome || 'Marcador'} · ${fmt(m.em)} — arraste para mover, duplo clique para renomear, Delete remove` }, m.nome || '');
    el.addEventListener('pointerdown', e => {
      e.preventDefault(); e.stopPropagation(); el.setPointerCapture(e.pointerId);
      SELMARC = m; SELITEM = null; document.querySelectorAll('.marcador.sel').forEach(x => x.classList.remove('sel')); el.classList.add('sel');
      const x0 = e.clientX, em0 = m.em; let moveu = false;
      const mv = ev => { if (!moveu && Math.abs(ev.clientX - x0) < 4) return; moveu = true; m.em = r2(Math.max(0, Math.min(T.total, tt(ev)))); el.style.left = m.em * pps + 'px'; };
      const up = () => {
        el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up);
        if (moveu && m.em !== em0) mudouMarc(); else if (!moveu) irCursor(m.em);
      };
      el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up);
    });
    el.addEventListener('dblclick', e => {
      e.stopPropagation(); const n = prompt('Nome do marcador:', m.nome || '');
      if (n !== null) { m.nome = n.trim().slice(0, 60); mudouMarc(); }
    });
    regua.append(el);
  });
  rot.append(h('div', { style: { height: '30px' } }, ''));

  /* --- cenas: arrastar para reordenar, puxar a borda para mudar a duração --- */
  const fCenas = faixa('Cenas', 50, [], { tipo: 'cena' });
  D.cenas.forEach((c, i) => {
    const a = T.cenas[i];
    const el = alcas(h('div', { class: 'bloco cena-b' + (i === SEL && !SELITEM ? ' sel' : '') + (i === TOCANDO ? ' tocando' : ''),
      title: `${resumo(c)} — arraste para reordenar; puxe a borda direita para mudar a duração`,
      style: { ...pos(a.ini, a.dur), backgroundImage: THUMB[c._id] ? `url(${THUMB[c._id]})` : '' }, 'data-cena': i },
      `${i + 1} · ${resumo(c)}`), false, true);
    el.addEventListener('pointerdown', e => arrastarCena(e, el, i, T, pps, fCenas));
    el.querySelector('.alca.dir').addEventListener('pointerdown', e => redimCena(e, el, i, T, pps));
    fCenas.append(el);
    if (i > 0) fCenas.append(h('div', { class: 'trans', title: `Transição: ${transicaoEf(c)} (clique para trocar)`, style: { left: a.ini * pps + 'px' },
      onpointerdown: e => e.stopPropagation(), onclick: e => abrirTransicao(i, e.currentTarget) }, '⇄'));
  });

  const fFala = faixa('Fala', 26, D.cenas.map((c, i) => { const a = T.cenas[i];
    return a.fala ? h('div', { class: 'bloco fala', title: falado(c), style: pos(a.ini + a.lead, a.fala), onclick: () => selecionar(i) }, falado(c)) : null; }));

  /* --- textos em "raias" para não se sobreporem --- */
  const raias = [], blocosTxt = [];
  D.cenas.forEach((c, i) => c.textos.forEach(t => {
    if (!t.texto.trim()) return; const g = geomTexto(c, i, t, T);
    let r = raias.findIndex(f => f <= g.ini + 0.01); if (r < 0) { r = raias.length; raias.push(0); }
    raias[r] = g.ini + g.dur; blocosTxt.push({ c, i, t, g, r });
  }));
  const fTxt = faixa('Textos', Math.max(26, raias.length * 22 + 4), []);
  blocosTxt.forEach(({ c, i, t, g, r }) => {
    const el = alcas(h('div', { class: 'bloco txt' + emSel(t), title: `${t.texto} — arraste para mover; puxe as bordas para ajustar`,
      style: { ...pos(g.ini, g.dur), top: 3 + r * 22 + 'px', bottom: 'auto', height: '19px' } }, t.texto), true, true);
    el._it = { tipo: 'texto', obj: t };
    el.addEventListener('pointerdown', e => arrastarTexto(e, el, c, i, t, T, pps));
    el.querySelector('.alca.esq').addEventListener('pointerdown', e => redimTexto(e, el, c, i, t, T, pps, 'esq'));
    el.querySelector('.alca.dir').addEventListener('pointerdown', e => redimTexto(e, el, c, i, t, T, pps, 'dir'));
    fTxt.append(el);
  });

  /* --- música por humor --- */
  const hum = humoresPorCena(); const segs = [];
  hum.forEach((m, i) => { const a = T.cenas[i]; const u = segs[segs.length - 1]; if (u && u.m === m) u.fim = a.ini + a.dur; else segs.push({ m, ini: a.ini, fim: a.ini + a.dur, i }); });
  const fMus = faixa('Música', 26, segs.map(s => { const sem = s.m === 'nenhum';
    return h('div', { class: 'bloco musica ' + (sem ? 'sem-musica' : ''), style: { ...pos(s.ini, s.fim - s.ini), background: sem ? '' : (HUMOR_COR[s.m] || '#4a8') }, onclick: () => selecionar(s.i) }, sem ? 'sem música' : s.m); }));

  /* --- som ambiente (continua até a próxima troca) --- */
  let fAmb = null;
  { let atual = D.ambiente || ''; const asegs = [];
    D.cenas.forEach((c, i) => { if (c.ambiente) atual = c.ambiente === 'nenhum' ? '' : c.ambiente; const g = T.cenas[i]; const u = asegs[asegs.length - 1];
      if (u && u.m === atual) u.fim = g.ini + g.dur; else asegs.push({ m: atual, ini: g.ini, fim: g.ini + g.dur, i }); });
    if (asegs.some(x => x.m)) fAmb = faixa('Ambiente', 26, asegs.filter(x => x.m).map(x =>
      h('div', { class: 'bloco musica', title: 'som ambiente: ' + x.m, style: { ...pos(x.ini, x.fim - x.ini), background: '#5b7fa8' }, onclick: () => selecionar(x.i) }, x.m))); }

  /* --- efeitos sonoros: arrastáveis --- */
  const fSfx = faixa('Efeitos', 26, []);
  D.cenas.forEach((c, i) => c.sfx.forEach(e => {
    if (!e.nome) return;
    const el = h('div', { class: 'bloco efeito' + emSel(e), title: `${e.nome} — arraste para mover`,
      style: { left: (T.cenas[i].ini + (e.em ?? 0)) * pps + 'px', minWidth: '24px', right: 'auto' } }, e.nome);
    el._it = { tipo: 'sfx', obj: e };
    el.addEventListener('pointerdown', ev => arrastarSfx(ev, el, c, i, e, T, pps));
    fSfx.append(el);
  }));
  if (D.sfx_transicao) D.cenas.forEach((c, i) => { if (i > 0 && transicaoEf(c) !== 'corte')
    fSfx.append(h('div', { class: 'bloco efeito', title: 'som de transição: ' + D.sfx_transicao, style: { left: Math.max(0, T.cenas[i].ini - 0.5) * pps + 'px', right: 'auto', opacity: .6, pointerEvents: 'none' } }, D.sfx_transicao)); });

  /* --- trilhas extras (áudio e camadas) --- */
  const fTr = D.trilhas.map((tr, ti) => {
    const nome = tr.nome || `${tr.tipo === 'audio' ? 'Áudio' : 'Camada'} ${ti + 1}`;
    const gs = tr.clipes.map(k => geomClipe(k, tr, T)), fins = [], lane = gs.map(g => {
      let r = fins.findIndex(f => f <= g.ini + 0.01); if (r < 0) { r = fins.length; fins.push(0); } fins[r] = g.ini + g.dur; return r; });
    const f = faixa(nome, Math.max(30, fins.length * 25 + 6), [], { tipo: tr.tipo, trilha: tr, tr: true, sel: ti === SELTR && ABA === 'trilhas', mudo: tr.mudo || (haSolo && !tr.solo), titulo: `${nome} (${tr.tipo === 'audio' ? 'trilha de áudio' : 'camada de imagem/vídeo'})`,
      aoRotulo: () => { SELTR = ti; SELITEM = null; ABA = 'trilhas'; redesenhar(true); } });
    f.dataset.ti = ti;
    tr.clipes.forEach((k, ki) => {
      const g = gs[ki]; const midia = !(tr.tipo === 'camada' && tipoMidia(k.arquivo) === 'imagem');
      const el = alcas(h('div', { class: `bloco clipe ${tr.tipo === 'audio' ? 'clipe-a' : 'clipe-c'}` + emSel(k) + (tr.mudo || (haSolo && !tr.solo) ? ' mudo' : '') + (tr.bloqueada ? ' travado' : ''),
        title: tr.bloqueada ? `${k.arquivo} — trilha bloqueada (destrave no cadeado do rótulo)` : `${k.arquivo} — arraste para mover (também entre trilhas do mesmo tipo); puxe as bordas para aparar. Shift ou Ctrl+clique seleciona vários`,
        style: { ...pos(g.ini, g.dur), top: 3 + lane[ki] * 25 + 'px', bottom: 'auto', height: '22px' } },
        h('span', { class: 'rot-clipe' }, (k.repetir ? '↻ ' : '') + nomeArq(k.arquivo))), !tr.bloqueada, !tr.bloqueada);
      if (tr.tipo === 'audio' && k.arquivo) {
        const cv = h('canvas', { class: 'onda' }); el.prepend(cv);
        pedirOnda(k.arquivo).then(o => { if (o && !o.erro) pintarOnda(cv, o, k, g, pps); });
      }
      el._it = { tipo: 'clipe', obj: k };
      if (tr.bloqueada) el.addEventListener('pointerdown', e => { if (e.button === 0) selecionarItem({ tipo: 'clipe', obj: k }); });
      else {
        el.addEventListener('pointerdown', e => arrastarClipe(e, el, k, tr, T, pps));
        el.querySelector('.alca.esq').addEventListener('pointerdown', e => aparaClipe(e, el, k, tr, T, pps, 'esq', midia));
        el.querySelector('.alca.dir').addEventListener('pointerdown', e => aparaClipe(e, el, k, tr, T, pps, 'dir', midia));
      }
      f.append(el);
    });
    return f;
  });
  if (!D.trilhas.length) { rot.append(h('div', { class: 'tr', style: { height: '26px' }, title: 'Crie trilhas com os botões acima' }, '+ trilhas')); fTr.push(h('div', { class: 'faixa', style: { height: '26px' } }, h('span', { class: 'nota', style: { padding: '3px 8px', display: 'block' } }, 'Use “+ Trilha de áudio” ou “+ Camada” para adicionar logo, música extra, ambiente ou picture-in-picture.'))); }

  area.append(regua, fCenas, fFala, fTxt, fMus, ...(fAmb ? [fAmb] : []), fSfx, ...fTr, h('div', { id: 'cursor' }), h('div', { id: 'cabeca' }));
  ligarRetangulo(area);
  posCursor(); atualizarCabeca();
}
/* ---------- seleção por retângulo e arraste do grupo ---------- */
function cenaDoItem(it) {
  return D.cenas.findIndex(c => (it.tipo === 'texto' ? c.textos : it.tipo === 'sfx' ? c.sfx : []).includes(it.obj));
}
function ligarRetangulo(area) {
  if (area._ret) return; area._ret = true;          // a área é a mesma entre redesenhos: liga uma vez só
  area.addEventListener('pointerdown', e => {
    if (e.button !== 0 || !(e.target === area || e.target.classList.contains('faixa'))) return;
    e.preventDefault();
    const base = area.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, soma = !!(e.shiftKey || e.ctrlKey || e.metaKey);
    const antes = soma ? grupo() : []; let moveu = false, ret = null, quadro = 0, ultimo = null;
    try { area.setPointerCapture(e.pointerId); } catch (_) { /* ok */ }
    ARRASTANDO = true;
    const dentro = () => {
      const r = ret.getBoundingClientRect();
      return [...area.querySelectorAll('.bloco')].filter(b => b._it).filter(b => {
        const q = b.getBoundingClientRect(); return q.right >= r.left && q.left <= r.right && q.bottom >= r.top && q.top <= r.bottom;
      });
    };
    const desenhar = () => {
      quadro = 0; if (!ultimo) return;
      const a = area.getBoundingClientRect();     // a área rola com a linha do tempo: recalcula a cada quadro
      const l = Math.min(x0, ultimo.clientX) - a.left, t = Math.min(y0, ultimo.clientY) - a.top;
      Object.assign(ret.style, { left: l + 'px', top: t + 'px', width: Math.abs(ultimo.clientX - x0) + 'px', height: Math.abs(ultimo.clientY - y0) + 'px' });
      const caiu = new Set(dentro());
      area.querySelectorAll('.bloco').forEach(b => b.classList.toggle('previa-sel', caiu.has(b)));
    };
    const mv = ev => {
      if (!moveu && Math.abs(ev.clientX - x0) < 4 && Math.abs(ev.clientY - y0) < 4) return;
      if (!moveu) { moveu = true; ret = h('div', { class: 'retangulo' }); area.append(ret); }
      ultimo = ev; if (!quadro) quadro = requestAnimationFrame(desenhar);
    };
    const up = ev => {
      cancelAnimationFrame(quadro); area.removeEventListener('pointermove', mv); area.removeEventListener('pointerup', up); area.removeEventListener('pointercancel', up);
      try { area.releasePointerCapture(e.pointerId); } catch (_) { /* ok */ }
      ARRASTANDO = false; REDESENHAR_DEPOIS = false;
      let itens = antes;
      if (moveu) { ultimo = ev; desenhar(); const novos = dentro().map(b => b._it); itens = [...antes, ...novos.filter(n => !antes.some(a => a.obj === n.obj))]; ret.remove(); }
      else if (!soma) itens = [];                                   // clique no vazio: limpa a seleção
      const ant = grupo();
      if (!itens.length && !ant.length && !SELITEM) { desenharTimeline(); return; }
      MULTI = itens.length > 1 ? itens : []; SELMARC = null; SELITEM = itens.length ? itens[itens.length - 1] : null;
      if (SELITEM) {
        if (SELITEM.tipo === 'clipe') { ABA = 'trilhas'; SELTR = Math.max(0, D.trilhas.findIndex(t => t.clipes.includes(SELITEM.obj))); }
        else { ABA = 'cena'; const ci = cenaDoItem(SELITEM); if (ci >= 0) SEL = ci; }
        if (itens.length > 1) status(`${itens.length} itens selecionados: arraste um deles para mover o grupo; Delete apaga, Ctrl+C/X copia ou recorta, Ctrl+D duplica.`, 5000);
      }
      redesenhar(true);
    };
    area.addEventListener('pointermove', mv); area.addEventListener('pointerup', up); area.addEventListener('pointercancel', up);
  });
}
/* limites do deslocamento de um grupo (em segundos) para que nenhum item saia do lugar permitido */
function limitesGrupo(g, T, entre = true) {
  let lo = -Infinity, hi = Infinity;
  g.forEach(it => {
    if (it.tipo === 'clipe') {
      const tr = trilhaDoClipe(it.obj); if (!tr) return; const ini = geomClipe(it.obj, tr, T).ini;
      lo = Math.max(lo, -ini); hi = Math.min(hi, T.total - 0.1 - ini);
    } else {
      const i = cenaDoItem(it); if (i < 0) return;
      const em = it.obj.em ?? (it.tipo === 'texto' ? 0.3 : 0), min = it.tipo === 'texto' ? 0.3 : 0.1;
      if (entre) {   // pode passar para outra cena: só não sai do vídeo
        const ini = T.cenas[i].ini + em; lo = Math.max(lo, -ini); hi = Math.min(hi, T.total - min - ini);
      } else { const max = Math.max(0, T.cenas[i].dur - min); lo = Math.max(lo, -em); hi = Math.min(hi, max - em); }
    }
  });
  return [lo, hi];
}
/* arrastar um item que faz parte de uma seleção com vários itens move o grupo todo; textos e efeitos passam para a cena onde caírem */
function arrastarGrupo(e, el, it, pps) {
  const todos = grupo();
  if (ULTMOD || todos.length < 2 || !todos.some(x => x.obj === it.obj)) return false;
  const g = todos.filter(x => !travado(x)); if (!g.length) return false;
  const T = calcular(), [lo, hi] = limitesGrupo(g, T, true), pts = pontosIma(T, { obj: it.obj });
  const geom = it.tipo === 'clipe' ? geomClipe(it.obj, trilhaDoClipe(it.obj), T).ini : it.tipo === 'texto'
    ? geomTexto(D.cenas[cenaDoItem(it)], cenaDoItem(it), it.obj, T).ini : T.cenas[cenaDoItem(it)].ini + (it.obj.em ?? 0);
  const blocos = [...document.querySelectorAll('#tlArea .bloco.sel')]; let d = 0;
  arrastar(e, el, { marca: el,
    mover: (dx, dy, ev) => {
      d = Math.max(lo, Math.min(hi, ima(geom + dx / pps, pts, pps, ev) - geom));
      blocos.forEach(b => { b.style.transform = `translateX(${d * pps}px)`; });
    },
    fim: moveu => {
      blocos.forEach(b => { b.style.transform = ''; });
      if (!moveu) { MULTI = []; selecionarItem(it, it.tipo === 'clipe' ? undefined : cenaDoItem(it)); return; }
      d = r2(d); if (d) empurrarItem(d, true); else redesenhar(true);
    } });
  return true;
}
/* ---------- forma de onda dos clipes de áudio ---------- */
const ONDA = {};   // arquivo -> Promise do resultado de /api/onda (ou {erro})
function pedirOnda(arq) {
  if (!ONDA[arq]) ONDA[arq] = api(`/api/onda?p=${encodeURIComponent(arq)}&n=1200`).catch(() => ({ erro: 'falha' }));
  return ONDA[arq];
}
function pintarOnda(cv, o, k, g, pps) {
  const larg = Math.max(6, Math.round(g.dur * pps)), alt = 22; cv.width = larg; cv.height = alt;
  const x = cv.getContext('2d'), n = o.picos.length, c0 = k.corte ? k.corte[0] : 0;
  const fimArq = (k.corte && k.corte[1] != null) ? Math.min(k.corte[1], o.duracao) : o.duracao, trecho = Math.max(0.05, fimArq - c0);
  x.fillStyle = 'rgba(255,255,255,.75)';
  for (let px = 0; px < larg; px++) {
    let t0 = (px / larg) * g.dur, t1 = ((px + 1) / larg) * g.dur;
    if (k.repetir) { t0 %= trecho; t1 = t0 + (g.dur / larg); } else if (t0 >= trecho) break;
    const a = Math.max(0, Math.floor(((c0 + t0) / o.duracao) * n)), b = Math.min(n - 1, Math.max(a, Math.floor(((c0 + t1) / o.duracao) * n)));
    let m = 0; for (let i = a; i <= b; i++) if (o.picos[i] > m) m = o.picos[i];
    const hh = Math.max(1, m * (alt - 4)); x.fillRect(px, (alt - hh) / 2, 1, hh);
  }
}
function atualizarCabeca() {
  const c = $('#cabeca'); if (!c) return; const pl = $('#player');
  const mostrar = VIDEO && !VELHO && MODO === 'video'; c.style.display = mostrar ? 'block' : 'none';
  if (mostrar) c.style.left = pl.currentTime * ppsAtual() + 'px';
}
function buscar(t) {
  if (VIDEO && !VELHO) { MODO = 'video'; desenharPalco(); const pl = $('#player'); pl.currentTime = Math.max(0, t); atualizarCabeca(); }
}
function definirCursor(t, buscarVideo) {
  const T = calcular(); CURSOR = Math.max(0, Math.min(t, T.total)); posCursor();
  if (buscarVideo) buscar(CURSOR);
}
function posCursor() {
  const el = $('#cursor'); if (el) el.style.left = CURSOR * ppsAtual() + 'px';
  $('#tlCursor').textContent = D.cenas.length ? `cursor ${fmt(CURSOR)}` : '';
}

