'use strict';
/* ====================== inspetor ====================== */
function inspCena(box) {
  const c = D.cenas[SEL];
  if (!c) { box.append(h('p', { class: 'vazio' }, 'Nenhuma cena ainda. Clique em “+ Cena” para começar.')); return; }
  box.append(
    secao('Conteúdo',
      campo('Narração (dublagem e legendas)', area(c, 'narracao', { linhas: 4, ph: 'O que será dito nesta cena', estrutural: true }), 'Vazio = cena sem fala (use “Tempo” para a duração). Escreva [pausa: 1.5s] para um silêncio exato naquele ponto.'),
      campo('Descrição da imagem (IA)', area(c, 'visual', { linhas: 3, ph: 'ex.: floresta ao amanhecer, névoa, luz dourada' }), 'Se vazia, usa a própria narração.'),
      campo('Planos extras (uma imagem por linha)', area(c, 'planos_txt', { linhas: 3, ph: 'ex.: close na mão do herói\nreação do rival' }),
        'Imagens que entram em cortes secos durante a fala desta cena (a descrição acima é a primeira). Os cortes caem nos fins de frase; para cortar numa palavra, escreva “descrição @ palavra”. Não combina com vídeo, banco nem movimento por IA.'),
      campo('Abre um capítulo do YouTube', entrada(c, 'capitulo', { ph: 'ex.: A invasão' }), 'Com --capitulos, o programa lista os capítulos com os tempos reais do vídeo. O YouTube exige 3 ou mais, o primeiro em 0:00 e cada um com 10 s ou mais.'),
      campo('Imagem própria', entrada(c, 'imagem', { lista: 'dl-img', ph: 'arquivo na pasta do projeto' })),
      campo('Buscar no banco (Pexels/Pixabay)', entrada(c, 'busca', { ph: 'ex.: ocean waves (em inglês rende mais)' }), 'Usa vídeo do banco no lugar da imagem de IA. Chave em PEXELS_API_KEY ou PIXABAY_API_KEY; o provedor vai no bloco banco: do YAML. Imagem ou vídeo próprios têm prioridade.'),
      h('div', { class: 'linha' }, h('button', { class: 'btn pequeno', id: 'btnOpcoesBanco', onclick: () => abrirBanco(SEL) }, 'Ver opções do banco…')),
    ),
    secao('Narração gravada por você',
      campo('Arquivo de áudio', entrada(c, 'narracao_audio', { lista: 'dl-aud', ph: 'ex.: gravacoes/cena1.mp3', estrutural: true }),
        'Usa a SUA gravação no lugar da voz sintética nesta cena (não combina com falas por personagem). A legenda usa o texto da narração com tempos estimados, ou o Whisper se ligado em Projeto → Gravação própria. A descrição da imagem passa a ser necessária.')),
    secao('Imagem e movimento por IA', ...inspImagemIA(c)),
    secao('Personagens e falas', ...inspFalas(c)),
    secao('Vídeo próprio',
      campo('Arquivo de vídeo', entrada(c, 'video', { lista: 'dl-vid', ph: 'substitui a imagem' }), 'O áudio original é descartado.'),
      h('div', { class: 'par' },
        campo('Corte: início (s)', numero(c.corte, 0, { min: 0, ph: '0' })),
        campo('Corte: fim (s)', numero(c.corte, 1, { min: 0 }))),
      campo('Velocidade', numero(c, 'velocidade_video', { min: 0.25, max: 4, step: 0.25, ph: '1 (0.5 = câmera lenta)' })),
    ),
    secao('Câmera', ...inspCamera(c)),
    secao('Textos na tela', ...inspTextos(c)),
    secao('Som',
      campo('Música a partir desta cena', selecao(c, 'musica', [['', '(manter a anterior)'], ...OP.humores.map(x => [x, x]), ['nenhum', 'nenhuma']]), 'Troca com crossfade entre as cenas.'),
      campo('Som ambiente a partir desta cena', selecao(c, 'ambiente', [['', '(manter o anterior)'], ...(OP.ambientes || []).map(x => [x, x]), ['nenhum', 'nenhum']]), 'Textura sintética de fundo (chuva, mar, vento...). Cenas seguidas com o mesmo ambiente não têm emenda.'),
      ...inspSfx(c)),
    secao('Tempo e transição',
      campo('Transição ao entrar nesta cena', selecao(c, 'transicao', lista(OP.transicoes, `(padrão: ${D.transicao || preset().transicao || 'fade'})`), { estrutural: false })),
      h('div', { class: 'par' },
        campo('Duração (s)', numero(c, 'duracao', { min: 0.5, ph: '3', estrutural: true }), 'Só para cenas sem fala.'),
        campo('Pausa após a fala (s)', numero(c, 'pausa', { min: 0, ph: String(D.pausa ?? 0.7) }))),
    ),
  );
}
function inspImagemIA(c) {
  const i = D.cenas.indexOf(c), usaIA = !c.imagem && !c.video, V = D.video_ia;
  const sel = selecao(c, 'ia', [['', V.todas ? '(padrão do projeto: animar)' : '(padrão do projeto: não animar)'], ['sim', 'animar esta cena'], ['nao', 'não animar']], { estrutural: false });
  sel.addEventListener('change', () => desenharInspetor());
  const out = [
    h('p', { class: 'nota' }, usaIA ? 'Gera só esta cena (usa o mesmo cache do vídeo final: o que você aprovar aqui não é gerado de novo).' : 'Esta cena usa imagem/vídeo seu; não há o que gerar por IA.'),
    campo('Semente desta cena', numero(c, 'semente', { step: 1, ph: '(automática)' }), 'Mude para “sortear” outra imagem mantendo o resto igual. Vale mais que a semente do personagem.'),
    campo('Movimento por IA (imagem → vídeo)', sel, D.video_ia.workflow ? '' : 'Precisa do bloco “Vídeo por IA” na aba Projeto (workflow do ComfyUI).'),
  ];
  if (c.ia === 'sim') out.push(campo('Como deve se mover', area(c, 'ia_prompt', { linhas: 2, ph: 'ex.: ondas batendo, cabelo ao vento (vazio = usa a descrição da imagem)' })));
  if (usaIA) {
    out.push(h('div', { class: 'par' },
      h('button', { class: 'btn pequeno', onclick: () => gerarSoEstaCena(i, false) }, 'Gerar só a imagem'),
      h('button', { class: 'btn pequeno', disabled: c.ia !== 'sim' && !(c.ia === '' && V.todas) ? 'true' : null, title: 'Gera a imagem e anima por IA', onclick: () => gerarSoEstaCena(i, true) }, 'Gerar imagem + movimento')));
    const pv = PREVIA[c._id];
    if (pv) out.push(pv.video ? h('video', { class: 'previa', src: pv.url, controls: 'true', loop: 'true', muted: 'true' }) : h('img', { class: 'previa', src: pv.url, alt: 'prévia da cena' }));
  }
  return out;
}
function selecaoNomes(obj, k, vazio, o = {}) {
  const nomes = D.personagens.map(p => p.nome.trim()).filter(Boolean);
  const ops = [['', vazio], ...nomes.map(n => [n, n])];
  if (obj[k] && !nomes.includes(obj[k])) ops.push([obj[k], `⚠ ${obj[k]} (não cadastrado)`]);
  return selecao(obj, k, ops, o);
}
function inspFalas(c) {
  const nomes = D.personagens.map(p => p.nome.trim()).filter(Boolean);
  const emo = [['', '(neutra)'], ...(OP.emocoes || []).map(x => [x, x])];
  const out = [];
  if (!nomes.length) out.push(h('p', { class: 'nota' }, 'Cadastre personagens na aba Projeto → Personagens para dar voz própria a cada um e manter a aparência nas imagens.'));
  out.push(campo('Emoção da narração', selecao(c, 'emocao', emo), 'Vale quando a cena usa só “Narração”. Muda velocidade, tom e volume da voz (efeito sutil).'));
  out.push(h('div', { class: 'rot nota', style: { marginTop: '8px' } }, 'Falas por personagem (substituem a narração desta cena)'));
  c.falas.forEach((f, i) => out.push(h('div', { class: 'cartao' },
    h('div', { class: 'topo' }, `Fala ${i + 1}`, h('span', {},
      h('button', { class: 'btn pequeno', title: 'Subir', disabled: i === 0, onclick: () => { [c.falas[i - 1], c.falas[i]] = [c.falas[i], c.falas[i - 1]]; mudou(true); } }, '↑'), ' ',
      h('button', { class: 'btn pequeno', title: 'Descer', disabled: i === c.falas.length - 1, onclick: () => { [c.falas[i + 1], c.falas[i]] = [c.falas[i], c.falas[i + 1]]; mudou(true); } }, '↓'), ' ',
      h('button', { class: 'btn pequeno perigo', onclick: () => { c.falas.splice(i, 1); mudou(true); } }, 'remover'))),
    h('div', { class: 'par' },
      campo('Quem fala', selecaoNomes(f, 'personagem', 'Narrador', { estrutural: true })),
      campo('Emoção', selecao(f, 'emocao', emo))),
    campo('Texto', area(f, 'texto', { linhas: 2, ph: 'O que é dito' })))));
  out.push(h('button', { class: 'btn pequeno', onclick: () => { c.falas.push(normFala({ personagem: c.falas.length ? '' : (nomes[0] || ''), texto: 'Nova fala' })); mudou(true); } }, '+ Fala'));
  if (nomes.length) {
    const auto = c.personagens === null;
    const modo = h('select', {}, h('option', { value: 'auto' }, 'Automático (nomes citados na descrição/narração)'), h('option', { value: 'escolher' }, 'Escolher quem aparece'));
    modo.value = auto ? 'auto' : 'escolher';
    modo.addEventListener('change', () => { c.personagens = modo.value === 'auto' ? null : []; mudou(false); desenharInspetor(); });
    out.push(campo('Personagens na imagem', modo, 'Entram na descrição enviada ao gerador de imagens.'));
    if (!auto) nomes.forEach(n => out.push(linhaChk(n, h('input', { type: 'checkbox', checked: c.personagens.includes(n),
      onchange: ev => { c.personagens = c.personagens.filter(x => x !== n); if (ev.target.checked) c.personagens.push(n); mudou(false); } }))));
  }
  return out;
}
function inspPersonagens() {
  const out = [h('p', { class: 'nota' }, 'A descrição entra em toda imagem em que o personagem aparecer. Voz vazia = escolhida automaticamente (diferente da do narrador). Referência e semente ajudam a manter o rosto parecido, mas não garantem.')];
  D.personagens.forEach((p, i) => {
    const nome = ligar(h('input', { type: 'text', value: p.nome, placeholder: 'Nome (como aparece no texto)' }), p, 'nome', { estrutural: false });
    nome.addEventListener('change', () => {          // renomear atualiza as cenas que usam o nome
      const de = p._ant, para = p.nome.trim();
      if (de && para && de !== para) D.cenas.forEach(c => {
        c.falas.forEach(f => { if (f.personagem === de) f.personagem = para; });
        if (c.personagens) c.personagens = c.personagens.map(x => x === de ? para : x);
      });
      p._ant = para; mudou(true, true);
    });
    out.push(h('div', { class: 'cartao' },
      h('div', { class: 'topo' }, p.nome || `Personagem ${i + 1}`, h('button', { class: 'btn pequeno perigo', onclick: () => {
        const usos = D.cenas.filter(c => c.falas.some(f => f.personagem === p.nome) || (c.personagens || []).includes(p.nome)).length;
        if (usos && !confirm(`“${p.nome}” é usado em ${usos} cena(s). Remover mesmo assim? (As falas dele ficam sem cadastro até você escolher outro.)`)) return;
        D.personagens.splice(i, 1); mudou(true, true); } }, 'remover')),
      campo('Nome', nome),
      campo('Aparência (para as imagens)', area(p, 'descricao', { linhas: 2, ph: 'ex.: mulher jovem, cabelo ruivo, casaco azul' })),
      h('div', { class: 'par' },
        campo('Voz', entrada(p, 'voz', { lista: 'dl-vozes', ph: '(automática)' })),
        campo('Gênero (voz automática)', selecao(p, 'genero', [['', '(qualquer)'], ['m', 'masculino'], ['f', 'feminino']]))),
      h('div', { class: 'trio' },
        campo('Tom (Hz)', numero(p, 'tom', { min: -100, max: 100, step: 5, ph: '0' })),
        campo('Semente fixa', numero(p, 'semente', { step: 1, ph: '—' })),
        campo('Imagem de referência', entrada(p, 'referencia', { lista: 'dl-img', ph: 'opcional' }), `Vazio = personagens/${slugPers(p.nome)}.png, se existir.`)),
      h('div', { class: 'par' },
        h('button', { class: 'btn pequeno', disabled: !p.descricao.trim() ? 'true' : null, title: 'Gera um retrato com a descrição e o salva em personagens/ para servir de referência',
          onclick: () => gerarRetrato(p, false) }, 'Gerar retrato de referência'),
        h('button', { class: 'btn pequeno', title: 'Gera outro retrato no lugar do atual', onclick: () => gerarRetrato(p, true) }, 'Refazer')),
      (() => { const rel = p.referencia || `personagens/${slugPers(p.nome)}.png`;
        if (!p.referencia && !REFGER.has(rel) && !(OP.arquivos || []).includes(rel)) return null;   // ainda não existe: nem tenta carregar
        const im = h('img', { class: 'previa', alt: `referência de ${p.nome}`, src: `/api/midia?p=${encodeURIComponent(rel)}&v=${REFV}` });
        im.addEventListener('error', () => { im.hidden = true; }); return im; })()));
  });
  out.push(h('button', { class: 'btn pequeno', onclick: () => { D.personagens.push(normPers(`Personagem ${D.personagens.length + 1}`, '')); mudou(true, true); } }, '+ Personagem'));
  return out;
}
function inspGeradorImagens() {
  const I = D.imagens, pv = I.provedor;
  const selProv = selecao(I, 'provedor', [['', '(automático)'], ['pollinations', 'pollinations (grátis, online)'], ['a1111', 'Stable Diffusion local (AUTOMATIC1111/Forge)'],
      ['comfyui', 'ComfyUI local (seu workflow)'], ['openai', 'API paga estilo OpenAI'], ['procedural', 'abstrata (offline)']], { estrutural: false });
  selProv.addEventListener('change', () => desenharInspetor());
  const out = [campo('Provedor deste roteiro', selProv, 'A escolha da aba Gerar (se não for “Automático”) vale mais que esta.')];
  if (pv === 'a1111') out.push(
    campo('Endereço do Stable Diffusion', entrada(I, 'url', { ph: 'http://127.0.0.1:7860' }), 'Inicie o AUTOMATIC1111/Forge com a opção --api.'),
    campo('Modelo (checkpoint)', entrada(I, 'modelo', { ph: '(o que estiver carregado)' })),
    h('div', { class: 'par' }, campo('Passos', numero(I, 'passos', { min: 1, max: 150, step: 1, ph: '25' })), campo('CFG', numero(I, 'cfg', { min: 1, max: 30, step: 0.5, ph: '7' }))),
    campo('Evitar (prompt negativo)', entrada(I, 'negativo', { ph: 'borrado, texto, mãos deformadas' })));
  if (pv === 'comfyui') out.push(
    campo('Endereço do ComfyUI', entrada(I, 'url', { ph: 'http://127.0.0.1:8188' })),
    campo('Workflow (JSON no formato API)', entrada(I, 'workflow', { ph: 'imagem.json' }), 'No ComfyUI: Settings → habilite “Dev mode” e use Save (API Format). Marque os campos com {{prompt}}, {{negativo}}, {{semente}}, {{largura}}, {{altura}}.'),
    campo('Workflow com referência (opcional)', entrada(I, 'workflow_referencia', { ph: 'com_referencia.json' }), 'Usado nas cenas com personagem que tenha imagem de referência; use {{referencia}} no nó LoadImage.'),
    campo('Evitar (prompt negativo)', entrada(I, 'negativo', { ph: 'borrado, texto, mãos deformadas' })));
  if (pv === 'openai') out.push(
    campo('Modelo', entrada(I, 'modelo', { ph: 'gpt-image-1' })),
    h('p', { class: 'nota' }, 'A chave da API NÃO fica no roteiro: defina a variável de ambiente OPENAI_API_KEY no computador que roda a ferramenta (e VIDEOIA_IMAGENS_URL para outro endereço compatível). Com referência de personagem, a API usa /images/edits.'));
  if (!pv || pv === 'pollinations') out.push(h('p', { class: 'nota' }, 'O pollinations é gratuito e sem chave, mas não usa imagem de referência.'));
  return out;
}
function inspCamera(c) {
  const cam = c.camera, ks = cam.keyframes;
  const out = [
    campo('Movimento', selecao(cam, 'preset', [['', '(automático: varia entre as cenas)'], ...OP.cameras.map(x => [x, x])])),
    h('div', { class: 'par' },
      campo('Intensidade do zoom', numero(cam, 'zoom', { min: 1, max: 3, step: 0.05, ph: '1.15' })),
      campo('Suavização', selecao(cam, 'easing', lista(OP.easings, '(suave)')))),
    h('p', { class: 'nota' }, ks.length ? 'Com keyframes, eles substituem o movimento acima.' : 'Para controle total, adicione keyframes: t (0→1), zoom (1–3), x e y (0–1).'),
  ];
  ks.forEach((k, i) => out.push(h('div', { class: 'cartao' },
    h('div', { class: 'topo' }, `Keyframe ${i + 1}`, h('button', { class: 'btn pequeno perigo', onclick: () => { ks.splice(i, 1); mudou(true); } }, 'remover')),
    h('div', { class: 'par' }, campo('t (0–1)', numero(k, 't', { min: 0, max: 1, step: 0.05 })), campo('zoom', numero(k, 'zoom', { min: 1, max: 3, step: 0.05, ph: '1' }))),
    h('div', { class: 'par' }, campo('x (0–1)', numero(k, 'x', { min: 0, max: 1, step: 0.05, ph: '0.5' })), campo('y (0–1)', numero(k, 'y', { min: 0, max: 1, step: 0.05, ph: '0.5' }))))));
  out.push(h('button', { class: 'btn pequeno', onclick: () => { ks.push({ t: ks.length ? 1 : 0, zoom: 1.0, x: null, y: null }); mudou(true); } }, '+ Keyframe'));
  return out;
}
function inspTextos(c) {
  const out = [];
  c.textos.forEach((t, i) => out.push(h('div', { class: 'cartao' },
    h('div', { class: 'topo' }, `Texto ${i + 1}`, h('button', { class: 'btn pequeno perigo', onclick: () => { c.textos.splice(i, 1); mudou(true); } }, 'remover')),
    campo('Texto', entrada(t, 'texto', { ph: 'Título, frase de destaque…' })),
    h('div', { class: 'par' },
      campo('Animação', selecao(t, 'animacao', lista(OP.animacoes_texto, '(pop)'))),
      campo('Posição', selecao(t, 'posicao', lista(OP.posicoes, '(centro)')))),
    h('div', { class: 'par' },
      campo('Estilo', selecao(t, 'estilo', [['', '(título)'], ['titulo', 'título'], ['destaque', 'caixa de destaque']])),
      campo('Cor', cor(t, 'cor', '#FFFFFF'))),
    h('div', { class: 'trio' },
      campo('Entra em (s)', numero(t, 'em', { min: 0, ph: '0.3' })),
      campo('Dura (s)', numero(t, 'duracao', { min: 0.2, ph: 'até o fim' })),
      campo('Tamanho', numero(t, 'tamanho', { min: 0.3, max: 3, step: 0.1, ph: '1' }))))));
  out.push(h('button', { class: 'btn pequeno', onclick: () => { c.textos.push(normTexto({ texto: 'Novo texto' })); mudou(true); } }, '+ Texto'));
  return out;
}
function inspSfx(c) {
  const out = [h('div', { class: 'rot nota', style: { marginTop: '10px' } }, 'Efeitos sonoros')];
  c.sfx.forEach((e, i) => out.push(h('div', { class: 'linha-sfx' },
    campo('Efeito', selecao(e, 'nome', lista(OP.efeitos, '—'))),
    campo('Em (s)', numero(e, 'em', { min: 0, ph: '0' })),
    campo('Vol.', numero(e, 'volume', { min: 0, max: 2, step: 0.1, ph: '1' })),
    h('button', { class: 'btn pequeno perigo', title: 'Remover', onclick: () => { c.sfx.splice(i, 1); mudou(true); } }, '✕'))));
  out.push(h('button', { class: 'btn pequeno', onclick: () => { c.sfx.push({ nome: OP.efeitos[0], em: null, volume: null }); mudou(true); } }, '+ Efeito'));
  return out;
}
function inspProjeto(box) {
  const L = D.legendas;
  box.append(
    secao('Geral',
      campo('Título', entrada(D, 'titulo', { estrutural: false })),
      campo('Plataforma (preset)', selecao(D, 'plataforma', [['', '(nenhuma)'], ...Object.keys(OP.plataformas).map(x => [x, x])], { estrutural: true }), 'Define formato, fps, legendas e transição padrão.'),
      h('div', { class: 'par' },
        campo('Formato', selecao(D, 'formato', [['', `(${preset().formato || 'horizontal'})`], ...Object.keys(OP.formatos).map(x => [x, x])], { estrutural: true })),
        campo('FPS', numero(D, 'fps', { min: 12, max: 60, step: 1, ph: String(preset().fps || 24) }))),
      linhaChk('Abertura com o título do vídeo', caixa(D, 'abertura')),
    ),
    secao('Voz',
      campo('Voz (edge-tts ou Kokoro)', entrada(D, 'voz', { lista: 'dl-vozes', ph: 'pt-BR-AntonioNeural' }), 'Kokoro (offline, depois de --instalar-voz): pf_dora, pm_alex ou pm_santa.'),
      campo('Velocidade da fala', numero(D, 'velocidade', { min: 0.6, max: 1.6, step: 0.05, ph: '1' })),
    ),
    secao('Gravação própria (narracao_audio)',
      campo('Correção do áudio', selecao(D.gravacao, 'tratar', [['', '(suave)'], ['suave', 'suave'], ['medio', 'médio'], ['forte', 'forte'], ['desligado', 'desligada: usar como gravado']]),
        'Tira zumbido e graves, reduz chiado, nivela o volume e evita estouro. O programa mede, mas não ouve: confira de ouvido.'),
      linhaChk('Reconhecer a fala com o Whisper (tempos e texto reais)', caixa(D.gravacao, 'whisper', { estrutural: true })),
      ...(D.gravacao.whisper ? [h('div', { class: 'par' },
        campo('Idioma', entrada(D.gravacao, 'idioma', { ph: 'pt' })),
        campo('Modelo', entrada(D.gravacao, 'modelo', { ph: 'small' })))] : [])),
    secao('Personagens', ...inspPersonagens()),
    secao('Imagens',
      campo('Estilo visual (somado a toda descrição)', area(D, 'estilo_visual', { linhas: 3, ph: 'ilustração digital cinematográfica, cores quentes' })),
      ...inspGeradorImagens()),
    secao('Vídeo por IA (imagem → vídeo)',
      h('p', { class: 'nota' }, 'Anima as imagens com o SEU workflow do ComfyUI (ex.: Wan, LTX, AnimateDiff). Marque o nó de imagem com {{imagem}}; use {{prompt}}, {{quadros}}, {{fps}}, {{semente}}, {{largura}}, {{altura}} onde quiser. Falhou? A cena usa a câmera virtual.'),
      campo('Workflow (JSON no formato API)', entrada(D.video_ia, 'workflow', { ph: 'video.json' })),
      campo('Endereço do ComfyUI', entrada(D.video_ia, 'url', { ph: '(o mesmo das imagens, ou http://127.0.0.1:8188)' })),
      h('div', { class: 'par' },
        campo('Quadros do clipe', numero(D.video_ia, 'quadros', { min: 2, max: 400, step: 1, ph: '25' })),
        campo('FPS do workflow', numero(D.video_ia, 'fps', { min: 1, max: 60, step: 1, ph: '12' }))),
      campo('Se o clipe for mais curto que a cena', selecao(D.video_ia, 'ajuste', [['', '(vai e volta)'], ['vai_e_volta', 'vai e volta (laço)'], ['congelar', 'congelar o último quadro'], ['desacelerar', 'desacelerar (até 2x) e congelar']])),
      linhaChk('Animar todas as cenas com imagem gerada', caixa(D.video_ia, 'todas', { estrutural: true }))),
    secao('Música',
      campo('Estilo inicial', selecao(D.musica, 'humor', [['', '(calmo)'], ...OP.humores.map(x => [x, x]), ['nenhum', 'nenhuma']])),
      campo('Volume', numero(D.musica, 'volume', { min: 0, max: 1, step: 0.02, ph: '0.22' }))),
    secao('Mixagem e ambiente',
      campo('Som ambiente inicial', selecao(D, 'ambiente', [['', '(nenhum)'], ...(OP.ambientes || []).map(x => [x, x])])),
      h('div', { class: 'par' },
        campo('Volume da voz', numero(D.mixagem, 'voz', { min: 0, max: 4, step: 0.05, ph: '1' })),
        campo('Volume dos efeitos', numero(D.mixagem, 'efeitos', { min: 0, max: 4, step: 0.05, ph: '1' }))),
      h('div', { class: 'par' },
        campo('Volume do ambiente', numero(D.mixagem, 'ambiente', { min: 0, max: 4, step: 0.05, ph: '0.3' })),
        campo('Abaixar o fundo sob a fala', numero(D.mixagem, 'ducking', { min: 0, max: 1, step: 0.05, ph: '0.55' }), '0 = não abaixa; 1 = quase silencia música e ambiente enquanto alguém fala.'))),
    secao('Legendas',
      linhaChk('Mostrar legendas da narração', caixa(L, 'ativo', { estrutural: true })),
      ...(L.ativo ? [
        campo('Estilo', selecao(L, 'estilo', [['', `(${preset().legenda_estilo || 'classico'})`], ...OP.estilos_legenda.map(x => [x, x])]), 'destaque = palavra falada muda de cor; pop = uma palavra por vez.'),
        h('div', { class: 'par' },
          campo('Cor do destaque', cor(L, 'cor', '#FFD400')),
          campo('Posição', selecao(L, 'posicao', [['', '(baixo)'], ...OP.posicoes.map(x => [x, x])]))),
      ] : [])),
    secao('Transições e ritmo',
      h('div', { class: 'par' },
        campo('Transição padrão', selecao(D, 'transicao', lista(OP.transicoes, `(${preset().transicao || 'fade'})`), { estrutural: true })),
        campo('Duração (s)', numero(D, 'transicao_duracao', { min: 0.1, max: 3, step: 0.1, ph: String(preset().transicao_duracao || 0.5) }))),
      campo('Som nas transições', selecao(D, 'sfx_transicao', lista(OP.efeitos, '(nenhum)'))),
      campo('Pausa padrão após a fala (s)', numero(D, 'pausa', { min: 0, step: 0.1, ph: '0.7' }))),
  );
}
const linhaChk = (rot, el) => h('label', { class: 'linha-chk' }, el, rot);
function inspGeracao(box) {
  const salva = () => { try { localStorage.setItem('videoia.ger', JSON.stringify(GER)); } catch (e) { /* ok */ } };
  const s = (k, ops) => { const el = h('select', {}, Object.entries(ops).map(([v, r]) => h('option', { value: v }, r))); el.value = GER[k]; el.addEventListener('change', () => { GER[k] = el.value; salva(); }); return el; };
  const sem = h('input', { type: 'number', value: GER.semente, step: 1 }); sem.addEventListener('input', () => { GER.semente = Number(sem.value) || 0; salva(); });
  box.append(
    secao('Motores (não ficam no roteiro)',
      campo('Dublagem', s('voz_motor', ROT_MOTOR_VOZ)),
      campo('Imagens', s('imagens', ROT_MOTOR_IMG)),
      campo('Semente', sem, 'Muda as imagens e a música gerados.')),
    h('p', { class: 'nota' }, 'Prévia rápida: 1/3 da resolução e 15 fps. Ideal para conferir ritmo, legendas e transições antes do render final.'),
    h('p', { class: 'nota' }, 'Atalho: Ctrl+S salva o roteiro.'),
  );
}
function desenharInspetor() {
  document.querySelectorAll('.abas button').forEach(b => b.classList.toggle('on', b.dataset.aba === ABA));
  const box = $('#conteudoInsp'); const rol = box.scrollTop; box.replaceChildren();
  ({ cena: inspCena, projeto: inspProjeto, trilhas: inspTrilhas, geracao: inspGeracao })[ABA](box);
  box.scrollTop = rol;
}

