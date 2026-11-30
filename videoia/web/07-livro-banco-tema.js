'use strict';
/* ====================== importar livro (módulo 2) ====================== */
let LV = { caps: [], sel: new Set(), res: null, desc: {} };
function abrirLivro() {
  LV = { caps: [], sel: new Set(), res: null, desc: {} }; $('#livroTitulo').textContent = 'Importar livro ou capítulo';
  const arqs = OP.textos || [];
  const selArq = h('select', { id: 'livroArq' }, [['', arqs.length ? '— escolha um arquivo da pasta do projeto —' : '(nenhum livro na pasta do projeto — cole o texto)'],
    ...arqs.map(a => [a, a]), ['__colar', 'Colar texto…']].map(([v, r]) => h('option', { value: v }, r)));
  const txt = h('textarea', { id: 'livroTxt', rows: 7, placeholder: 'Cole aqui o capítulo ou o livro inteiro…' }); txt.hidden = true;
  selArq.addEventListener('change', () => { txt.hidden = selArq.value !== '__colar'; lerCapitulos(); });
  txt.addEventListener('change', lerCapitulos);
  const pal = h('input', { id: 'livroPal', type: 'range', min: 20, max: 90, step: 5, value: 45 }); const palRot = h('span', { class: 'nota' });
  const atualizaPal = () => { palRot.textContent = `${pal.value} palavras ≈ ${Math.round(pal.value / 2.6 + 1.1)} s por cena`; };
  pal.addEventListener('input', atualizaPal); atualizaPal();
  const estilo = h('input', { id: 'livroEstilo', type: 'text', placeholder: 'ex.: aquarela, cores suaves (vazio = ilustração cinematográfica)' });
  const corpo = $('#livroCorpo'); corpo.replaceChildren(
    campo('Fonte', selArq, 'Aceita .txt, .md, .docx, .epub e .pdf. Coloque o arquivo na pasta do projeto e clique em Atualizar, ou cole o texto.'),
    txt, h('div', { id: 'livroCaps' }),
    campo('Tamanho das cenas', h('div', { class: 'linha' }, pal, palRot)),
    campo('Estilo visual', estilo),
    h('div', { class: 'linha' }, h('button', { class: 'btn primario', id: 'livroGerar', onclick: () => gerarLivro() }, 'Criar cenas e storyboard'),
      h('button', { class: 'btn pequeno', onclick: async () => { const r = await api('/api/opcoes'); if (!r.erro) { OP.textos = r.textos; abrirLivro(); } } }, '↻ atualizar lista de arquivos')),
    h('div', { id: 'livroRes' }));
  const d = $('#dlgLivro'); if (!d.open) d.showModal();
}
function fonteLivro() {
  const v = $('#livroArq').value;
  if (v === '__colar') { const t = $('#livroTxt').value; return t.trim() ? { texto: t } : null; }
  return v ? { arquivo: v } : null;
}
async function lerCapitulos() {
  const box = $('#livroCaps'); LV.caps = []; LV.sel = new Set(); LV.res = null; $('#livroRes').replaceChildren();
  const f = fonteLivro(); if (!f) { box.replaceChildren(); return; }
  box.replaceChildren(h('p', { class: 'nota' }, 'Lendo o texto…'));
  const r = await api('/api/importar', { ...f, acao: 'capitulos' });
  if (r.erro) { box.replaceChildren(h('p', { class: 'erro-txt' }, r.erro)); return; }
  LV.caps = r.capitulos; if (LV.caps.length === 1) LV.sel.add(LV.caps[0].indice);
  desenharCaps();
}
function desenharCaps() {
  const box = $('#livroCaps'); if (!LV.caps.length) { box.replaceChildren(); return; }
  const total = LV.caps.reduce((n, c) => n + c.palavras, 0);
  box.replaceChildren(
    h('div', { class: 'linha' }, h('span', { class: 'rot', style: { fontWeight: 600 } }, `${LV.caps.length} capítulo(s) · ${total.toLocaleString('pt-BR')} palavras`),
      LV.caps.length > 1 ? h('button', { class: 'btn pequeno', onclick: () => { LV.sel = new Set(LV.sel.size === LV.caps.length ? [] : LV.caps.map(c => c.indice)); desenharCaps(); } }, 'marcar/desmarcar todos') : null),
    h('div', { class: 'caps' }, LV.caps.map(c => h('div', { class: 'cap' + (LV.sel.has(c.indice) ? ' sel' : ''), 'data-cap': c.indice,
      onclick: () => { LV.sel.has(c.indice) ? LV.sel.delete(c.indice) : LV.sel.add(c.indice); desenharCaps(); } },
      h('span', {}, `${c.indice}. ${c.titulo}`), h('span', { class: 'n' }, `${c.palavras} palavras`)))));
}
async function gerarLivro() {
  const f = fonteLivro(); const res = $('#livroRes');
  if (!f) { res.replaceChildren(h('p', { class: 'erro-txt' }, 'Escolha um arquivo ou cole o texto primeiro.')); return; }
  if (!LV.sel.size) { res.replaceChildren(h('p', { class: 'erro-txt' }, 'Marque pelo menos um capítulo da lista.')); return; }
  res.replaceChildren(h('p', { class: 'nota' }, 'Separando as cenas…'));
  const r = await api('/api/importar', { ...f, acao: 'roteiro', capitulo: [...LV.sel].sort((a, b) => a - b).join(','),
    palavras: Number($('#livroPal').value), estilo: $('#livroEstilo').value, personagens: LV.desc });
  if (r.erro) { res.replaceChildren(h('p', { class: 'erro-txt' }, r.erro)); return; }
  LV.res = r;
  const m = Math.floor(r.duracao / 60), sg = Math.round(r.duracao % 60);
  const pers = r.personagens.length ? h('div', {},
    h('p', { class: 'nota' }, 'Personagens encontrados. Descreva a aparência de cada um para que os prompts os mantenham coerentes (depois clique em “Refazer com as descrições”).'),
    h('div', { class: 'pers' }, r.personagens.map(n => [h('span', {}, n),
      (() => { const i = h('input', { type: 'text', placeholder: 'ex.: mulher jovem, cabelo ruivo, casaco azul', value: LV.desc[n] || '' }); i.addEventListener('input', () => { LV.desc[n] = i.value; }); return i; })()])),
    h('button', { class: 'btn pequeno', style: { marginTop: '8px' }, onclick: () => gerarLivro() }, 'Refazer com as descrições')) : null;
  res.replaceChildren(
    h('p', { style: { margin: 0, fontWeight: 600 } }, `${r.cenas} cenas · cerca de ${m}:${String(sg).padStart(2, '0')} de vídeo`),
    pers, h('div', { id: 'livroSb' }, r.storyboard),
    h('div', { class: 'linha' },
      h('button', { class: 'btn primario', id: 'livroSubst', onclick: () => aplicarLivro('substituir') }, 'Usar no projeto (substituir as cenas)'),
      h('button', { class: 'btn', id: 'livroAdd', onclick: () => aplicarLivro('adicionar') }, 'Adicionar ao final'),
      h('button', { class: 'btn', onclick: baixarStoryboard }, 'Baixar storyboard (.md)')));
}
function baixarStoryboard() {
  if (!LV.res) return;
  const a = h('a', { href: URL.createObjectURL(new Blob([LV.res.storyboard], { type: 'text/markdown;charset=utf-8' })), download: 'storyboard.md' });
  document.body.append(a); a.click(); a.remove();
}
function aplicarLivro(modo) {
  if (!LV.res) return;
  const dd = LV.res.dados;
  if (modo === 'substituir') {
    if (D.cenas.length && !confirm(`Substituir as ${D.cenas.length} cena(s) atuais (e as trilhas extras) pelas ${dd.cenas.length} do livro? Dá para desfazer com Ctrl+Z.`)) return;
    const base = exportar(); delete base.trilhas;
    for (const k of ['titulo', 'estilo_visual', 'musica', 'abertura', 'banco', 'plataforma']) { if (dd[k] !== undefined) base[k] = dd[k]; }
    if (dd.personagens) base.personagens = { ...dd.personagens, ...(base.personagens || {}) };   // mantém voz/referência já cadastradas
    base.cenas = dd.cenas;
    D = carregarModelo(base); Object.keys(THUMB).forEach(k => delete THUMB[k]); SEL = 0; SELITEM = null; SELTR = 0; CURSOR = 0;
  } else {
    D.cenas.push(...dd.cenas.map(normCena));
    if (!D.estilo_visual) D.estilo_visual = dd.estilo_visual;
    Object.entries(dd.personagens || {}).forEach(([n, v]) => { if (!D.personagens.some(p => p.nome.toLowerCase() === n.toLowerCase())) D.personagens.push(normPers(n, v)); });
    NOMES_PERS = D.personagens.map(p => p.nome);
    SEL = D.cenas.length - dd.cenas.length;
  }
  ABA = 'cena'; $('#dlgLivro').close(); mudou(true, true); status(`${dd.cenas.length} cenas importadas. Revise o texto${LV.tema ? ' e os fatos' : ''} e gere uma prévia.`, 6000);
}

