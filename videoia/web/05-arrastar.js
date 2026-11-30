'use strict';
/* ---------- arrastar e soltar: cenas ---------- */
function arrastarCena(e, el, i, T, pps, faixaEl) {
  const a = T.cenas[i]; const outros = T.cenas.map((x, k) => ({ k, ini: x.ini, fim: x.ini + x.dur })).filter(o => o.k !== i);
  let alvo = i; const ins = h('div', { class: 'ins' }); ins.style.display = 'none'; faixaEl.append(ins);
  arrastar(e, el, {
    mover: dx => {
      el.style.transform = `translateX(${dx}px)`;
      const centro = (a.ini + a.dur / 2) * pps + dx;
      alvo = outros.filter(o => (o.ini + o.fim) / 2 * pps < centro).length;
      const x = outros.length ? (alvo < outros.length ? outros[alvo].ini : outros[outros.length - 1].fim) : 0;
      ins.style.display = alvo === i ? 'none' : 'block'; ins.style.left = x * pps - 1 + 'px';
    },
    fim: moveu => {
      ins.remove(); el.style.transform = '';
      if (!moveu) { selecionar(i); if (T.real && !VELHO && VIDEO) buscar(a.ini); return; }
      if (alvo !== i) mover(i, alvo);
    },
  });
}
function redimCena(e, el, i, T, pps) {
  const c = D.cenas[i], a = T.cenas[i], pts = pontosIma(T, { cena: i }); let nova = a.dur;
  arrastar(e, el.querySelector('.alca.dir'), { marca: el,
    mover: (dx, dy, ev) => { const fim = ima(a.ini + a.dur + dx / pps, pts, pps, ev); nova = Math.max(0.5, fim - a.ini); el.style.width = Math.max(6, nova * pps - 2) + 'px'; },
    fim: moveu => {
      if (!moveu) { selecionar(i); return; }
      const delta = nova - a.dur;
      if (falado(c)) {
        const novaPausa = (c.pausa ?? D.pausa ?? 0.7) + delta;
        if (novaPausa < 0) status('Cena com fala: a duração mínima é o tempo da fala.', 4000);
        c.pausa = r2(Math.max(0, novaPausa));
      } else c.duracao = r2(Math.max(0.5, nova));
      mudou(true, true);
    } });
}

/* ---------- textos e efeitos ---------- */
function arrastarTexto(e, el, c, i, t, T, pps) {
  if (arrastarGrupo(e, el, { tipo: 'texto', obj: t }, pps)) return;
  const g = geomTexto(c, i, t, T), pts = pontosIma(T, { obj: t }); let ini = g.ini;
  arrastar(e, el, {
    mover: (dx, dy, ev) => { ini = Math.max(0, Math.min(T.total - 0.3, imaBloco(g.ini + dx / pps, g.dur, pts, pps, ev))); el.style.left = ini * pps + 'px'; },
    fim: moveu => {
      if (!moveu) { selecionarItem({ tipo: 'texto', obj: t }, i); return; }
      const j = cenaEm(ini, T);
      if (j !== i) { c.textos.splice(c.textos.indexOf(t), 1); D.cenas[j].textos.push(t); }
      t.em = r2(Math.max(0, ini - T.cenas[j].ini)); SEL = j; MULTI = []; SELITEM = { tipo: 'texto', obj: t }; mudou(true, true);
    } });
}
function redimTexto(e, el, c, i, t, T, pps, lado) {
  const g = geomTexto(c, i, t, T), a = T.cenas[i], pts = pontosIma(T, { obj: t }); let ini = g.ini, fim = g.ini + g.dur;
  arrastar(e, el.querySelector('.alca.' + lado), { marca: el,
    mover: (dx, dy, ev) => {
      if (lado === 'dir') fim = Math.min(a.ini + a.dur, Math.max(g.ini + 0.2, ima(g.ini + g.dur + dx / pps, pts, pps, ev)));
      else ini = Math.min(g.ini + g.dur - 0.2, Math.max(a.ini, ima(g.ini + dx / pps, pts, pps, ev)));
      el.style.left = ini * pps + 'px'; el.style.width = Math.max(6, (fim - ini) * pps - 2) + 'px';
    },
    fim: moveu => {
      if (!moveu) { selecionarItem({ tipo: 'texto', obj: t }, i); return; }
      t.em = r2(ini - a.ini); t.duracao = r2(fim - ini); MULTI = []; SELITEM = { tipo: 'texto', obj: t }; mudou(true, true);
    } });
}
function arrastarSfx(e, el, c, i, ef, T, pps) {
  if (arrastarGrupo(e, el, { tipo: 'sfx', obj: ef }, pps)) return;
  const ini0 = T.cenas[i].ini + (ef.em ?? 0), pts = pontosIma(T); let ini = ini0;
  arrastar(e, el, {
    mover: (dx, dy, ev) => { ini = Math.max(0, Math.min(T.total - 0.1, ima(ini0 + dx / pps, pts, pps, ev))); el.style.left = ini * pps + 'px'; },
    fim: moveu => {
      if (!moveu) { selecionarItem({ tipo: 'sfx', obj: ef }, i); return; }
      const j = cenaEm(ini, T);
      if (j !== i) { c.sfx.splice(c.sfx.indexOf(ef), 1); D.cenas[j].sfx.push(ef); }
      ef.em = r2(Math.max(0, ini - T.cenas[j].ini)); SEL = j; MULTI = []; SELITEM = { tipo: 'sfx', obj: ef }; mudou(true, true);
    } });
}

