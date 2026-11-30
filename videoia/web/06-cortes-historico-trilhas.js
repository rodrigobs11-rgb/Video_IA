'use strict';
/* ---------- transição: popover ---------- */
function fecharPop() { $('#pop')?.remove(); document.removeEventListener('pointerdown', fecharPopFora, true); }
function fecharPopFora(e) { if (!e.target.closest('#pop')) fecharPop(); }
function abrirTransicao(i, ancora) {
  fecharPop(); const c = D.cenas[i];
  const sel = h('select', { size: Math.min(10, OP.transicoes.length + 1) },
    [['', `(padrão: ${D.transicao || preset().transicao || 'fade'})`], ...OP.transicoes.map(x => [x, x])].map(([v, r]) => h('option', { value: v }, r)));
  sel.value = c.transicao || '';
  sel.addEventListener('change', () => { c.transicao = sel.value; fecharPop(); mudou(false, true); });
  const pop = h('div', { id: 'pop' }, h('div', { class: 'nota', style: { marginBottom: '6px' } }, `Transição para a cena ${i + 1}`), sel);
  document.body.append(pop);
  const r = ancora.getBoundingClientRect();
  pop.style.left = Math.max(8, Math.min(innerWidth - pop.offsetWidth - 8, r.left - 20)) + 'px';
  pop.style.top = Math.max(8, r.top - pop.offsetHeight - 8) + 'px';
  sel.focus(); setTimeout(() => document.addEventListener('pointerdown', fecharPopFora, true), 0);
}