/* ====================== opções do banco de mídia (Pexels/Pixabay) ====================== */
async function abrirBanco(i) {
  const c = D.cenas[i]; if (!c) return;
  const termos = (c.busca || '').trim();
  const corpo = $('#bancoCorpo'); const d = $('#dlgBanco');
  if (!d.open) d.showModal();
  if (!termos) { corpo.replaceChildren(h('p', { class: 'erro-txt' }, 'Escreva o que procurar no campo “Buscar no banco” (em inglês rende mais).')); return; }
  corpo.replaceChildren(h('p', { class: 'nota' }, `Procurando “${termos}”…`));
  const r = await api('/api/banco-opcoes', { dados: exportar(), busca: termos });
  if (r.erro) { corpo.replaceChildren(h('p', { class: 'erro-txt', id: 'bancoErro' }, r.erro)); return; }
  if (!r.opcoes.length) { corpo.replaceChildren(h('p', { class: 'nota' }, `Nada encontrado para “${termos}”. Tente outras palavras (em inglês).`)); return; }
  const card = o => h('div', { class: 'opcao-banco', 'data-n': o.n },
    h('div', { class: 'mini' }, o.miniatura ? h('img', { src: `/api/banco-miniatura?t=${r.token}&n=${o.n}`, alt: '', loading: 'lazy' }) : '(sem miniatura)'),
    h('div', {}, `${o.tipo === 'video' ? '▶ ' + Math.round(o.duracao) + ' s' : 'foto'} · ${o.largura}×${o.altura}`),
    h('div', { style: { opacity: .7 } }, o.autor || 'autor desconhecido'),
    h('button', { class: 'btn pequeno primario', onclick: ev => usarOpcaoBanco(i, r.token, o, ev.target) }, 'Usar esta'));
  corpo.replaceChildren(
    h('p', { class: 'nota' }, `${r.opcoes.length} opções do ${r.provedor === 'pexels' ? 'Pexels' : 'Pixabay'} para “${termos}”. Ao usar uma, o arquivo é baixado para a pasta midia/ do projeto e o crédito é anotado em midia/banco_creditos.txt. Confira a licença antes de publicar.`),
    h('div', { class: 'grade-banco' }, r.opcoes.map(card)));
}
async function usarOpcaoBanco(i, token, o, botao) {
  const c = D.cenas[i]; if (!c) return;
  botao.disabled = true; botao.textContent = 'Baixando…';
  const r = await api('/api/banco-escolher', { token, n: o.n });
  if (r.erro) { botao.disabled = false; botao.textContent = 'Usar esta'; $('#bancoCorpo').prepend(h('p', { class: 'erro-txt', id: 'bancoErro' }, r.erro)); return; }
  if (r.tipo === 'video') { c.video = r.arquivo; c.imagem = ''; } else { c.imagem = r.arquivo; c.video = ''; }
  const ops = await api('/api/opcoes'); if (!ops.erro) { OP = ops; preencherListas(); }
  $('#dlgBanco').close(); mudou(true); status(`Cena ${i + 1}: usando ${r.arquivo}`, 5000);
}

