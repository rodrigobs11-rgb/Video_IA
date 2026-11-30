'use strict';
/* ---------- navegação: cursor, reprodução, zoom ---------- */
function seguir(x) {   // rola a linha do tempo só se `x` (px na área) sair da parte visível
  const c = $('#tlCorpo'), vis = c.clientWidth - 100;
  if (x < c.scrollLeft || x > c.scrollLeft + vis - 30) c.scrollLeft = Math.max(0, x - vis * 0.25);
}
function moverCursor(d) { definirCursor(r2(CURSOR + d), true); seguir(CURSOR * ppsAtual()); }
function irCursor(t) { definirCursor(t, true); seguir(CURSOR * ppsAtual()); }
function irCena(d) {
  if (!D.cenas.length) return;
  const T = calcular(); let j = cenaEm(CURSOR, T);
  if (d < 0 && CURSOR - T.cenas[j].ini > 0.05) d = 0;      // primeiro volta ao início da cena atual
  j = Math.max(0, Math.min(D.cenas.length - 1, j + d));
  irCursor(T.cenas[j].ini); if (j !== SEL) selecionar(j);
}
function definirZoom(novo, ancoraX) {
  const corpo = $('#tlCorpo'), sl = $('#zoomTl'), velho = PPS_ANT || ppsAtual();
  novo = Math.max(Number(sl.min), Math.min(Number(sl.max), novo));
  if (Math.abs(novo - velho) < 1e-6) { sl.value = velho; return; }
  const vis = corpo.clientWidth - 100, xc = CURSOR * velho - corpo.scrollLeft;
  // sem âncora explícita (mouse), o zoom fica preso ao cursor, se ele estiver à vista, ou ao centro da tela
  const ax = ancoraX != null ? ancoraX : (xc >= 0 && xc <= vis ? xc : vis / 2);   // x visível, sem contar os rótulos
  const t = (corpo.scrollLeft + ax) / velho;
  sl.value = novo; desenharTimeline();
  corpo.scrollLeft = Math.max(0, t * novo - ax);
}
function zoomNoCursor(fator) { definirZoom(ppsAtual() * fator); }
function ajustarZoom() {
  const corpo = $('#tlCorpo'), T = calcular(); if (!T.total) return;
  definirZoom((corpo.clientWidth - 100 - 90) / T.total, 0); corpo.scrollLeft = 0;
}
function atualizarBotaoTocar() { const pl = $('#player'), b = $('#btnTocar'); if (b) b.textContent = pl.paused ? '▶' : '⏸'; }
function tocarPausar() {
  if (!VIDEO || VELHO) { status('Gere uma prévia para reproduzir: a reprodução usa o vídeo gerado (qualquer alteração o deixa desatualizado).', 5000); return; }
  const pl = $('#player');
  if (!pl.paused) { pl.pause(); return; }
  if (MODO !== 'video') { MODO = 'video'; desenharPalco(); }
  const fim = pl.duration || calcular().total;
  pl.currentTime = (CURSOR >= fim - 0.05) ? 0 : CURSOR;
  pl.play().catch(() => { status('O navegador não deixou iniciar a reprodução.', 3000); });
}
function seguirReproducao() {   // enquanto toca, o cursor acompanha o vídeo
  const pl = $('#player'); QUADRO_TOCAR = 0; if (pl.paused) return;
  CURSOR = pl.currentTime; posCursor(); atualizarCabeca(); seguir(CURSOR * ppsAtual());
  QUADRO_TOCAR = requestAnimationFrame(seguirReproducao);
}

