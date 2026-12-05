# Guia de validação: o que só você pode conferir

Tudo abaixo roda no SEU computador. Eu testei com serviços simulados e nunca ouvi nenhum áudio; este guia
cobre o que ficou sem verificação. Cada passo diz o que rodar, o que esperar e o que me mandar de volta.
Pode parar em qualquer passo: eles são independentes, mas a ordem vai do mais simples ao mais pesado.

Antes de tudo: `pip install -r requirements.txt` e, dentro da pasta do programa, `python -m videoia --diagnostico`.

## 1. Ambiente (2 minutos)
- Rode: `python -m videoia --diagnostico`
- Esperado: FFmpeg OK (se faltar: `python -m videoia --instalar-ffmpeg`). Serviços que você não configurou aparecem como PULADO, o que é normal.
- Me mande: o texto inteiro da saída (as chaves nunca aparecem nele).

## 2. Vídeo sem nenhum serviço externo (5 minutos)
- Rode: `python -m videoia exemplos/cafe.yaml --imagens procedural --voz-motor silencio --rapido -o teste1.mp4`
- Esperado: um MP4 curto com imagens abstratas, legendas, música e efeitos, sem voz.
- Conferir: abre no seu player? Legendas legíveis? Transições sem pulo? Volume da música confortável?

## 3. Voz offline Kokoro: ouvir de verdade (10 minutos, baixa ~120 MB uma vez)
- Rode: `pip install kokoro-onnx`, depois `python -m videoia --instalar-voz`
- Rode: `python -m videoia exemplos/dialogo_farol.yaml --imagens procedural --voz-motor kokoro --rapido -o teste2.mp4`
- Conferir de ouvido: o português está compreensível? A entonação é aceitável? Narrador e personagens soam diferentes?
  (Só há uma voz feminina, então duas personagens femininas soam iguais: é um limite conhecido.) A fala demora ~2 s por segundo de áudio só com CPU.
- Me mande: nota de 1 a 5 para clareza e naturalidade, e trechos que soaram errados (palavra e cena).

## 4. Correção de áudio: ouvir antes e depois (10 minutos)
- Grave 20 a 30 s da sua voz (celular serve), com 1 s de silêncio no começo. Salve como `minha.m4a`.
- Rode: `python -m videoia --tratar-audio minha.m4a --nivel-tratamento suave -o minha_suave.wav`, e repita com `medio` e `forte`.
- Ele imprime fala, ruído de fundo, pico e relação sinal/ruído, antes e depois. Esses números são medidas, não audição.
- Conferir de ouvido: o chiado diminuiu? A voz ficou "metálica" ou "debaixo d'água" em algum nível? Qual nível você usaria?
- Me mande: qual nível soou melhor, e se algum soou ruim (e como: metálico, abafado, picotado).

## 5. Gravação própria numa cena (10 minutos)
- Copie `exemplos/cafe.yaml`, e numa cena troque a `narracao` por `narracao_audio: minha.m4a` (mantendo `narracao` com o texto falado para a legenda).
- Rode com `--imagens procedural --rapido`. Em Projeto → Gravação própria, no editor (`python -m videoia --interface`), você também liga o Whisper.
- Conferir: sua voz está no vídeo, no nível certo em relação à música? A legenda acompanha a fala? (Sem Whisper os tempos são estimados.)
- Com Whisper (`pip install faster-whisper`; baixa ~480 MB do modelo `small` na 1ª vez): ligue `gravacao: {whisper: true}` e compare o ritmo da legenda.
- Me mande: se a legenda ficou adiantada/atrasada e por quanto (aprox.), e o texto que o Whisper errou.

## 6. Imagens por IA reais (só se você for usar)
Escolha o que você tem; não precisa de todos.
- **ComfyUI local** (a sua escolha de 30/11): `python -m videoia --validar-workflow meu_workflow.json`, depois `python -m videoia meu.yaml --teste-real`.
- **Pollinations / API paga:** `--teste-real` com `--imagens pollinations` (ou o provedor configurado).
- O `--teste-real` gera UMA cena, mostra a conta antes e pede confirmação. Ele grava `teste_real/quadro.png` e `relatorio.txt`.
- Conferir: a imagem é a que você descreveu? O personagem se parece com o retrato de `--referencias`?
- Me mande: o `relatorio.txt` e uma descrição (ou o `quadro.png`).

## 6b. Episódio longo em anime (só com modelo de texto e ComfyUI)
- Configure `VIDEOIA_LLM_URL`, `VIDEOIA_LLM_KEY` e `VIDEOIA_LLM_MODELO` (serve o Ollama local), e rode:
  `python -m videoia --historia "sua premissa" --minutos 5 --estilo anime -o ep.yaml`
- Leia o `ep.yaml` (ou abra no editor). Depois `--estimar`, `--referencias` e `--teste-real ep.yaml`.
- Conferir: a história faz sentido e continua entre os atos? Os personagens têm aparências fixas e as imagens os repetem?
- Me mande: o que o modelo errou (repetiu, esqueceu personagem, inventou nomes demais), e a cara dos personagens entre cenas.

## 7. Um livro real (15 minutos)
- Rode: `python -m videoia --importar seu_livro.epub --listar-capitulos`, depois `--importar seu_livro.epub --capitulo 1`. Ele grava o `.yaml` e um `_storyboard.md` ao lado do livro.
- Abra o `.yaml` gerado (ou use `--interface` nele) e confira: as cenas cortam em lugares naturais? As falas foram atribuídas aos personagens certos? Cabeçalhos de página sumiram?
- Me mande: quantas falas foram atribuídas errado (de umas 20 que você olhar) e o tipo de erro (nome, "disse ele/ela", aspas).

## 8. Editor com mouse e trackpad (10 minutos)
- Rode: `python -m videoia --interface exemplos/cafe.yaml`. Arraste cenas, corte (`S`), mexa nas trilhas, use o zoom e as teclas `?` (lista de atalhos).
- Me mande: o que travou, ficou confuso ou não respondeu. Só foi testado num navegador automatizado.

## 9. O programa `.exe` (Windows)
- O GitHub montou o `.exe`, mas ninguém o abriu de verdade. Baixe-o do workflow "executavel" e rode `videoia.exe --listar`, depois `videoia.exe --interface`.
- Me mande: se abriu, se o editor aparece, se um vídeo curto sai.

## Como me devolver o resultado
Cole numa mensagem: o número do passo, "ok" ou o que deu errado, e o texto do erro (a última linha vale mais que a primeira).
Com isso eu corrijo o que falhou e atualizo o plano. Nada aqui envia seus arquivos para lugar nenhum além dos serviços que você mesmo configurou.
