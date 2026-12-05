'use strict';
/* ====================== utilidades ====================== */
const $ = (s, r = document) => r.querySelector(s);
function h(tag, props, ...filhos) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = !!v;
    else if (k === 'hidden') el.hidden = true;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const f of filhos.flat(Infinity)) {
    if (f === null || f === undefined || f === false) continue;
    el.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return el;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const nn = v => (v === undefined || v === null || v === '' || (typeof v === 'number' && isNaN(v))) ? null : v;
function lim(o) { const r = {}; for (const [k, v] of Object.entries(o)) if (nn(v) !== null) r[k] = v; return r; }
const fmt = s => { s = Math.max(0, s); const m = Math.floor(s / 60); const r = s - m * 60; return `${m}:${r.toFixed(r < 10 ? 1 : 0).padStart(m || r < 10 ? 4 : 2, '0')}`.replace(/^0:/, '0:'); };
const fmtD = s => `${s.toFixed(1)}s`;

async function api(url, corpo) {
  try {
    const r = await fetch(url, corpo === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo)
    });
    const j = await r.json().catch(() => ({ erro: 'Resposta inválida do servidor.' }));
    if (!r.ok && !j.erro) j.erro = 'Erro HTTP ' + r.status;
    return j;
  } catch (e) {
    return { erro: 'Perdi a conexão com o servidor do editor. Ele ainda está rodando no terminal?' };
  }
}

/* ====================== estado ====================== */
let OP = {}, D = null, SEL = 0, ABA = 'cena', SUJO = false;
let VIDEO = null, REAL = null, VELHO = false, MODO = 'cena', TOCANDO = -1, MIX = null;
let ERRO_VAL = null, ERRO_GER = null, JOB = null, VERSAO = 0, VAL_SEQ = 0, VAL_T = null, STATUS_T = null;
let PROX_ID = 1;
let MULTI = [], ULTMOD = false, CURSOR = 0, SELITEM = null, SELTR = 0, HIST = [], REFAZ = [], ULT = null, ULT_T = 0, DRAGMIDIA = null;
const THUMB = {};
const ABERTO = { 'Conteúdo': true, 'Vídeo próprio': false, 'Câmera': true, 'Textos na tela': true, 'Som': true, 'Tempo e transição': false };
let GER = { voz_motor: 'auto', imagens: 'auto', semente: 7 };
try { Object.assign(GER, JSON.parse(localStorage.getItem('videoia.ger') || '{}')); } catch (e) { /* sem armazenamento */ }

const CONHECIDOS_CENA = new Set(['narracao', 'visual', 'imagem', 'video', 'corte', 'velocidade_video', 'sfx', 'texto', 'textos',
  'duracao', 'pausa', 'transicao', 'camera', 'musica', 'falas', 'personagens', 'emocao', 'ambiente', 'semente', 'movimento_ia', 'busca', 'narracao_audio', 'planos', 'capitulo']);
const CONHECIDOS_TOPO = new Set(['titulo', 'plataforma', 'formato', 'fps', 'voz', 'velocidade', 'estilo_visual', 'musica',
  'legendas', 'pausa', 'transicao', 'transicao_duracao', 'sfx_transicao', 'abertura', 'cenas', 'trilhas', 'personagens', 'imagens', 'ambiente', 'mixagem', 'video_ia', 'marcadores', 'gravacao']);
const CONHECIDAS_GRAVACAO = new Set(['whisper', 'idioma', 'modelo', 'tratar']);
function normMarc(m) {
  if (typeof m === 'number' && isFinite(m)) return { _id: PROX_ID++, em: Math.max(0, m), nome: '' };
  if (m && typeof m === 'object' && isFinite(Number(m.em))) return { _id: PROX_ID++, em: Math.max(0, Number(m.em)), nome: String(m.nome ?? '') };
  return null;
}
const CONHECIDOS_CLIPE = new Set(['arquivo', 'cena', 'em', 'duracao', 'corte', 'fade', 'fade_in', 'fade_out', 'volume', 'repetir', 'duck',
  'posicao', 'x', 'y', 'tamanho', 'opacidade']);