/* ---------- cortar (dividir) ---------- */
function cortar() {
  if (!D.cenas.length) return;
  const T = calcular(), t = CURSOR;
  if (SELITEM?.tipo === 'clipe') {
    const k = SELITEM.obj, tr = trilhaDoClipe(k), g = geomClipe(k, tr, T);
    if (tr.bloqueada) { avisoTrava(); return; }
    if (t > g.ini + 0.1 && t < g.ini + g.dur - 0.1) { dividirClipe(k, tr, g, t, T); return; }
  }
  const i = cenaEm(t, T), a = T.cenas[i], rel = t - a.ini;
  if (rel < 0.2 || rel > a.dur - 0.2) { status('Clique na régua para posicionar o cursor dentro de uma cena, longe das bordas, e corte de novo.', 6000); return; }
  dividirCena(i, rel, T);
}
function dividirClipe(k, tr, g, t, T) {
  const rel = t - g.ini, b = JSON.parse(JSON.stringify(k)); b._id = PROX_ID++;
  const midia = !(tr.tipo === 'camada' && tipoMidia(k.arquivo) === 'imagem'), c0 = k.corte ? k.corte[0] : 0;
  if (midia) b.corte = [r2(c0 + rel), k.corte ? k.corte[1] : null];
  b.duracao = k.duracao != null ? r2(Math.max(0.1, g.dur - rel)) : null; b.fade_in = null;
  k.duracao = r2(rel); k.fade_out = null;
  reancorar(b, t, T); tr.clipes.splice(tr.clipes.indexOf(k) + 1, 0, b);
  MULTI = []; SELITEM = { tipo: 'clipe', obj: b }; mudou(true, true);
}
function dividirCena(i, rel, T) {
  const c = D.cenas[i], a = T.cenas[i];
  const b = normCena(JSON.parse(JSON.stringify(exportCena(c))));
  if (nFalas(c)) { status('Cena com falas por personagem: para dividir, mova algumas falas para uma nova cena.', 6000); return; }
  if (c.narracao.trim()) {
    const pal = [...c.narracao.matchAll(/\S+/g)];
    if (pal.length < 2) { status('A cena tem uma palavra só: não dá para dividir a fala.', 5000); return; }
    const k = Math.min(pal.length - 1, Math.max(1, Math.round((rel - a.lead) / Math.max(0.2, a.fala) * pal.length)));
    const corte = pal[k].index; const txt = c.narracao;
    c.narracao = txt.slice(0, corte).trim(); b.narracao = txt.slice(corte).trim(); c.pausa = 0.15;
  } else {
    const vel = c.velocidade_video || 1;
    if (c.video) { const c0 = c.corte[0] ?? 0, fim0 = c.corte[1]; c.corte = [c0, r2(c0 + rel * vel)]; b.corte = [r2(c0 + rel * vel), fim0]; }
    c.duracao = r2(rel); b.duracao = r2(a.dur - rel);
  }
  b.textos = []; b.sfx = []; b.musica = ''; b.ambiente = ''; b.transicao = 'corte';
  const ficaT = [], ficaS = [];
  c.textos.forEach(t => { if ((t.em ?? 0.3) >= rel) { t.em = r2(Math.max(0, (t.em ?? 0.3) - rel)); b.textos.push(t); } else ficaT.push(t); });
  c.sfx.forEach(s => { if ((s.em ?? 0) >= rel) { s.em = r2(Math.max(0, (s.em ?? 0) - rel)); b.sfx.push(s); } else ficaS.push(s); });
  c.textos = ficaT; c.sfx = ficaS;
  D.trilhas.forEach(tr => tr.clipes.forEach(k => { if (k.ancora === c._id && k.em >= rel) { k.ancora = b._id; k.em = r2(k.em - rel); } }));
  D.cenas.splice(i + 1, 0, b); THUMB[b._id] = THUMB[c._id]; SEL = i; SELITEM = null;
  mudou(true, true); status(`Cena ${i + 1} dividida em duas.`, 3000);
}
function excluirItem() {
  const g = grupo(); if (!g.length) return false;
  const livres = g.filter(x => !travado(x));
  if (!livres.length) { avisoTrava(); return true; }
  livres.forEach(it => {
    if (it.tipo === 'clipe') { const tr = trilhaDoClipe(it.obj); if (tr) tr.clipes.splice(tr.clipes.indexOf(it.obj), 1); }
    else D.cenas.forEach(c => { const arr = it.tipo === 'texto' ? c.textos : c.sfx; const p = arr.indexOf(it.obj); if (p >= 0) arr.splice(p, 1); });
  });
  if (livres.length < g.length) status(`${g.length - livres.length} clipe(s) em trilha bloqueada não foram apagados.`, 4500);
  MULTI = []; SELITEM = null; mudou(true, true); return true;
}
function existe(x) {
  return x.tipo === 'clipe' ? !!trilhaDoClipe(x.obj) : D.cenas.some(c => (x.tipo === 'texto' ? c.textos : c.sfx).includes(x.obj));
}
function grupo() {   // itens selecionados: o principal (SELITEM) mais os marcados com Shift/Ctrl+clique
  if (!SELITEM) return [];
  const g = MULTI.filter(existe);
  return g.some(x => x.obj === SELITEM.obj) ? g : [SELITEM];
}
const avisoTrava = () => status('Trilha bloqueada: destrave no cadeado do rótulo para mexer nos clipes.', 4500);
const travado = x => x.tipo === 'clipe' && !!trilhaDoClipe(x.obj)?.bloqueada;
function selecionarItem(it, cenaIdx) {
  if (ULTMOD) {
    const g = grupo(), p = g.findIndex(x => x.obj === it.obj);
    if (p >= 0) g.splice(p, 1); else g.push(it);
    MULTI = g; SELMARC = null; SELITEM = g.length ? g[g.length - 1] : null;
    if (g.length > 1) status(`${g.length} itens selecionados: Delete apaga, Ctrl+C/X copia ou recorta, Ctrl+D duplica, vírgula e ponto movem. Clique sem Shift para voltar a um só.`, 5000);
    if (SELITEM) { if (SELITEM.tipo === 'clipe') { ABA = 'trilhas'; SELTR = Math.max(0, D.trilhas.findIndex(t => t.clipes.includes(SELITEM.obj))); } else ABA = 'cena'; }
    redesenhar(true); return;
  }
  MULTI = []; SELITEM = it; SELMARC = null;
  if (it.tipo === 'clipe') { ABA = 'trilhas'; SELTR = Math.max(0, D.trilhas.findIndex(t => t.clipes.includes(it.obj))); }
  else { ABA = 'cena'; if (cenaIdx != null && cenaIdx >= 0) SEL = cenaIdx; }
  redesenhar(true);
}