/* ---------- clipes das trilhas extras ---------- */
function reancorar(k, t, T) {
  t = Math.max(0, t);
  if (k.ancora) { const j = cenaEm(t, T); k.ancora = D.cenas[j]._id; k.em = r2(Math.max(0, t - T.cenas[j].ini)); }
  else k.em = r2(t);
}
function arrastarClipe(e, el, k, tr, T, pps) {
  if (arrastarGrupo(e, el, { tipo: 'clipe', obj: k }, pps)) return;
  const g = geomClipe(k, tr, T), pts = pontosIma(T, { obj: k }); let ini = g.ini, alvoTr = tr;
  const linhas = [...$('#tlArea').querySelectorAll('.faixa[data-ti]')];
  const limpar = () => linhas.forEach(f => f.classList.remove('alvo-drop'));
  arrastar(e, el, {
    mover: (dx, dy, ev) => {
      ini = Math.max(0, Math.min(T.total - 0.1, imaBloco(g.ini + dx / pps, g.dur, pts, pps, ev))); el.style.left = ini * pps + 'px';
      alvoTr = tr;
      linhas.forEach(f => {
        const r = f.getBoundingClientRect(), trf = D.trilhas[Number(f.dataset.ti)];
        const dentro = ev.clientY >= r.top && ev.clientY < r.bottom && trf.tipo === tr.tipo && !trf.bloqueada;
        if (dentro) alvoTr = trf; f.classList.toggle('alvo-drop', dentro && trf !== tr);
      });
    },
    fim: moveu => {
      limpar();
      if (!moveu) { selecionarItem({ tipo: 'clipe', obj: k }); return; }
      reancorar(k, ini, T);
      if (alvoTr !== tr) { tr.clipes.splice(tr.clipes.indexOf(k), 1); alvoTr.clipes.push(k); SELTR = D.trilhas.indexOf(alvoTr); }
      MULTI = []; SELITEM = { tipo: 'clipe', obj: k }; ABA = 'trilhas'; mudou(true, true);
    } });
}
function aparaClipe(e, el, k, tr, T, pps, lado, midia) {
  const g = geomClipe(k, tr, T), pts = pontosIma(T, { obj: k }), c0 = k.corte ? k.corte[0] : 0;
  const maxDur = Math.max(0.1, T.total - g.ini); let ini = g.ini, dur = g.dur;
  arrastar(e, el.querySelector('.alca.' + lado), { marca: el,
    mover: (dx, dy, ev) => {
      if (lado === 'dir') {
        const fim = ima(g.ini + g.dur + dx / pps, pts, pps, ev);
        dur = Math.min(Math.max(0.1, fim - g.ini), g.nat != null ? g.nat : maxDur);
      } else {
        let d = ima(g.ini + dx / pps, pts, pps, ev) - g.ini;
        d = Math.max(Math.min(d, g.dur - 0.1), midia ? Math.max(-c0, -g.ini) : -g.ini);
        ini = g.ini + d; dur = g.dur - d;
      }
      el.style.left = ini * pps + 'px'; el.style.width = Math.max(6, dur * pps - 2) + 'px';
    },
    fim: moveu => {
      if (!moveu) { selecionarItem({ tipo: 'clipe', obj: k }); return; }
      if (lado === 'esq') { if (midia) k.corte = [r2(c0 + (ini - g.ini)), k.corte ? k.corte[1] : null]; reancorar(k, ini, T); }
      k.duracao = r2(dur); MULTI = []; SELITEM = { tipo: 'clipe', obj: k }; ABA = 'trilhas'; mudou(true, true);
    } });
}
function ligarDrop(f, tipo, tr, tt) {
  f.addEventListener('dragover', e => { if (DRAGMIDIA && aceitaMidia(tipo === 'cena' ? 'camada' : tipo, tipoMidia(DRAGMIDIA))) { e.preventDefault(); f.classList.add('alvo-drop'); } });
  f.addEventListener('dragleave', () => f.classList.remove('alvo-drop'));
  f.addEventListener('drop', e => {
    e.preventDefault(); f.classList.remove('alvo-drop');
    const arq = DRAGMIDIA || e.dataTransfer.getData('text/plain'); DRAGMIDIA = null;
    if (arq && tipoMidia(arq)) soltarMidia(tipo, tr, arq, tt(e));
  });
}
function soltarMidia(tipo, tr, arq, t) {
  const T = calcular(); t = Math.max(0, Math.min(t, T.total - 0.1));
  if (tipo === 'cena') {
    const j = cenaEm(t, T), a = T.cenas[j]; const idx = t < a.ini + a.dur / 2 ? j : j + 1;
    D.cenas.splice(idx, 0, normCena(tipoMidia(arq) === 'video' ? { video: arq } : { imagem: arq }));
    SEL = idx; SELITEM = null; ABA = 'cena'; mudou(true, true); return;
  }
  addClipe(tr, arq, t);
}
function addClipe(tr, arq, t) {
  if (tr.bloqueada) { status('Trilha bloqueada: destrave no cadeado do rótulo para adicionar clipes.', 4500); return; }
  const T = calcular(); const k = normClipe({ arquivo: arq });
  const j = cenaEm(Math.max(0, t), T); k.ancora = D.cenas[j]?._id ?? null; k.em = r2(Math.max(0, t - (T.cenas[j]?.ini ?? 0)));
  tr.clipes.push(k); SELTR = D.trilhas.indexOf(tr); MULTI = []; SELITEM = { tipo: 'clipe', obj: k }; ABA = 'trilhas'; mudou(true, true);
}
function adicionarNoCursor(arq) {
  const m = tipoMidia(arq); if (!m) return;
  let tr = D.trilhas[SELTR];
  if (!tr || !aceitaMidia(tr.tipo, m) || tr.bloqueada) tr = D.trilhas.find(x => aceitaMidia(x.tipo, m) && !x.bloqueada);
  if (!tr) { tr = normTrilha({ tipo: m === 'audio' ? 'audio' : 'camada', nome: m === 'audio' ? `Áudio ${D.trilhas.length + 1}` : `Camada ${D.trilhas.length + 1}` }, D.cenas); D.trilhas.push(tr); }
  addClipe(tr, arq, CURSOR);
}
function novaTrilha(tipo) {
  if (!D.cenas.length) { avisar('Adicione ao menos uma cena antes de criar trilhas.'); return; }
  const n = D.trilhas.filter(t => t.tipo === tipo).length + 1;
  D.trilhas.push(normTrilha({ tipo, nome: `${tipo === 'audio' ? 'Áudio' : 'Camada'} ${n}` }, D.cenas));
  SELTR = D.trilhas.length - 1; SELITEM = null; ABA = 'trilhas'; mudou(true, true);
}
function removerTrilha(ti) {
  const tr = D.trilhas[ti]; if (!tr) return;
  if (tr.bloqueada) { status('Trilha bloqueada: destrave no cadeado do rótulo para removê-la.', 4500); return; }
  if (tr.clipes.length && !confirm(`Remover a trilha “${tr.nome || ti + 1}” e seus ${tr.clipes.length} clipe(s)?`)) return;
  D.trilhas.splice(ti, 1); SELTR = Math.max(0, Math.min(SELTR, D.trilhas.length - 1)); SELITEM = null; mudou(true, true);
}