const CONHECIDOS_PERS = new Set(['descricao', 'voz', 'genero', 'tom', 'referencia', 'semente']);
const CONHECIDAS_IMG = new Set(['provedor', 'modelo', 'url', 'negativo', 'passos', 'cfg', 'workflow', 'workflow_referencia']);
const CONHECIDAS_VIDEO_IA = new Set(['url', 'workflow', 'quadros', 'fps', 'ajuste', 'todas']);
let REFV = Date.now();           // muda quando um retrato é refeito (força o navegador a recarregar)
const REFGER = new Set();        // retratos gerados nesta sessão (caminhos relativos)
const PREVIA = {};               // prévia da cena gerada por IA, por _id da cena
let NOMES_PERS = [];
const CONHECIDOS_TRILHA = new Set(['nome', 'tipo', 'clipes', 'volume', 'mudo', 'solo', 'bloqueada']);
const HUMOR_COR = { calmo: '#3aa6a0', inspirador: '#d9a521', epico: '#d1503f', alegre: '#e98a2f', tenso: '#9a52b8' };
const ROT_MOTOR_VOZ = { auto: 'Automático (edge-tts → eSpeak)', edge: 'edge-tts (voz neural, online)', piper: 'Piper (offline)',
  espeak: 'eSpeak (offline, robótica)', silencio: 'Sem voz (só testar)',
  openai: 'Servidor estilo OpenAI (VIDEOIA_TTS_KEY; Kokoro local dispensa chave)', elevenlabs: 'ElevenLabs (ELEVENLABS_API_KEY + tts.voz no YAML)' };
const ROT_MOTOR_IMG = { auto: 'Automático (o do roteiro, senão IA grátis → abstrata)', pollinations: 'IA pollinations.ai (grátis, online)', a1111: 'Stable Diffusion local (AUTOMATIC1111/Forge)', comfyui: 'ComfyUI local (seu workflow)', openai: 'API paga estilo OpenAI (chave em OPENAI_API_KEY)', procedural: 'Abstrata (offline)' };