/* ====================== lista de cenas ====================== */
function desenharLista() {
  const L = $('#listaCenas'); L.replaceChildren(); const T = calcular();
  D.cenas.forEach((c, i) => {
    const mini = THUMB[c._id];
    const el = h('div', { class: 'cena' + (i === SEL ? ' sel' : ''), draggable: 'true', onclick: () => selecionar(i) },
      h('div', { class: 'mini', style: { backgroundImage: mini ? `url(${mini})` : '' } }, h('span', {}, String(i + 1))),
      h('div', {}, h('div', { class: 't1' }, resumo(c)),
        h('div', { class: 't2' }, `${fmtD(T.cenas[i].dur)} · ${tipoCena(c)}${falado(c) ? ' · fala' : ''}`)));
    el.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', String(i)); e.dataTransfer.effectAllowed = 'move'; });
    el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('alvo'); });
    el.addEventListener('dragleave', () => el.classList.remove('alvo'));
    el.addEventListener('drop', e => { e.preventDefault(); el.classList.remove('alvo'); mover(Number(e.dataTransfer.getData('text/plain')), i); });
    L.append(el);
  });
  $('#btnSobe').disabled = SEL <= 0; $('#btnDesce').disabled = SEL >= D.cenas.length - 1;
  $('#btnDup').disabled = $('#btnDel').disabled = !D.cenas.length;
}

