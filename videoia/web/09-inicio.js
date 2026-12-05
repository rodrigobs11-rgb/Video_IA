'use strict';
/* ====================== início ====================== */
function preencherListas() {
  const dl = (id, itens) => { const el = $('#' + id); el.replaceChildren(...itens.map(v => h('option', { value: v }))); };
  dl('dl-vozes', OP.vozes);
  const ext = s => s.slice(s.lastIndexOf('.')).toLowerCase();
  dl('dl-img', OP.arquivos.filter(a => ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'].includes(ext(a))));
  dl('dl-aud', OP.arquivos.filter(a => ['.mp3', '.wav', '.m4a', '.ogg', '.flac', '.aac', '.opus'].includes(ext(a))));
  dl('dl-vid', OP.arquivos.filter(a => ['.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v'].includes(ext(a))));
}
async function iniciar() {
  OP = await api('/api/opcoes');
  if (OP.erro) { document.body.textContent = OP.erro; return; }
  const r = await api('/api/roteiro');
  $('#nomeArq').textContent = OP.arquivo;
  if (r.erro) { D = carregarModelo({}); avisar(r.erro); } else D = carregarModelo(r.dados);
  preencherListas();
  document.querySelectorAll('.abas button').forEach(b => b.addEventListener('click', () => { ABA = b.dataset.aba; desenharInspetor(); }));
  document.querySelectorAll('#segModo button').forEach(b => b.addEventListener('click', () => { MODO = b.dataset.modo; desenharPalco(); atualizarCabeca(); }));
  $('#btnNova').onclick = novaCena; $('#btnDup').onclick = duplicar; $('#btnDel').onclick = excluir;
  $('#btnSobe').onclick = () => mover(SEL, SEL - 1); $('#btnDesce').onclick = () => mover(SEL, SEL + 1);
  $('#btnLivro').onclick = abrirLivro; $('#btnTema').onclick = abrirTema; $('#livroFechar').onclick = () => $('#dlgLivro').close(); $('#bancoFechar').onclick = () => $('#dlgBanco').close();
  $('#btnCancelar').onclick = async () => { if (!JOB) return; $('#btnCancelar').disabled = true; await api('/api/cancelar', { id: JOB }); };
  $('#btnSalvar').onclick = salvar; $('#btnGerar').onclick = () => gerar(false); $('#btnPrevia').onclick = () => gerar(true);
  $('#zoomTl').addEventListener('input', () => definirZoom(Number($('#zoomTl').value)));
  $('#btnZoomMais').onclick = () => zoomNoCursor(1.25); $('#btnZoomMenos').onclick = () => zoomNoCursor(1 / 1.25);
  $('#btnAjustar').onclick = ajustarZoom; $('#btnTocar').onclick = tocarPausar;
  $('#btnAtalhos').onclick = abrirAtalhos; $('#atalhosFechar').onclick = () => $('#dlgAtalhos').close();
  $('#tlCorpo').addEventListener('wheel', e => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault(); const r = $('#tlCorpo').getBoundingClientRect();
    definirZoom(ppsAtual() * (e.deltaY < 0 ? 1.15 : 1 / 1.15), Math.max(0, e.clientX - r.left - 100));
  }, { passive: false });
  $('#btnCortar').onclick = cortar; $('#btnDesfaz').onclick = desfazer; $('#btnRefaz').onclick = refazer;
  $('#btnTrAudio').onclick = () => novaTrilha('audio'); $('#btnTrCamada').onclick = () => novaTrilha('camada');
  const pl = $('#player');
  pl.addEventListener('timeupdate', () => {
    atualizarCabeca(); const T = calcular(); if (!T.real) return;
    const i = T.cenas.findIndex(a => pl.currentTime >= a.ini && pl.currentTime < a.ini + a.dur);
    if (i !== TOCANDO) { TOCANDO = i; document.querySelectorAll('.bloco.cena-b').forEach((b, k) => b.classList.toggle('tocando', k === i)); }
  });
  pl.addEventListener('play', () => { atualizarBotaoTocar(); ligarVU(); if (!QUADRO_TOCAR) QUADRO_TOCAR = requestAnimationFrame(seguirReproducao); });
  pl.addEventListener('pause', atualizarBotaoTocar); pl.addEventListener('ended', atualizarBotaoTocar);
  new ResizeObserver(ajustarMoldura).observe($('#palco'));
  window.addEventListener('keydown', e => {
    const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && k === 's') { e.preventDefault(); salvar(); return; }
    if (k === 'escape') { fecharPop(); return; }
    const alvo = e.target.closest ? e.target : document.body;
    if (alvo.closest('input,textarea,select,[contenteditable]')) return;
    if (document.querySelector('dialog[open]')) return;            // com uma janela aberta, não mexe na linha do tempo
    const noVideo = !!alvo.closest('video'), noBotao = !!alvo.closest('button,a');
    const passo = e.shiftKey ? 1 : 0.1, selTexto = String(getSelection()).length > 0;
    if (ctrl) {
      if (k === 'z') { e.preventDefault(); e.shiftKey ? refazer() : desfazer(); }
      else if (k === 'y') { e.preventDefault(); refazer(); }
      else if (k === 'c' && !selTexto && copiarItem()) { e.preventDefault(); status('Item copiado.', 1500); }
      else if (k === 'x' && !selTexto && copiarItem()) { e.preventDefault(); excluirItem(); status('Item recortado.', 1500); }
      else if (k === 'v' && AREA) { e.preventDefault(); colar(); }
      else if (k === 'd') { e.preventDefault(); if (!duplicarItem()) duplicar(); }
      else if (!noVideo && k === 'arrowleft') { e.preventDefault(); irMarcador(-1); }
      else if (!noVideo && k === 'arrowright') { e.preventDefault(); irMarcador(1); }
      return;
    }
    if (e.altKey) return;
    if (k === 'delete' || k === 'backspace') { e.preventDefault(); if (!excluirMarcador() && !excluirItem()) excluir(); }
    else if (k === 's') { e.preventDefault(); cortar(); }
    else if (k === 'm') { e.preventDefault(); novoMarcador(); }
    else if (k === '?') { e.preventDefault(); abrirAtalhos(); }
    else if (noVideo) return;                                      // o player tem as próprias setas e espaço
    else if (k === ' ') { if (noBotao) return; e.preventDefault(); tocarPausar(); }
    else if (k === 'arrowleft') { e.preventDefault(); moverCursor(-passo); }
    else if (k === 'arrowright') { e.preventDefault(); moverCursor(passo); }
    else if (k === 'home') { e.preventDefault(); irCursor(0); }
    else if (k === 'end') { e.preventDefault(); irCursor(calcular().total); }
    else if (k === 'pageup') { e.preventDefault(); irCena(-1); }
    else if (k === 'pagedown') { e.preventDefault(); irCena(1); }
    else if (k === ',' || k === '<') { if (empurrarItem(-passo)) e.preventDefault(); }
    else if (k === '.' || k === '>') { if (empurrarItem(passo)) e.preventDefault(); }
    else if (k === '+' || k === '=') { e.preventDefault(); zoomNoCursor(1.25); }
    else if (k === '-' || k === '_') { e.preventDefault(); zoomNoCursor(1 / 1.25); }
    else if (k === '0') { e.preventDefault(); ajustarZoom(); }
  });
  window.addEventListener('beforeunload', e => { if (SUJO) { e.preventDefault(); e.returnValue = ''; } });
  ULT = JSON.stringify(D); redesenhar(true); agendarValidacao();
}
iniciar();