/* ====================== modelo ====================== */
function normTexto(t) {
  if (typeof t === 'string') t = { texto: t };
  return { texto: t.texto ?? '', em: nn(t.em), duracao: nn(t.duracao), posicao: t.posicao ?? '', animacao: t.animacao ?? '',
    estilo: t.estilo ?? '', cor: t.cor ?? '', tamanho: nn(t.tamanho) };
}
function normCam(c) {
  const m = { preset: '', zoom: null, easing: '', keyframes: [] };
  if (typeof c === 'string') m.preset = c;
  else if (c && typeof c === 'object') {
    m.preset = c.preset ?? ''; m.zoom = nn(c.zoom); m.easing = c.easing ?? '';
    m.keyframes = (c.keyframes || []).map(k => ({ t: nn(k.t) ?? 0, zoom: nn(k.zoom), x: nn(k.x), y: nn(k.y) }));
  }
  return m;
}
function normFala(f) {
  if (typeof f === 'string') {
    const i = f.indexOf(':'); const quem = i > 0 ? f.slice(0, i).trim() : '';
    const achado = NOMES_PERS.find(n => n.toLowerCase() === quem.toLowerCase());
    f = achado && f.slice(i + 1).trim() ? { personagem: achado, texto: f.slice(i + 1).trim() } : { texto: f };
  }
  const q = String(f.personagem ?? '').trim();
  return { personagem: /^(narrador|narradora|narra[cç][aã]o)$/i.test(q) ? '' : q, texto: f.texto ?? '', emocao: f.emocao ?? '' };
}
function normPers(nome, v) {
  if (typeof v === 'string' || v == null) v = { descricao: v ?? '' };
  const extras = {};
  for (const [k, x] of Object.entries(v)) if (!CONHECIDOS_PERS.has(k)) extras[k] = x;
  return { _id: PROX_ID++, _extras: extras, _ant: nome, nome, descricao: v.descricao ?? '', voz: v.voz ?? '', genero: v.genero ?? '',
    tom: nn(v.tom), referencia: v.referencia ?? '', semente: nn(v.semente) };
}
function normMovIA(v) {      // movimento_ia: true | false | "texto" | {prompt}  ->  menu + texto
  if (v === undefined || v === null) return { ia: '', ia_prompt: '' };
  if (v === false) return { ia: 'nao', ia_prompt: '' };
  if (v === true) return { ia: 'sim', ia_prompt: '' };
  if (typeof v === 'string') return { ia: 'sim', ia_prompt: v };
  return { ia: 'sim', ia_prompt: String(v.prompt ?? '') };
}
function normCena(c) {
  c = c || {};
  const textos = [];
  if (c.texto) textos.push(normTexto(c.texto));
  (c.textos || []).forEach(t => textos.push(normTexto(t)));
  const extras = {};
  for (const [k, v] of Object.entries(c)) if (!CONHECIDOS_CENA.has(k)) extras[k] = v;
  return {
    _id: PROX_ID++, _extras: extras,
    narracao: c.narracao ?? '', narracao_audio: c.narracao_audio ?? '', capitulo: c.capitulo ?? '', planos_txt: Array.isArray(c.planos) ? c.planos.map(x => typeof x === 'object' && x ? (x.em ? `${x.visual} @ ${x.em}` : String(x.visual ?? '')) : String(x)).join('\n') : '', visual: c.visual ?? '', imagem: c.imagem ?? '', video: c.video ?? '', busca: c.busca ?? '',
    falas: (Array.isArray(c.falas) ? c.falas : []).map(normFala), emocao: c.emocao ?? '',
    personagens: Array.isArray(c.personagens) ? c.personagens.map(String) : null,
    corte: Array.isArray(c.corte) ? [nn(c.corte[0]), nn(c.corte[1])] : [null, null],
    velocidade_video: nn(c.velocidade_video), duracao: nn(c.duracao), pausa: nn(c.pausa),
    transicao: c.transicao ?? '', musica: c.musica ?? '', ambiente: c.ambiente ?? '', camera: normCam(c.camera), textos,
    semente: nn(c.semente), ...normMovIA(c.movimento_ia),
    sfx: (c.sfx || []).map(e => typeof e === 'string' ? { nome: e, em: null, volume: null }
      : { nome: e.nome ?? e.efeito ?? '', em: nn(e.em), volume: nn(e.volume) }),
  };
}
function normClipe(c) {
  c = c || {}; const extras = {};
  for (const [k, v] of Object.entries(c)) if (!CONHECIDOS_CLIPE.has(k)) extras[k] = v;
  return { _id: PROX_ID++, _extras: extras, arquivo: c.arquivo ?? '', ancora: null, em: nn(c.em) ?? 0, duracao: nn(c.duracao),
    corte: Array.isArray(c.corte) ? [nn(c.corte[0]) ?? 0, nn(c.corte[1])] : null,
    fade_in: nn(c.fade_in ?? c.fade), fade_out: nn(c.fade_out ?? c.fade), volume: nn(c.volume), repetir: !!c.repetir, duck: !!c.duck,
    posicao: c.posicao ?? '', x: nn(c.x), y: nn(c.y), tamanho: nn(c.tamanho), opacidade: nn(c.opacidade) };
}
function normTrilha(t, cenas) {
  t = t || {}; const extras = {};
  for (const [k, v] of Object.entries(t)) if (!CONHECIDOS_TRILHA.has(k)) extras[k] = v;
  const clipes = (t.clipes || []).map(c => { const k = normClipe(c); const n = nn(c.cena); k.ancora = n ? (cenas[n - 1]?._id ?? null) : null; return k; });
  return { _id: PROX_ID++, _extras: extras, nome: t.nome ?? '', tipo: t.tipo === 'camada' ? 'camada' : 'audio', volume: nn(t.volume), mudo: !!t.mudo, solo: !!t.solo, bloqueada: !!t.bloqueada, clipes };
}
function normLeg(v) {
  const L = { ativo: true, estilo: '', cor: '', posicao: '', margem: null };
  if (v === false) L.ativo = false;
  else if (typeof v === 'string') L.estilo = v;
  else if (v && typeof v === 'object') { L.estilo = v.estilo ?? ''; L.cor = v.cor ?? ''; L.posicao = v.posicao ?? ''; L.margem = nn(v.margem); }
  return L;
}
function carregarModelo(b) {
  b = b || {};
  const extras = {};
  for (const [k, v] of Object.entries(b)) if (!CONHECIDOS_TOPO.has(k)) extras[k] = v;
  const mus = typeof b.musica === 'string' ? { humor: b.musica } : (b.musica || {});
  const pers = (b.personagens && typeof b.personagens === 'object' && !Array.isArray(b.personagens))
    ? Object.entries(b.personagens).map(([n, v]) => normPers(n, v)) : [];
  NOMES_PERS = pers.map(p => p.nome);
  const img = (b.imagens && typeof b.imagens === 'object') ? b.imagens : {}; const imgExtras = {};
  for (const [k, v] of Object.entries(img)) if (!CONHECIDAS_IMG.has(k)) imgExtras[k] = v;
  const mix = (b.mixagem && typeof b.mixagem === 'object') ? b.mixagem : {}; const mixExtras = {};
  for (const [k, v] of Object.entries(mix)) if (!['voz', 'efeitos', 'ambiente', 'ducking'].includes(k)) mixExtras[k] = v;
  const cenas = (b.cenas || []).map(normCena);
  return {
    _extras: extras,
    titulo: b.titulo ?? '', plataforma: b.plataforma ?? '', formato: b.formato ?? '', fps: nn(b.fps), voz: b.voz ?? '',
    velocidade: nn(b.velocidade), estilo_visual: b.estilo_visual ?? '', musica: { humor: mus.humor ?? '', volume: nn(mus.volume) },
    legendas: normLeg(b.legendas), pausa: nn(b.pausa), transicao: b.transicao ?? '', transicao_duracao: nn(b.transicao_duracao),
    sfx_transicao: b.sfx_transicao ?? '', abertura: !!b.abertura, cenas, personagens: pers,
    ambiente: b.ambiente ?? '', mixagem: { _extras: mixExtras, voz: nn(mix.voz), efeitos: nn(mix.efeitos), ambiente: nn(mix.ambiente), ducking: nn(mix.ducking) },
    imagens: { _extras: imgExtras, provedor: img.provedor ?? '', modelo: img.modelo ?? '', url: img.url ?? '', negativo: img.negativo ?? '',
      passos: nn(img.passos), cfg: nn(img.cfg), workflow: img.workflow ?? '', workflow_referencia: img.workflow_referencia ?? '' },
    video_ia: (() => { const v = (b.video_ia && typeof b.video_ia === 'object') ? b.video_ia : {}; const ex = {};
      for (const [k, x] of Object.entries(v)) if (!CONHECIDAS_VIDEO_IA.has(k)) ex[k] = x;
      return { _extras: ex, url: v.url ?? '', workflow: v.workflow ?? '', quadros: nn(v.quadros), fps: nn(v.fps), ajuste: v.ajuste ?? '', todas: !!v.todas }; })(),
    gravacao: (() => { const g = (b.gravacao && typeof b.gravacao === 'object') ? b.gravacao : {}; const ex = {};
      for (const [k, x] of Object.entries(g)) if (!CONHECIDAS_GRAVACAO.has(k)) ex[k] = x;
      return { _extras: ex, whisper: g.whisper === true, idioma: g.idioma ?? '', modelo: g.modelo ?? '', tratar: g.tratar === false ? 'desligado' : (g.tratar ?? '') }; })(),
    trilhas: (Array.isArray(b.trilhas) ? b.trilhas : []).map(t => normTrilha(t, cenas)),
    marcadores: (Array.isArray(b.marcadores) ? b.marcadores : []).map(normMarc).filter(Boolean),
  };
}
function exportClipe(k, tipo) {
  const o = { arquivo: k.arquivo }; const i = k.ancora ? D.cenas.findIndex(c => c._id === k.ancora) : -1;
  if (i >= 0) o.cena = i + 1;
  o.em = Math.round(k.em * 100) / 100;
  Object.assign(o, lim({ duracao: k.duracao, fade_in: k.fade_in, fade_out: k.fade_out }));
  if (k.corte && !(k.corte[0] === 0 && k.corte[1] == null)) o.corte = [k.corte[0], k.corte[1] ?? null];
  if (tipo === 'audio') { if (k.volume != null && k.volume !== 1) o.volume = k.volume; if (k.repetir) o.repetir = true; if (k.duck) o.duck = true; }
  else Object.assign(o, lim({ posicao: k.posicao, x: k.x, y: k.y, tamanho: k.tamanho, opacidade: k.opacidade }));
  return Object.assign(o, k._extras);
}
function exportCam(c) {
  if (c.keyframes.length >= 1) {
    return lim({ easing: c.easing, keyframes: c.keyframes.map(k => lim({ t: k.t, zoom: k.zoom, x: k.x, y: k.y })) });
  }
  if (!c.preset && c.zoom == null && !c.easing) return undefined;
  if (c.zoom == null && !c.easing) return c.preset;
  return lim({ preset: c.preset, zoom: c.zoom, easing: c.easing });
}
function exportPers(p) {
  const o = lim({ descricao: p.descricao, voz: p.voz, genero: p.genero, tom: p.tom, referencia: p.referencia, semente: p.semente });
  const chaves = Object.keys(o);
  if (!Object.keys(p._extras).length && (chaves.length === 0 || (chaves.length === 1 && chaves[0] === 'descricao'))) return p.descricao || '';
  return Object.assign(o, p._extras);
}
function exportCena(c) {
  const o = lim({ narracao: c.narracao.trim() ? c.narracao : '', visual: c.visual, imagem: c.imagem, video: c.video, busca: (c.busca || '').trim(), narracao_audio: (c.narracao_audio || '').trim() });
  const falas = c.falas.filter(f => f.texto.trim()).map(f => lim({ personagem: f.personagem, texto: f.texto, emocao: f.emocao }));
  if (falas.length) o.falas = falas;
  const planos = (c.planos_txt || '').split('\n').map(s => s.trim()).filter(Boolean).map(s => {
    const k = s.lastIndexOf(' @ ');                       // "descrição @ palavra": o corte acontece nessa palavra da fala
    return k > 0 && s.slice(k + 3).trim() ? { visual: s.slice(0, k).trim(), em: s.slice(k + 3).trim() } : s;
  });
  if (planos.length) o.planos = planos;
  if ((c.capitulo || '').trim()) o.capitulo = c.capitulo.trim();
  if (c.emocao) o.emocao = c.emocao;
  if (c.personagens) o.personagens = c.personagens;
  if (c.corte[0] != null || c.corte[1] != null) o.corte = [c.corte[0] ?? 0, c.corte[1] ?? null];
  if (c.velocidade_video != null && c.velocidade_video !== 1) o.velocidade_video = c.velocidade_video;
  Object.assign(o, lim({ duracao: c.duracao, pausa: c.pausa, transicao: c.transicao, musica: c.musica, ambiente: c.ambiente, semente: c.semente }));
  if (c.ia === 'nao') o.movimento_ia = false; else if (c.ia === 'sim') o.movimento_ia = c.ia_prompt.trim() ? c.ia_prompt.trim() : true;
  const cam = exportCam(c.camera); if (cam !== undefined) o.camera = cam;
  const sfx = c.sfx.filter(e => e.nome).map(e => (e.em == null && e.volume == null) ? e.nome : lim({ nome: e.nome, em: e.em, volume: e.volume }));
  if (sfx.length) o.sfx = sfx;
  const textos = c.textos.filter(t => t.texto.trim()).map(t => {
    const x = lim({ texto: t.texto, em: t.em, duracao: t.duracao, posicao: t.posicao, animacao: t.animacao, estilo: t.estilo, cor: t.cor, tamanho: t.tamanho });
    return Object.keys(x).length === 1 ? x.texto : x;
  });
  if (textos.length) o.textos = textos;
  return Object.assign(o, c._extras);
}
function exportar() {
  const o = lim({ titulo: D.titulo, plataforma: D.plataforma, formato: D.formato, fps: D.fps, voz: D.voz, velocidade: D.velocidade,
    estilo_visual: D.estilo_visual });
  const mus = lim({ humor: D.musica.humor, volume: D.musica.volume }); if (Object.keys(mus).length) o.musica = mus;
  if (!D.legendas.ativo) o.legendas = false;
  else { const l = lim({ estilo: D.legendas.estilo, cor: D.legendas.cor, posicao: D.legendas.posicao, margem: D.legendas.margem }); if (Object.keys(l).length) o.legendas = l; }
  Object.assign(o, lim({ pausa: D.pausa, transicao: D.transicao, transicao_duracao: D.transicao_duracao, sfx_transicao: D.sfx_transicao }));
  if (D.abertura) o.abertura = true;
  if (D.ambiente) o.ambiente = D.ambiente;
  { const M = D.mixagem; const mx = Object.assign(lim({ voz: M.voz, efeitos: M.efeitos, ambiente: M.ambiente, ducking: M.ducking }), M._extras); if (Object.keys(mx).length) o.mixagem = mx; }
  Object.assign(o, D._extras);
  if (D.personagens.length) { o.personagens = {}; D.personagens.forEach(p => { if (p.nome.trim()) o.personagens[p.nome.trim()] = exportPers(p); }); }
  const I = D.imagens; const img = Object.assign(lim({ provedor: I.provedor, modelo: I.modelo, url: I.url, negativo: I.negativo, passos: I.passos, cfg: I.cfg, workflow: I.workflow, workflow_referencia: I.workflow_referencia }), I._extras);
  if (Object.keys(img).length) o.imagens = img;
  { const V = D.video_ia; const vi = Object.assign(lim({ url: V.url, workflow: V.workflow, quadros: V.quadros, fps: V.fps, ajuste: V.ajuste }), V.todas ? { todas: true } : {}, V._extras);
    if (Object.keys(vi).length) o.video_ia = vi; }
  { const G = D.gravacao; const gv = Object.assign(lim({ idioma: G.idioma, modelo: G.modelo }), G.whisper ? { whisper: true } : {},
      G.tratar === 'desligado' ? { tratar: false } : lim({ tratar: G.tratar }), G._extras);
    if (Object.keys(gv).length) o.gravacao = gv; }
  o.cenas = D.cenas.map(exportCena);
  if (D.marcadores.length) o.marcadores = [...D.marcadores].sort((a, b) => a.em - b.em).map(m => lim({ em: r2(m.em), nome: m.nome }));
  if (D.trilhas.length) o.trilhas = D.trilhas.map(t => Object.assign(lim({ nome: t.nome, tipo: t.tipo, volume: t.tipo === 'audio' ? t.volume : null }),
    t.mudo ? { mudo: true } : {}, t.solo ? { solo: true } : {}, t.bloqueada ? { bloqueada: true } : {}, { clipes: t.clipes.map(k => exportClipe(k, t.tipo)) }, t._extras));
  return o;
}