/* ====================== palco (prévia da cena e vídeo) ====================== */
function ajustarMoldura() {
  const p = $('#palco'); const [w, hh] = dimensoes();
  const esc = Math.min((p.clientWidth - 8) / w, (p.clientHeight - 8) / hh); const m = $('#moldura');
  m.style.width = Math.max(40, Math.floor(w * esc)) + 'px'; m.style.height = Math.max(40, Math.floor(hh * esc)) + 'px';
}
function desenharPalco() {
  ajustarMoldura();
  const mostrarVideo = VIDEO && !VELHO && MODO === 'video';
  $('#player').hidden = !mostrarVideo; $('#cenaPrev').hidden = mostrarVideo;
  $('#segModo').hidden = !VIDEO || VELHO;
  document.querySelectorAll('#segModo button').forEach(b => b.classList.toggle('on', b.dataset.modo === (mostrarVideo ? 'video' : 'cena')));
  $('#seloVelho').hidden = !(VIDEO && VELHO);
  const bx = $('#linkBaixar'); bx.hidden = !VIDEO; if (VIDEO) { bx.href = `/api/video?id=${VIDEO}&baixar=1`; }
  const T = calcular();
  $('#tempoInfo').textContent = D.cenas.length ? `${D.cenas.length} cenas · ${fmt(T.total)}${T.real ? '' : ' (estimado)'} · ${formatoEf()}` : 'Sem cenas';
  const pv = $('#cenaPrev'); pv.replaceChildren(); pv.style.backgroundImage = '';
  const c = D.cenas[SEL]; if (!c) return;
  if (THUMB[c._id]) pv.style.backgroundImage = `url(${THUMB[c._id]})`;
  pv.append(h('div', { class: 'veu' }), h('span', { class: 'rodape-cena' }, `Cena ${SEL + 1}${THUMB[c._id] ? '' : ' · gere uma prévia para ver a imagem'}`));
  c.textos.forEach(t => { if (t.texto.trim()) pv.append(h('div', { class: `ov ${t.posicao || 'centro'} ${t.estilo === 'destaque' ? 'destaque' : ''}`, style: { color: t.cor || '', fontSize: t.tamanho ? `${(t.estilo === 'destaque' ? 5.4 : 7) * t.tamanho}cqmin` : '' } }, t.texto)); });
  if (D.legendas.ativo && falado(c)) {
    const pal = falado(c).split(/\s+/).slice(0, 7); const dest = Math.min(2, pal.length - 1);
    const txt = pal.map((p, i) => i === dest ? h('b', { style: { color: D.legendas.cor || '' } }, p + ' ') : p + ' ');
    pv.append(h('div', { class: `ov leg ${D.legendas.posicao || 'baixo'}` }, txt));
  }
}