/* ---------- marcadores (só do editor: não mudam o vídeo, então não invalidam a prévia) ---------- */
function mudouMarc() { marcarSujo(true); registrar(true); desenharTimeline(); agendarValidacao(); }
function novoMarcador() {
  const T = calcular(); if (!T.total) return;
  const t = r2(Math.max(0, Math.min(CURSOR, T.total)));
  if (D.marcadores.some(m => Math.abs(m.em - t) < 0.05)) { status('Já existe um marcador aqui.', 2000); return; }
  const m = { _id: PROX_ID++, em: t, nome: '' }; D.marcadores.push(m); SELMARC = m; SELITEM = null;
  mudouMarc(); status(`Marcador em ${fmt(t)}. Duplo clique no marcador para dar um nome.`, 3500);
}
function marcadorSelecionado() { return (!SELITEM && SELMARC && D.marcadores.includes(SELMARC)) ? SELMARC : null; }
function excluirMarcador() {
  const m = marcadorSelecionado(); if (!m) return false;
  D.marcadores.splice(D.marcadores.indexOf(m), 1); SELMARC = null; mudouMarc(); return true;
}
function irMarcador(d) {
  const ms = [...D.marcadores].sort((a, b) => a.em - b.em);
  const alvo = d > 0 ? ms.find(m => m.em > CURSOR + 0.01) : [...ms].reverse().find(m => m.em < CURSOR - 0.01);
  if (!alvo) { status(d > 0 ? 'Não há marcador depois do cursor.' : 'Não há marcador antes do cursor.', 2000); return; }
  SELMARC = alvo; SELITEM = null; irCursor(alvo.em); desenharTimeline();
}

/* ---------- copiar, recortar, colar e duplicar itens ---------- */
const clonar = o => JSON.parse(JSON.stringify(o));
function iniItem(it, T) {
  if (it.tipo === 'clipe') return geomClipe(it.obj, trilhaDoClipe(it.obj), T).ini;
  const i = D.cenas.findIndex(c => (it.tipo === 'texto' ? c.textos : c.sfx).includes(it.obj));
  return it.tipo === 'texto' ? geomTexto(D.cenas[i], i, it.obj, T).ini : T.cenas[i].ini + (it.obj.em ?? 0);
}
function fimItem(it, T) {
  if (it.tipo === 'clipe') { const g = geomClipe(it.obj, trilhaDoClipe(it.obj), T); return g.ini + g.dur; }
  const i = D.cenas.findIndex(c => (it.tipo === 'texto' ? c.textos : c.sfx).includes(it.obj));
  return it.tipo === 'texto' ? (g => g.ini + g.dur)(geomTexto(D.cenas[i], i, it.obj, T)) : iniItem(it, T) + 0.5;
}
function copiarItem() {   // copia o grupo selecionado, guardando as posições relativas entre os itens
  const g = grupo(); if (!g.length) return false; const T = calcular();
  const itens = g.map(it => {
    const o = { tipo: it.tipo, dados: clonar(it.obj), t: iniItem(it, T) };
    if (it.tipo === 'clipe') { const tr = trilhaDoClipe(it.obj); o.trilha = tr.tipo; o.ti = D.trilhas.indexOf(tr); }
    return o;
  });
  AREA = { itens, t0: Math.min(...itens.map(x => x.t)) };
  return true;
}
function colar(t) {
  if (!AREA || !D.cenas.length) return false;
  const T = calcular(); t = Math.max(0, Math.min(t ?? CURSOR, T.total - 0.1));
  const novos = []; let travou = false, faltou = false;
  for (const a of AREA.itens) {
    const tt = Math.max(0, Math.min(T.total - 0.1, t + (a.t - AREA.t0))), j = cenaEm(tt, T), d = clonar(a.dados);
    if (a.tipo === 'clipe') {
      let tr = AREA.itens.length > 1 ? D.trilhas[a.ti] : D.trilhas[SELTR];
      if (!tr || tr.tipo !== a.trilha || tr.bloqueada) tr = D.trilhas.find(x => x.tipo === a.trilha && !x.bloqueada);
      if (!tr) { if (D.trilhas.some(x => x.tipo === a.trilha)) travou = true; else faltou = true; continue; }
      d._id = PROX_ID++; reancorar(d, tt, T); tr.clipes.push(d);
      SELTR = D.trilhas.indexOf(tr); ABA = 'trilhas'; novos.push({ tipo: 'clipe', obj: d });
    } else {
      d.em = r2(Math.max(0, tt - T.cenas[j].ini)); SEL = j; ABA = 'cena';
      (a.tipo === 'texto' ? D.cenas[j].textos : D.cenas[j].sfx).push(d); novos.push({ tipo: a.tipo, obj: d });
    }
  }
  if (!novos.length) { if (travou) avisoTrava(); else if (faltou) status('Crie uma trilha do mesmo tipo (áudio ou camada) para colar o clipe.', 5000); return false; }
  MULTI = novos.length > 1 ? novos : []; SELITEM = novos[novos.length - 1];
  mudou(true, true); return true;
}
function duplicarItem() {   // cola o grupo logo depois do seu fim, mantendo as posições relativas
  const g = grupo(); if (!g.length) return false;
  if (g.some(travado)) { avisoTrava(); return true; }
  const T = calcular(), guardada = AREA, fim = Math.max(...g.map(x => fimItem(x, T)));
  if (!copiarItem()) { AREA = guardada; return false; }
  const ok = colar(fim); AREA = guardada; return ok;
}
function empurrarItem(d, entre = false) {   // move o grupo selecionado (ou o marcador), em segundos; `entre`: textos e efeitos podem mudar de cena
  const mk = marcadorSelecionado();
  if (mk) { mk.em = r2(Math.max(0, Math.min(calcular().total, mk.em + d))); mudouMarc(); return true; }
  const todos = grupo(); if (!todos.length) return false;
  const g = todos.filter(x => !travado(x)); if (!g.length) { avisoTrava(); return true; }
  const T = calcular();
  g.forEach(it => {
    if (it.tipo === 'clipe') { const tr = trilhaDoClipe(it.obj); if (tr) reancorar(it.obj, Math.min(T.total - 0.1, geomClipe(it.obj, tr, T).ini + d), T); }
    else {
      const i = D.cenas.findIndex(c => (it.tipo === 'texto' ? c.textos : c.sfx).includes(it.obj)); if (i < 0) return;
      const min = it.tipo === 'texto' ? 0.3 : 0.1, em0 = it.obj.em ?? (it.tipo === 'texto' ? 0.3 : 0);
      if (!entre) {
        const max = Math.max(0, T.cenas[i].dur - min);
        it.obj.em = r2(Math.max(0, Math.min(max, em0 + d))); return;
      }
      const novo = Math.max(0, Math.min(T.total - min, T.cenas[i].ini + em0 + d)), j = cenaEm(novo, T);
      if (j !== i) { const lista = it.tipo === 'texto' ? 'textos' : 'sfx'; D.cenas[i][lista].splice(D.cenas[i][lista].indexOf(it.obj), 1); D.cenas[j][lista].push(it.obj); }
      it.obj.em = r2(Math.max(0, novo - T.cenas[j].ini));
    }
  });
  mudou(true, false); return true;
}