/* ====================== cálculos para a tela ====================== */
const preset = () => OP.plataformas?.[D.plataforma] || {};
const formatoEf = () => D.formato || preset().formato || 'horizontal';
const transicaoEf = c => c.transicao || D.transicao || preset().transicao || 'fade';
function dimensoes() { return OP.formatos?.[formatoEf()] || [1920, 1080]; }
const PAUSA_RE = /\[\s*(?:pausa|pause)\s*:\s*(\d+(?:[.,]\d+)?)\s*(?:s|seg|segundos?)?\s*\]/gi;   // [pausa: 1.5s]: silêncio exato na fala
const falado = c => (c.falas.some(f => f.texto.trim()) ? c.falas.map(f => f.texto).join(' ') : c.narracao).replace(PAUSA_RE, ' ').replace(/\s{2,}/g, ' ').trim();
const pausasMarcadas = c => [...(c.falas.some(f => f.texto.trim()) ? c.falas.map(f => f.texto).join(' ') : c.narracao).matchAll(PAUSA_RE)]
  .reduce((t, m) => t + Math.min(10, parseFloat(m[1].replace(',', '.'))), 0);
const nFalas = c => c.falas.filter(f => f.texto.trim()).length;
function calcular() {
  const vel = D.velocidade || 1, pausaG = D.pausa ?? 0.7, n = D.cenas.length; let t = 0; const arr = [];
  D.cenas.forEach((c, i) => {
    const pal = falado(c) ? falado(c).split(/\s+/).length : 0;
    let lead = 0, fala = 0, dur;
    if (pal) { fala = Math.max(1.2, pal / (2.6 * vel)) + 0.3 * Math.max(0, nFalas(c) - 1) + pausasMarcadas(c); lead = 0.4; dur = lead + fala + (c.pausa ?? pausaG) + (i === n - 1 ? 1.2 : 0); }
    else dur = c.duracao ?? ((c.video && c.corte[0] != null && c.corte[1] != null && c.corte[1] > c.corte[0])
      ? (c.corte[1] - c.corte[0]) / (c.velocidade_video || 1) : 3);
    arr.push({ ini: t, dur, lead, fala }); t += dur;
  });
  if (REAL && REAL.inicios.length === n) {
    arr.forEach((a, i) => { a.ini = REAL.inicios[i]; a.dur = REAL.duracoes[i]; a.fala = Math.min(a.fala, Math.max(0, a.dur - a.lead)); });
    return { cenas: arr, total: REAL.duracao, real: true };
  }
  return { cenas: arr, total: t, real: false };
}
function humoresPorCena() { let atual = D.musica.humor || 'calmo'; return D.cenas.map(c => { if (c.musica) atual = c.musica; return atual; }); }
const resumo = c => (falado(c) || c.visual.trim() || c.textos[0]?.texto || (c.video ? '▶ ' + c.video : c.imagem) || 'Cena vazia').slice(0, 60);
const tipoCena = c => c.video ? 'vídeo' : c.imagem ? 'imagem' : c.busca ? 'banco' : 'IA';