/* ====================== roteiro por tema (modelo de texto) ====================== */
function abrirTema() {
  LV = { caps: [], sel: new Set(), res: null, desc: {}, tema: true };
  $('#livroTitulo').textContent = 'Roteiro por tema';
  const tema = h('textarea', { id: 'temaTxt', rows: 3, placeholder: 'ex.: 5 curiosidades sobre o oceano' });
  const cenas = h('input', { id: 'temaCenas', type: 'number', min: 1, max: 40, value: 6, style: { width: '90px' } });
  const idioma = h('input', { id: 'temaIdioma', type: 'text', value: 'português do Brasil' });
  const estilo = h('input', { id: 'temaEstilo', type: 'text', placeholder: 'ex.: aquarela, cores suaves (vazio = o modelo escolhe)' });
  const banco = h('select', { id: 'temaBanco' }, [['', 'Imagens geradas por IA (padrão)'], ['pexels', 'Vídeos do Pexels'], ['pixabay', 'Vídeos do Pixabay']]
    .map(([v, r]) => h('option', { value: v }, r)));
  const extra = h('textarea', { id: 'temaExtra', rows: 2, placeholder: 'ex.: tom calmo, para crianças, sem números' });
  $('#livroCorpo').replaceChildren(
    campo('Tema do vídeo', tema),
    h('div', { class: 'linha' }, campo('Cenas', cenas), campo('Idioma', idioma)),
    campo('Estilo visual', estilo),
    campo('Origem das imagens', banco, 'Com Pexels/Pixabay cada cena ganha um termo de busca em inglês; é preciso ter PEXELS_API_KEY/PIXABAY_API_KEY no computador. Confira a licença e os créditos antes de publicar.'),
    campo('Pedidos adicionais', extra),
    h('p', { class: 'nota' }, 'O texto é escrito por um modelo de IA configurado no seu computador (VIDEOIA_LLM_URL, VIDEOIA_LLM_KEY e VIDEOIA_LLM_MODELO). A chave nunca passa pelo roteiro. Revise o texto e os fatos: o modelo pode errar ou inventar.'),
    h('div', { class: 'linha' }, h('button', { class: 'btn primario', id: 'temaGerar', onclick: () => gerarTema() }, 'Escrever o roteiro')),
    h('div', { id: 'livroRes' }));
  const d = $('#dlgLivro'); if (!d.open) d.showModal();
  tema.focus();
}
async function gerarTema() {
  const res = $('#livroRes'); const tema = $('#temaTxt').value.trim();
  if (!tema) { res.replaceChildren(h('p', { class: 'erro-txt' }, 'Escreva o tema do vídeo.')); return; }
  const b = $('#temaGerar'); b.disabled = true; res.replaceChildren(h('p', { class: 'nota' }, 'O modelo está escrevendo o roteiro… (pode levar alguns segundos)'));
  const r = await api('/api/tema', { tema, cenas: Number($('#temaCenas').value) || 6, idioma: $('#temaIdioma').value, estilo: $('#temaEstilo').value,
    banco: $('#temaBanco').value, extra: $('#temaExtra').value, plataforma: D.plataforma || '' });
  b.disabled = false;
  if (r.erro) { res.replaceChildren(h('p', { class: 'erro-txt' }, r.erro)); return; }
  LV.res = r;
  const m = Math.floor(r.duracao / 60), sg = Math.round(r.duracao % 60);
  res.replaceChildren(
    h('p', { style: { margin: 0, fontWeight: 600 } }, `“${r.dados.titulo}” · ${r.cenas} cenas · cerca de ${m}:${String(sg).padStart(2, '0')} de vídeo`),
    h('div', { id: 'livroSb' }, r.dados.cenas.map((c, i) => `Cena ${i + 1}${c.busca ? ` [busca: ${c.busca}]` : ''}: ${c.narracao}`).join('\n')),
    h('div', { class: 'linha' },
      h('button', { class: 'btn primario', id: 'livroSubst', onclick: () => aplicarLivro('substituir') }, 'Usar no projeto (substituir as cenas)'),
      h('button', { class: 'btn', id: 'livroAdd', onclick: () => aplicarLivro('adicionar') }, 'Adicionar ao final'),
      h('button', { class: 'btn', onclick: () => gerarTema() }, 'Escrever de novo')));
}