/* ---------- histórico (desfazer / refazer) ---------- */
function registrar(forcar) {
  const s = JSON.stringify(D); if (s === ULT) return;
  const agora = Date.now();
  if (ULT !== null && (forcar || agora - ULT_T > 800)) { HIST.push(ULT); if (HIST.length > 100) HIST.shift(); }
  REFAZ = []; ULT = s; ULT_T = agora;
}
function botoesHist() { const a = $('#btnDesfaz'), b = $('#btnRefaz'); if (a) a.disabled = !HIST.length; if (b) b.disabled = !REFAZ.length; }
function restaurar(s) {
  D = JSON.parse(s); SEL = Math.max(0, Math.min(SEL, D.cenas.length - 1)); SELITEM = null; SELTR = Math.max(0, Math.min(SELTR, D.trilhas.length - 1));
  invalidar(); redesenhar(true); agendarValidacao();
}
function desfazer() { if (!HIST.length) return; REFAZ.push(ULT); ULT = HIST.pop(); restaurar(ULT); status('Desfeito.', 1500); }
function refazer() { if (!REFAZ.length) return; HIST.push(ULT); ULT = REFAZ.pop(); restaurar(ULT); status('Refeito.', 1500); }

/* ---------- inspetor: trilhas ---------- */
async function enviarArquivos(arquivos) {
  let ok = 0;
  for (const f of arquivos) {
    status(`Enviando ${f.name}...`, 0);
    try {
      const r = await fetch('/api/enviar?nome=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { avisar(`${f.name}: ${j.erro || 'não foi possível enviar'}`); continue; }
      ok++;
    } catch (e) { avisar(`${f.name}: falha de conexão com o editor`); }
  }
  const o = await api('/api/opcoes');
  if (!o.erro) { OP.arquivos = o.arquivos; preencherListas(); desenharInspetor(); }
  status(ok ? `${ok} arquivo(s) enviado(s) para a pasta midia/ do projeto.` : '', ok ? 5000 : 1);
}
function inspTrilhas(box) {
  const arqs = (OP.arquivos || []).filter(a => tipoMidia(a));
  const bin = h('div', { class: 'midia-lista' }, arqs.length ? arqs.map(a => {
    const el = h('div', { class: 'midia-item', draggable: 'true', title: `${a} — arraste para uma trilha da linha do tempo ou clique para adicionar no cursor` }, `${ICONE[tipoMidia(a)]} ${a}`);
    el.addEventListener('dragstart', e => { DRAGMIDIA = a; e.dataTransfer.setData('text/plain', a); e.dataTransfer.effectAllowed = 'copy'; });
    el.addEventListener('dragend', () => { DRAGMIDIA = null; });
    el.addEventListener('click', () => adicionarNoCursor(a));
    return el;
  }) : h('p', { class: 'nota' }, 'Nenhum arquivo de imagem, vídeo ou áudio na pasta do projeto.'));
  const doSO = ev => [...(ev.dataTransfer?.types || [])].includes('Files') && !DRAGMIDIA;   // arquivo vindo do computador
  bin.addEventListener('dragover', ev => { if (doSO(ev)) { ev.preventDefault(); bin.classList.add('alvo-arq'); } });
  bin.addEventListener('dragleave', () => bin.classList.remove('alvo-arq'));
  bin.addEventListener('drop', ev => { if (!doSO(ev)) return; ev.preventDefault(); bin.classList.remove('alvo-arq'); const fs = [...ev.dataTransfer.files]; if (fs.length) enviarArquivos(fs); });
  box.append(
    secao('Mídia do projeto',
      h('p', { class: 'nota' }, 'Arraste um arquivo para uma trilha (ou para a trilha “Cenas”, para criar uma cena nova). Clicar adiciona no cursor.'),
      bin, h('input', { type: 'file', id: 'entArq', multiple: 'true', hidden: true, accept: 'image/*,video/*,audio/*',
        onchange: ev => { const fs = [...ev.target.files]; ev.target.value = ''; if (fs.length) enviarArquivos(fs); } }),
      h('button', { class: 'btn pequeno', style: { marginTop: '8px', marginRight: '6px' }, title: 'Copia para a pasta midia/ do projeto (ou solte arquivos do seu computador sobre a lista)', onclick: () => $('#entArq').click() }, '⬆ enviar arquivo'),
      h('button', { class: 'btn pequeno', style: { marginTop: '8px' }, onclick: async () => { const r = await api('/api/opcoes'); if (!r.erro) { OP.arquivos = r.arquivos; desenharInspetor(); status('Lista atualizada.', 2000); } } }, '↻ atualizar lista')),
    secao('Trilhas',
      h('div', { style: { display: 'flex', gap: '6px', margin: '8px 0' } },
        h('button', { class: 'btn pequeno', onclick: () => novaTrilha('audio') }, '+ Trilha de áudio'),
        h('button', { class: 'btn pequeno', onclick: () => novaTrilha('camada') }, '+ Camada (logo, PiP)')),
      ...(D.trilhas.length ? D.trilhas.map((tr, ti) => h('div', { class: 'cartao' + (ti === SELTR ? ' atual' : ''), onclick: () => { if (SELTR !== ti) { SELTR = ti; desenharTimeline(); document.querySelectorAll('#conteudoInsp .cartao').forEach((c, k) => c.classList.toggle('atual', k === ti)); } } },
        h('div', { class: 'topo' }, `${tr.tipo === 'audio' ? '🔊 áudio' : '🖼 camada'} · ${tr.clipes.length} clipe(s)`,
          h('button', { class: 'btn pequeno perigo', onclick: ev => { ev.stopPropagation(); removerTrilha(ti); } }, 'remover')),
        h('div', { class: 'par' }, campo('Nome', entrada(tr, 'nome', { ph: `${tr.tipo === 'audio' ? 'Áudio' : 'Camada'} ${ti + 1}` })),
          tr.tipo === 'audio' ? campo('Volume', numero(tr, 'volume', { min: 0, max: 4, step: 0.1, ph: '1' })) : h('span')),
        linhaChk('Mudo (não entra no vídeo)', caixa(tr, 'mudo')),
        linhaChk('Solo (só as trilhas em solo entram no vídeo)', caixa(tr, 'solo')),
        linhaChk('Bloqueada (impede mexer nos clipes)', caixa(tr, 'bloqueada')),
        ...tr.clipes.map(k => h('div', { class: 'item-clipe' + (grupo().some(x => x.obj === k) ? ' sel' : ''), onclick: ev => { ev.stopPropagation(); selecionarItem({ tipo: 'clipe', obj: k }); } }, nomeArq(k.arquivo))))) :
        [h('p', { class: 'nota' }, 'Sem trilhas extras. Crie uma para adicionar música de fundo, ambiente, narração extra, logotipo ou vídeo em janela.')])),
  );
  if (SELITEM?.tipo === 'clipe') box.append(secao('Clipe selecionado', ...inspClipe(SELITEM.obj)));
}
function inspClipe(k) {
  const tr = trilhaDoClipe(k); if (!tr) return [h('p', { class: 'vazio' }, 'Clipe não encontrado.')];
  const T = calcular();
  const ancoras = [['', 'Tempo absoluto (desde o início do vídeo)'], ...D.cenas.map((c, i) => [String(c._id), `Cena ${i + 1} — ${resumo(c).slice(0, 28)}`])];
  const selAnc = h('select', {}, ancoras.map(([v, r]) => h('option', { value: v }, r))); selAnc.value = k.ancora ? String(k.ancora) : '';
  selAnc.addEventListener('change', () => {
    const abs = geomClipe(k, tr, calcular()).ini; k.ancora = selAnc.value ? Number(selAnc.value) : null;
    const j = k.ancora ? D.cenas.findIndex(c => c._id === k.ancora) : -1; k.em = r2(Math.max(0, abs - (j >= 0 ? T.cenas[j].ini : 0))); mudou(true, true);
  });
  const lista = (OP.arquivos || []).filter(a => aceitaMidia(tr.tipo, tipoMidia(a))); if (!lista.includes(k.arquivo)) lista.unshift(k.arquivo);
  const selArq = h('select', {}, lista.map(a => h('option', { value: a }, a))); selArq.value = k.arquivo;
  selArq.addEventListener('change', () => { k.arquivo = selArq.value; mudou(true); });
  const imagem = tr.tipo === 'camada' && tipoMidia(k.arquivo) === 'imagem';
  const cr = { get ini() { return k.corte ? k.corte[0] : null; }, set ini(v) { k.corte = [v ?? 0, k.corte ? k.corte[1] : null]; },
    get fim() { return k.corte ? k.corte[1] : null; }, set fim(v) { k.corte = [k.corte ? k.corte[0] : 0, v]; } };
  const g = geomClipe(k, tr, T); const out = [
    campo('Arquivo', selArq),
    campo('Ancorado em', selAnc, 'Presos a uma cena, os clipes acompanham a cena quando ela muda de lugar ou de duração.'),
    h('div', { class: 'par' }, campo('Começa em (s)', numero(k, 'em', { min: 0 }), `na linha do tempo: ${fmt(g.ini)}`), campo('Duração (s)', numero(k, 'duracao', { min: 0.1, ph: 'até o fim' }), `agora: ${fmtD(g.dur)}`)),
    ...(imagem ? [] : [h('div', { class: 'par' }, campo('Corte: início (s)', numero(cr, 'ini', { min: 0, ph: '0' })), campo('Corte: fim (s)', numero(cr, 'fim', { min: 0, ph: 'fim do arquivo' })))]),
    h('div', { class: 'par' }, campo('Fade in (s)', numero(k, 'fade_in', { min: 0, max: 30, step: 0.1, ph: '0' })), campo('Fade out (s)', numero(k, 'fade_out', { min: 0, max: 30, step: 0.1, ph: '0' }))),
  ];
  if (tr.tipo === 'audio') out.push(
    campo('Volume do clipe', numero(k, 'volume', { min: 0, max: 4, step: 0.1, ph: '1' })),
    linhaChk('Repetir (loop) até o fim da duração', caixa(k, 'repetir')),
    linhaChk('Abaixar a música e a voz quando este clipe tocar (ducking)', caixa(k, 'duck')));
  else out.push(
    h('div', { class: 'par' }, campo('Posição', selecao(k, 'posicao', lista_(OP.posicoes_camada || [], '(topo_dir)'))), campo('Tamanho (0–1)', numero(k, 'tamanho', { min: 0.02, max: 1, step: 0.05, ph: '0.25' }))),
    h('div', { class: 'par' }, campo('x do centro (0–1)', numero(k, 'x', { min: 0, max: 1, step: 0.05, ph: 'da posição' })), campo('y do centro (0–1)', numero(k, 'y', { min: 0, max: 1, step: 0.05, ph: 'da posição' }))),
    campo('Opacidade (0–1)', numero(k, 'opacidade', { min: 0, max: 1, step: 0.05, ph: '1' })));
  out.push(h('div', { style: { display: 'flex', gap: '6px', margin: '10px 0' } },
    h('button', { class: 'btn pequeno', onclick: cortar, title: 'Divide o clipe no cursor (S)' }, '✂ Dividir no cursor'),
    h('button', { class: 'btn pequeno perigo', onclick: excluirItem }, 'Remover clipe')));
  if (tr.bloqueada) return [h('p', { class: 'nota' }, '🔒 Trilha bloqueada: os campos abaixo ficam só para leitura. Destrave no cadeado do rótulo da trilha.'),
    h('fieldset', { disabled: true, style: { border: '0', padding: '0', margin: '0', minWidth: '0' } }, ...out)];
  return out;
}
const lista_ = (arr, vazio) => [['', vazio], ...arr.map(v => [v, v])];