/* ====================== construção de campos ====================== */
function campo(rot, el, dica) { return h('label', { class: 'campo' }, h('span', { class: 'rot' }, rot), el, dica ? h('small', {}, dica) : null); }
function ligar(el, obj, chave, o = {}) {
  const ev = (el.tagName === 'SELECT' || el.type === 'checkbox') ? 'change' : 'input';
  el.addEventListener(ev, () => {
    let v = el.type === 'checkbox' ? el.checked : el.value;
    if (o.num) v = (v === '' || v === null) ? null : Number(v);
    obj[chave] = v;
    // digitar não pode reconstruir o inspetor (o campo perderia o foco a cada letra); só menus e caixas
    mudou(!!o.estrutural && ev === 'change');
  });
  return el;
}
const entrada = (obj, k, o = {}) => ligar(h('input', { type: 'text', value: obj[k] ?? '', placeholder: o.ph, list: o.lista }), obj, k, o);
const numero = (obj, k, o = {}) => ligar(h('input', { type: 'number', value: obj[k] ?? '', min: o.min, max: o.max, step: o.step || 'any', placeholder: o.ph }), obj, k, { ...o, num: true });
const area = (obj, k, o = {}) => ligar(h('textarea', { rows: o.linhas || 3, placeholder: o.ph }, obj[k] ?? ''), obj, k, o);
const caixa = (obj, k, o = {}) => ligar(h('input', { type: 'checkbox', checked: !!obj[k] }), obj, k, o);
function selecao(obj, k, opcoes, o = {}) {
  const el = h('select', {}, opcoes.map(([v, r]) => h('option', { value: v }, r)));
  el.value = obj[k] ?? ''; return ligar(el, obj, k, o);
}
const lista = (arr, vazio) => [['', vazio], ...arr.map(v => [v, v])];
function cor(obj, k, padrao) {
  const c = h('input', { type: 'color', value: (obj[k] || padrao).toLowerCase() });
  const x = h('button', { type: 'button', class: 'btn pequeno', title: 'Voltar à cor padrão', hidden: !obj[k],
    onclick: ev => { ev.preventDefault(); obj[k] = ''; c.value = padrao.toLowerCase(); x.hidden = true; mudou(false); } }, 'padrão');
  c.addEventListener('input', () => { obj[k] = c.value.toUpperCase(); x.hidden = false; mudou(false); });
  return h('span', { class: 'cor' }, c, x);
}
function secao(titulo, ...filhos) {
  const d = h('details', {}, h('summary', {}, titulo), ...filhos);
  d.open = ABERTO[titulo] !== false && (ABERTO[titulo] ?? true);
  d.addEventListener('toggle', () => { ABERTO[titulo] = d.open; });
  return d;
}