const ATALHOS = [
  ['Espaço', 'Reproduzir ou pausar a prévia gerada'],
  ['← e →', 'Mover o cursor 0,1 s (com Shift: 1 s)'],
  ['Home e End', 'Ir ao início ou ao fim do vídeo'],
  ['M', 'Marcar o ponto do cursor (arraste o marcador para mover, duplo clique para dar nome)'],
  ['Ctrl+← e Ctrl+→', 'Ir ao marcador anterior ou ao próximo'],
  ['Page Up e Page Down', 'Ir à cena anterior ou à próxima'],
  ['S', 'Cortar a cena (ou o clipe selecionado) no cursor'],
  ['Ctrl+C, Ctrl+X, Ctrl+V', 'Copiar, recortar e colar texto, efeito ou clipe no cursor'],
  ['Ctrl+D', 'Duplicar o item selecionado (sem item, duplica a cena)'],
  ['vírgula e ponto', 'Mover o item selecionado 0,1 s (com Shift: 1 s)'],
  ['Arrastar no vazio', 'Seleção por retângulo (Shift ou Ctrl soma); arrastar um item do grupo move todos (textos e efeitos mudam de cena)'],
  ['Shift ou Ctrl + clique', 'Selecionar vários itens (texto, efeito, clipe); Delete, copiar, recortar, duplicar e mover valem para o grupo'],
  ['Delete', 'Remover o item selecionado (sem item, exclui a cena)'],
  ['Ctrl+Z, Ctrl+Shift+Z', 'Desfazer e refazer'],
  ['+, − e 0', 'Aumentar, diminuir e ajustar o zoom (Ctrl + roda do mouse também)'],
  ['Alt ao arrastar', 'Desliga o ímã'],
  ['Ctrl+S', 'Salvar'],
  ['?', 'Abrir esta lista'],
];
function abrirAtalhos() {
  $('#atalhosCorpo').replaceChildren(h('table', {}, ATALHOS.map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {}, b)))));
  const d = $('#dlgAtalhos'); if (!d.open) d.showModal();
}

