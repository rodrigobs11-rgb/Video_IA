# videoia

Cria vídeos completos a partir de um **roteiro** (arquivo YAML): imagens geradas por IA com
câmera animada, **dublagem** em pt-BR, **música**, **efeitos sonoros**, **legendas animadas
palavra por palavra**, **textos na tela** e **transições** — tudo com um comando, ou pelo
**editor visual** no navegador.

```
roteiro.yaml ─► vozes ─► imagens/vídeos ─► câmera ─► trilha ─► transições + legendas ─► MP4
```

> **Primeiro uso:** o `GUIA_VALIDACAO.md` traz 9 passos curtos para conferir no seu computador o que eu não pude ouvir nem testar (voz, áudio tratado, serviços de imagem, livro real, editor).

## Instalação

1. Instale o **Python 3.10+**.
2. `pip install -r requirements.txt`
3. **FFmpeg**: se você já tem (5 ou mais novo, no PATH: `ffmpeg -version`), nada a fazer. Se não tem, rode
   `python -m videoia --instalar-ffmpeg` (veja a seção *FFmpeg pronto* abaixo). No macOS: `brew install ffmpeg`.

## Uso rápido

```bash
# prévia rápida (baixa resolução) e versão final
python -m videoia exemplos/vitrine_tiktok.yaml --rapido
python -m videoia exemplos/vitrine_tiktok.yaml -o meu_video.mp4

# o mesmo roteiro no formato de outra plataforma, sem editar o arquivo
python -m videoia exemplos/cafe.yaml --plataforma youtube

# editor visual (abre no navegador)
python -m videoia --interface exemplos/vitrine_tiktok.yaml

# listar vozes, transições, câmeras, efeitos, músicas e presets
python -m videoia --listar-vozes
python -m videoia --listar
```

Opções: `--rapido`, `--plataforma`, `--voz-motor {auto,kokoro,edge,piper,espeak,silencio,openai,elevenlabs}`,
`--imagens {auto,pollinations,a1111,openai,procedural}`, `--sem-legendas`, `--semente N` (muda imagens e
música), `--trabalho PASTA` (cache), `--paralelo N` (cenas animadas ao mesmo tempo; padrão: núcleos
do PC, até 4), `--codificacao {rapida,equilibrada,melhor}`, `--interface`, `--porta N`.

Os arquivos intermediários ficam em `<saida>_trabalho/` e são reaproveitados: se você mudar
só uma cena, só ela é refeita.

## Roteiro inteligente: de um livro para um vídeo

Transforma um livro ou capítulo (`.txt .md .docx .epub .pdf`) em roteiro, com storyboard e prompts de imagem.
Funciona **offline** e sem IA generativa: são regras de texto em português, então o resultado é um
rascunho para você revisar no editor.

```bash
python -m videoia --importar livro.epub --listar-capitulos
python -m videoia --importar livro.epub --capitulo 3 --palavras 40 --plataforma tiktok \
    --personagem "Marta=mulher jovem, cabelo ruivo, casaco azul" --estilo "aquarela, cores suaves"
python -m videoia --interface livro_capitulo-3-a-escada.yaml     # revisar, gerar a prévia e o vídeo
```

`--capitulo` aceita `3`, `2-4`, `1,3` ou `todos`. Ele gera o `.yaml` e um `_storyboard.md` ao lado.
No editor, o botão **Importar livro** faz o mesmo: escolha o arquivo da pasta (ou cole o texto), marque os
capítulos, ajuste o tamanho das cenas, descreva os personagens e use as cenas no projeto ou adicione ao final.

| Etapa | O que o programa faz |
|---|---|
| Leitura | `.docx`, `.epub` e `.pdf` (este com `pdftotext`, do pacote poppler-utils); junta linhas quebradas, corrige acentos de arquivos antigos e **tira cabeçalhos/rodapés de página repetidos** (“Dom Casmurro — 23”, “Página 5”; só se aparecerem 4+ vezes a intervalos regulares) e números de página soltos |
| Capítulos | reconhece “Capítulo 3”, “Chapter 3”, prólogo/epílogo, `# Título` do markdown e numerais soltos (I, II…); junta o subtítulo ao título |
| Cenas | agrupa frases em cenas de ~45 palavras (≈ 18 s), cortando de preferência no fim do parágrafo; tira travessões e marcas que atrapalham a voz |
| Personagens | nomes próprios que se repetem; a descrição que você dá fica em `personagens:` do YAML e é aplicada a toda imagem em que o nome aparece |
| Diálogos | falas com travessão **ou entre aspas** (`"…"`, `“…”`, `«…»`) viram `falas:` com o personagem e a emoção (pelo verbo: “sussurrou”, “gritou”…); “— disse Marta” / “, respondeu Tomás,” não é lido em voz alta, e uma fala partida (“Vi sim”, respondeu Tomás, “e tive medo.”) volta inteira. Palavra entre aspas no meio da frase (a palavra “saudade”) continua narração; sem indicação de quem fala, alterna entre os dois últimos que falaram |
| Humor | tenso, épico, alegre, inspirador ou calmo por palavras-chave → música por cena, e câmera (zoom) nas cenas tensas/épicas |
| Prompt | ação principal da cena, local (floresta, mar, castelo…), clima (amanhecer, noite, chuva…), enquadramento e atmosfera |
| Efeitos | sugere um efeito quando há ação (porta → click, trovão → impacto, vento → whoosh…) |

O que ele **não** faz: não descreve a aparência dos personagens por conta própria (você informa), e os
prompts reaproveitam a frase do livro em vez de reescrevê-la. A atribuição de falas é uma **heurística**:
sem indicação (“disse Marta”), alterna entre os dois últimos que falaram. “Disse ele/ela” é resolvido pelo gênero do personagem (pela descrição — “mulher”, “senhor”… — ou, sem ela, pelo fim do nome, -a/-o); com dois candidatos do mesmo gênero não chuta.
Revise as falas no editor (aba da cena → *Personagens e falas*) antes de gerar a voz.

## Limites do roteiro

O roteiro recusa, com mensagem clara, valores que travariam ou encheriam o disco: até **500 cenas** (use `--lote` para dividir), `fps` de 1 a 60, duração de cena até 3.600 s, `pausa` de 0 a 30 s e `velocidade` da voz de 0,5 a 2. Quando as legendas estão ligadas, um texto na tela posicionado na mesma faixa da legenda (`baixo` por padrão) sobe para não ficar por cima dela.

**Cuidado com roteiros de terceiros:** `imagem:`, `video:` e `arquivo:` aceitam caminhos absolutos do seu computador; leia os caminhos antes de renderizar um roteiro que você não escreveu.

## FFmpeg pronto (`--instalar-ffmpeg`)

`python -m videoia --instalar-ffmpeg` baixa um FFmpeg estático do projeto [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds)
(Windows e Linux, x86_64 e arm64): pega a versão estável mais nova da variante `gpl` (traz libx264, que o MP4 precisa), **confere o SHA-256**
da lista publicada, extrai só `ffmpeg` e `ffprobe` para `~/.videoia/ffmpeg`, roda um teste (precisa ter libx264 e AAC) e só então
instala; se algo falhar, o FFmpeg que já funcionava não é tocado. `--refazer` baixa de novo. Depois disso o videoia usa essa cópia sozinho, mas
**um FFmpeg do sistema sempre tem prioridade** (a pasta baixada só entra no fim do PATH quando o sistema não tem ffmpeg/ffprobe).

| Variável | Para quê |
|---|---|
| `VIDEOIA_FFMPEG_DIR` | outra pasta de instalação (padrão `~/.videoia/ffmpeg`) |
| `VIDEOIA_FFMPEG_BUILDS_URL` | outro endereço de releases (espelho interno); só `https://` (http só em localhost), nunca vem de um roteiro |

Pontos de atenção: (1) **não há build para macOS** no FFmpeg-Builds (use `brew install ffmpeg`); (2) o SHA-256 vem do mesmo site do arquivo:
protege de download corrompido, não de um site comprometido; (3) a variante `gpl` tem licença GPL: para uso pessoal não muda nada, mas se você
**distribuir** esses arquivos (por exemplo, dentro do executável) precisa oferecer o código-fonte, e o videoia grava um `ORIGEM.txt` com isso ao lado
(não é aconselhamento jurídico); (4) o `construir_executavel.py` usa este mesmo instalador para pôr o FFmpeg dentro de `dist/videoia/ffmpeg/` quando
não há um no PATH, então no Windows não é mais preciso instalar o FFmpeg antes de gerar o `.exe`. `--diagnostico` mostra qual FFmpeg está em uso.
Testado: download real no Linux x86_64 (n9.0, 63 MB, SHA-256 conferido) e um vídeo completo gerado só com ele; os pacotes de Windows e arm64
foram testados apenas com arquivos simulados (a lógica de escolha e extração), não baixados de verdade.

## Executável (sem instalar Python)

O programa pode ser empacotado como uma pasta com `videoia` (ou `videoia.exe`), o editor e o FFmpeg dentro. **Dois cliques** abrem o
editor no navegador (projetos em `~/videoia`); com argumentos funciona como a linha de comando
(`videoia roteiro.yaml --rapido`). Um executável só roda no sistema em que foi gerado:

| Para gerar | Como |
|---|---|
| **Windows** (`.exe`) | no Windows, com Python 3.10+ (o FFmpeg é baixado sozinho se faltar): dê dois cliques em `construir_windows.bat` (ou `python construir_executavel.py`) |
| **Windows, macOS e Linux sem instalar nada** | suba a pasta para um repositório no GitHub e rode *Actions → Executavel → Run workflow* (`.github/workflows/executavel.yml`); baixe os `.zip` em *Artifacts* |
| **Linux / macOS** | `./construir_linux_mac.sh` |

O resultado fica em `dist/videoia/` (cerca de 280 MB com o FFmpeg; a pasta inteira deve ser mantida junta). Os serviços
opcionais continuam por variáveis de ambiente (veja a tabela acima). O espeak-ng, o Piper, o Kokoro (`kokoro-onnx` e o modelo) e o `pdftotext` não vão dentro: instale à parte se quiser esses recursos (o executável gerado não foi testado com o Kokoro).
Testado: o executável **Linux** gerado aqui renderizou um vídeo (com render em paralelo, usando o FFmpeg empacotado, sem FFmpeg no sistema) e serviu o editor. O
`.exe` do Windows e o app do macOS **não foram gerados nem testados** (só dá para gerar nesses sistemas ou pelo GitHub Actions). Sem
assinatura digital, o Windows pode mostrar o aviso “SmartScreen” na primeira execução.

## Diagnóstico (`--diagnostico`)

Antes do primeiro vídeo, rode `python -m videoia --diagnostico` (ou `videoia --diagnostico` no executável). Ele confere, **sem gerar
nada nem gastar créditos** (só consultas de leitura): pacotes Python, FFmpeg com os codificadores do MP4, escrita e espaço na pasta,
vozes (edge-tts, Piper, eSpeak), e, para cada serviço configurado por variável de ambiente, se ele responde e se a chave é aceita:
modelo de texto (e se o modelo escolhido existe), Pexels e Pixabay (uma busca de teste), voz `openai` compatível, ElevenLabs,
ComfyUI e Stable Diffusion local (`--api`) e Pollinations. Com um roteiro (`--diagnostico meu.yaml`) confere também o que ele usa
(por exemplo, `busca:` sem a chave do banco). Cada linha vem como `[ OK ]`, `[AVISO]`, `[FALHA]` ou `[ - ]` (opcional não configurado) e o
código de saída é 1 se houver falha. As chaves nunca são mostradas. **Não ouve a fala nem vê as imagens**: depois dele, gere um vídeo
curto com `--rapido`. Testado contra servidores simulados; os serviços reais ainda dependem da sua máquina.

### Teste com serviços de verdade (`--teste-real`)

O `--diagnostico` só consulta. Para ver se **gera mesmo**, rode `python -m videoia --teste-real meu.yaml`: o videoia usa a
**primeira cena** do roteiro (sem música nem trilhas; sem roteiro, uma cena de exemplo) com o gerador de imagens, a voz e o banco
que o roteiro escolhe, e grava em `teste_real/` (ou na pasta de `--saida`) o `teste_real.mp4`, um `quadro.png` e o
`relatorio.txt`. Como isso **chama os serviços de verdade e pode gastar créditos**, ele mostra o que vai gerar (a mesma conta do
`--estimar`) e pergunta `Continuar? [s/N]`; `--sim` pula a pergunta. Use `--rapido` para o teste menor (e sem vídeo por IA),
`--imagens` e `--voz-motor` para escolher os motores. O relatório avisa de imagem em branco ou de cor única, de queda na reserva
procedural, de voz muda, baixa ou de reserva (eSpeak) e de qualquer aviso do programa; o código de saída é 1 se algo falhou. **Ele
mede, não julga:** assista ao MP4 e ouça a voz antes de gastar com um vídeo inteiro.

## O que roda sem nada externo

| Parte | Sem serviço externo | Precisa de algo de fora |
|---|---|---|
| Edição, linha do tempo, renderização, legendas animadas, transições, câmera virtual, mixagem | tudo embutido (FFmpeg: `--instalar-ffmpeg` baixa uma vez) | |
| Música, ambientes e efeitos | gerados por código | |
| Correção de áudio de gravações (`--tratar-audio`) | embutida (numpy/scipy) | |
| Imagens | `procedural` (formas e degradês, sem IA) e as suas próprias imagens | IA de imagem: Pollinations (internet), ComfyUI/Stable Diffusion (instalação sua, GPU), API paga |
| Voz | `silencio` (cenas com tempo e legenda, sem fala), a sua própria gravação (`narracao_audio`) e a **voz neural Kokoro**, que roda offline depois de baixar o modelo uma vez (`--instalar-voz`, seção abaixo) | `espeak-ng` ou Piper (instalação sua) ou edge-tts (internet) |
| Legenda de fala existente | texto da `narracao` com tempos estimados | Whisper: `pip install faster-whisper` + modelo baixado uma vez |

O modelo de voz não vai dentro do programa (uns 120 MB, de outro projeto): ele é baixado **uma vez** por `--instalar-voz` e, a partir daí,
a voz roda sem internet. A correção de áudio, ao contrário, é só processamento de sinal e está dentro da ferramenta.

## Voz offline em português do Brasil (Kokoro)

```
pip install kokoro-onnx            # ou: pip install -r requirements-voz.txt (traz o onnxruntime e o fonemizador; não precisa de espeak no sistema)
python -m videoia --instalar-voz   # baixa o modelo (~120 MB) para ~/.videoia/vozes/kokoro, confere o SHA-256 e testa
python -m videoia roteiro.yaml --voz-motor kokoro
```

Com o modelo instalado, o modo `auto` passa a usar o Kokoro **primeiro** (offline, sem depender de serviço); se ele falhar, segue para
edge-tts, espeak e silêncio como antes. Vozes em português do Brasil: `pf_dora` (feminina), `pm_alex` e `pm_santa` (masculinas); você pode
escrever esses nomes em `voz:` (roteiro ou personagem). Qualquer outra voz é trocada pela do mesmo gênero: o narrador padrão vira `pm_alex`,
a personagem com `genero: f` vira `pf_dora`, e um personagem masculino com `tom` negativo vira `pm_santa`.

Velocidade: medida aqui, só com CPU, o Kokoro levou cerca de **2 s de processamento por segundo de fala** (um parágrafo de 56 s de fala levou 108 s); uma GPU ou um processador mais novo muda isso. As vozes de um roteiro são geradas em sequência e ficam em cache: refazer o vídeo não gera de novo o que não mudou.

Limites: só há **uma** voz feminina, então duas personagens femininas soam iguais; a emoção muda só a velocidade e o volume (o modelo não
tem controle de tom, então `tom` positivo e `sussurro` não mudam a cor da voz); os tempos das palavras para a legenda são estimados, como no
eSpeak. O modelo é do projeto kokoro-onnx (licença Apache 2.0); o endereço de download só pode ser trocado pela variável de ambiente
`VIDEOIA_KOKORO_URL` e os dois arquivos são conferidos contra o SHA-256 gravado em `voz_baixar.py` (medido em 02/12/2026). Verificado: o modelo
real gerou fala e um vídeo completo foi renderizado com ele; **ninguém ouviu** o resultado, então a clareza dos acentos e da entonação
é sua avaliação. Os testes automáticos usam um Kokoro simulado.

## Legendas de um áudio ou vídeo pronto (Whisper, opcional)

Para legendar uma fala que **já existe** (uma gravação sua, um vídeo antigo), o videoia usa o Whisper no seu computador, sem enviar o
áudio a nenhum serviço. Instale uma vez com `pip install faster-whisper`; na primeira execução ele baixa o modelo (`small`, uns 480 MB).

```
python -m videoia --transcrever fala.mp3                  # grava fala.srt
python -m videoia --transcrever fala.mp3 -o fala.json     # .srt, .ass, .json (palavra a palavra) ou .txt, pela extensão
python -m videoia --legendar video.mp4                    # grava video_legendado.mp4 com a legenda animada
python -m videoia --legendar video.mp4 --estilo-legenda pop --cor-legenda "#00E5FF" --idioma-audio en --modelo-whisper medium
```

`--idioma-audio` aceita `pt` (padrão), `en`, `es`… ou `auto`; `--modelo-whisper` vai de `tiny` (rápido, erra mais) a `large-v3` (acerta
mais, exige mais memória e tempo). O vídeo original não é alterado. **O reconhecimento erra** nomes próprios, sotaques e trechos com
ruído: abra o `.srt` e confira antes de publicar. Foi testado só com um Whisper simulado (o modelo vem da internet): a ponte com o
`faster-whisper` segue o formato documentado dele, mas não foi rodada com um modelo de verdade.

## Episódio longo em anime, em atos (`--historia`)

Para vídeos de 10 a 20 minutos no estilo "história narrada sobre imagens de anime", uma resposta só do modelo não
serve (ele esquece os personagens e se repete). O `--historia` divide o trabalho: uma chamada para a **ficha**
(título, gancho de abertura, personagens com aparência fixa, humor da trilha, atos) e **uma chamada por ato**, que
recebe a ficha, o resumo dos atos anteriores e as últimas frases narradas.

```bash
export VIDEOIA_LLM_URL=...  VIDEOIA_LLM_KEY=...  VIDEOIA_LLM_MODELO=...     # o mesmo de --tema (serve Ollama)
python -m videoia --historia "um jovem herda uma flor que desperta poderes" --minutos 12 --estilo anime -o episodio.yaml
python -m videoia --interface episodio.yaml                  # LEIA e ajuste a história antes de gerar imagens
python -m videoia episodio.yaml --estimar                    # quantas imagens serão geradas
python -m videoia episodio.yaml --referencias                # retrato fixo de cada personagem (ComfyUI)
python -m videoia episodio.yaml --imagens comfyui            # o vídeo, com o seu workflow
```

- `--minutos` (1 a 60): cerca de 3,5 cenas por minuto; cada cena é **uma imagem** (e, com `video_ia:`, um clipe).
  Um episódio de 12 minutos tem ~42 cenas em 3 atos (4 chamadas ao modelo).
- `--estilo anime` ou `donghua` aplica uma descrição pronta a toda imagem; qualquer outro texto é usado como veio.
  `--personagem "Nome=descrição"` troca a aparência de um personagem da ficha.
- O arquivo é gravado **a cada ato**: se o modelo falhar no ato 7, os seis primeiros já estão no `.yaml`.
- **Série:** `--serie episodio1.yaml` com `--historia "o que acontece agora"` escreve o próximo episódio mantendo os
  personagens (inclusive as descrições que você ajustou à mão), o estilo e o resumo do que já aconteceu (guardado no próprio
  `.yaml` em `resumo_da_historia`, com o número em `episodio`). Um roteiro que não veio do `--historia` também serve: o
  começo e o fim das narrações viram o resumo. Mantém até 8 personagens e os 12 últimos resumos.
- Em cenas de ação o modelo pode pedir de 1 a 3 `planos` (imagens extras, veja abaixo).
- Cenas com narração idêntica a uma já escrita são descartadas; um ato que só repete é recusado.
- A história, os nomes e o mundo são inventados pelo modelo; não é uma cópia de nenhuma obra, mas pode lembrar
  clichês do gênero. Não use trechos, personagens ou imagens de séries existentes sem autorização.
- **Não verificado:** a qualidade da história com um modelo de verdade, a consistência do rosto entre cenas com o seu
  ComfyUI, o ritmo de um episódio de 12 minutos ouvido de ponta a ponta. Testado com um modelo simulado e renderizado
  em MP4 só com imagens procedurais e voz muda.

### Várias imagens na mesma cena (`planos`)

Uma fala de 17 s sobre uma luta não precisa ficar numa imagem parada. `planos:` acrescenta imagens que entram em
**cortes secos** durante a fala, cada imagem com a sua câmera (a da cena, ou o ciclo padrão de zoom e deslocamento).
Cada plano é uma imagem a mais para gerar (o `--estimar` já conta).

**Onde o corte cai:** nos limites da fala, não em partes iguais. Cada corte vai para o começo de uma palavra: o fim de
frase (`. ! ? …`) ou de oração (`, ; :`) mais perto do ponto proporcional da fala, com preferência pelo fim de frase.
Para cortar numa palavra exata, use `em:` (primeira vez que ela é dita depois do corte anterior; sem acento nem pontuação).
Os tempos das palavras são os reais do edge-tts; nas outras vozes e nas suas gravações são estimados, então o corte pode
errar por alguns décimos de segundo. Cena sem fala ou muito curta: partes iguais (com aviso).

```yaml
- narracao: "Kai desviou do golpe, girou o corpo e acertou o peito do rival em cheio."
  visual: "Kai e o rival frente a frente na arena, poeira no ar"
  planos:
    - visual: "close no punho de Kai envolto em luz verde"
      em: "girou"                  # opcional: o corte acontece quando a fala chega nessa palavra
    - "o rival recuando, olhos arregalados"       # sem em: o corte cai num limite de frase
```

Até 7 planos por cena (o `--historia` pede até 3). Não combina com `video`, `busca` nem `movimento_ia` na mesma cena. No
editor: Cena → Conteúdo → **Planos extras** (uma imagem por linha; `descrição @ palavra` para ancorar o corte). A prévia de
uma cena no editor mostra só a imagem principal.

### Capítulos do YouTube e miniatura (`--capitulos`, `--miniatura`)

Para um episódio longo, marque onde começa cada parte e peça os itens de publicação junto com o vídeo:

```yaml
miniatura: {cena: 3, titulo: "A FLOR DESPERTOU"}     # opcional: imagem de fundo (padrão: cena 1) e texto (padrão: o título)
cenas:
  - narracao: "..."
    capitulo: "Abertura"
```

```bash
python -m videoia episodio.yaml --imagens comfyui --capitulos --miniatura
```

- `<video>_capitulos.txt`: uma linha por capítulo (`0:00 Abertura`), com os **tempos reais** do vídeo gerado; cole na descrição.
  O YouTube só mostra capítulos se o primeiro está em 0:00, se há 3 ou mais e se cada um tem 10 s ou mais: o programa
  acrescenta o "Início" que faltar, descarta os curtos demais e avisa o resto.
- `<video>_miniatura.jpg`: 1280x720, até 2 MB, o título em amarelo com contorno sobre a imagem da cena escolhida. A fonte vem
  do sistema (DejaVu, Liberation, Arial ou Helvetica). **Confira**: a imagem de uma cena nem sempre serve de capa, e a
  miniatura é só texto sobre a imagem (sem rostos recortados nem efeitos).
- O `--historia` já marca `capitulo:` na 1ª cena de cada ato e define a `miniatura`. No editor: campo **Abre um capítulo do
  YouTube** na cena (a `miniatura` fica no YAML e o editor a preserva).

## Roteiro por modelo de texto, banco de mídia e lote

Recursos inspirados no [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) (MIT), escritos do zero
para este projeto: tema → roteiro, vídeos de banco gratuito, geração em lote e pausas marcadas na fala.

```bash
export VIDEOIA_LLM_URL=http://127.0.0.1:11434/v1      # Ollama local; ou a URL de um serviço compatível com OpenAI
export VIDEOIA_LLM_MODELO=llama3.1                    # (VIDEOIA_LLM_KEY ou OPENAI_API_KEY para serviços pagos)

# o modelo de texto escreve o roteiro YAML; você revisa no editor
python -m videoia --tema "5 curiosidades sobre o oceano" --cenas 6 --plataforma tiktok --banco pexels --metadados
python -m videoia --interface oceano.yaml

# vários vídeos de uma vez (falha de um não para os outros; código de saída 1 se algum falhar)
python -m videoia --lote exemplos/lote.json --resumo resumo.json
```

- **`--tema`** pede ao modelo um roteiro (título, cenas, narração, prompt visual e, com `--banco`, termos de busca em
  inglês). A resposta é tratada como **dado**: é validada, limitada (nº de cenas, tamanho dos textos) e só passam
  emoções, personagens e campos conhecidos. **Revise o texto e os fatos**: o modelo pode errar ou inventar.
- **No editor:** o botão **Roteiro por tema** faz o mesmo (tema, nº de cenas, idioma, estilo, origem das imagens e pedidos extras), mostra o texto para você revisar e usa no projeto (substituindo as cenas) ou adiciona ao final. A chave e o endereço do modelo vêm das variáveis de ambiente do computador onde o editor roda, nunca do navegador nem do roteiro.
- **`--metadados`** grava `<roteiro>_publicar.txt` com título, descrição e hashtags nos limites da plataforma.
- **Banco de mídia (Pexels/Pixabay):** `busca: "ocean waves"` numa cena baixa um vídeo (ou foto) em vez de gerar
  imagem; o bloco `banco: {provedor: pexels, tipo: video}` no roteiro escolhe a origem (`tipo: foto` usa fotos
  com a câmera virtual). Prefere a orientação do formato do vídeo, evita repetir o mesmo clipe no projeto, guarda
  em cache e grava os créditos em `<saida>_trabalho/banco_creditos.txt`. Clipe curto é repetido em vai-e-volta. Se
  a busca não achar nada, a cena volta para a imagem gerada (com aviso). **Confira a licença e os créditos de cada
  mídia antes de publicar.**
  **No editor**, o botão **Ver opções do banco…** (em *Cena → Conteúdo*) mostra até 8 resultados com miniatura, duração,
  tamanho e autor; **Usar esta** baixa só aquela para `midia/` do projeto, preenche o vídeo (ou a imagem, se for foto) da cena
  e anota o crédito em `midia/banco_creditos.txt`. As miniaturas passam pelo servidor do editor, que só busca endereços
  vindos da resposta do próprio banco; a chave continua só no ambiente do computador.
- **Lote (`--lote`):** arquivo `.json`, `.yaml` ou `.jsonl` com uma lista; cada item é um caminho ou um objeto com
  `roteiro` e, opcionalmente, `saida`, `plataforma`, `rapido`, `imagens`, `voz_motor`, `semente`, `sem_legendas`,
  `sem_movimento_ia`. Tudo é validado antes de começar; saídas repetidas ganham sufixo `_2`.
  ```json
  [ "cafe.yaml",
    {"roteiro": "vitrine_tiktok.yaml", "plataforma": "youtube", "saida": "vitrine_yt.mp4", "rapido": true} ]
  ```
  Caminhos relativos valem a partir da pasta do arquivo de lote (veja `exemplos/lote.json`).
- **Pausas na fala:** `[pausa: 1.5s]` (ou `[pause: 2s]`) no texto da narração ou da fala insere silêncio exato
  (até 10 s cada; marcas seguidas se somam). A marca não aparece nas legendas nem é lida em voz alta.
- **Vozes por serviço:** motores `openai` (qualquer `/audio/speech` compatível, como Kokoro local ou OpenAI; nos
  modelos `gpt-4o…` a emoção vira instrução de entonação) e `elevenlabs` (`voz:` do personagem = *voice id*).
  Nunca são escolhidos pelo `auto`: peça com `--voz-motor`. Opcional no roteiro: `tts: {voz: nova, modelo: tts-1}`.

**Segurança:** chaves e endereços de serviço vêm **só de variáveis de ambiente**, nunca do YAML (um roteiro de
terceiros não consegue redirecionar sua chave). Servidores locais (Ollama, Kokoro) podem ficar sem chave.

| Variável | Para quê |
|---|---|
| `VIDEOIA_LLM_URL`, `VIDEOIA_LLM_KEY`, `VIDEOIA_LLM_MODELO` (ou `OPENAI_API_KEY`) | modelo de texto de `--tema` e `--metadados` |
| `PEXELS_API_KEY`, `PIXABAY_API_KEY` | banco de mídia |
| `VIDEOIA_PEXELS_URL`, `VIDEOIA_PIXABAY_URL` | endereço alternativo do banco (testes, espelho) |
| `VIDEOIA_TTS_URL`, `VIDEOIA_TTS_KEY` | motor de voz `openai` |
| `ELEVENLABS_API_KEY`, `VIDEOIA_ELEVENLABS_URL` | motor de voz `elevenlabs` |

`--estimar` mostra também quantas mídias de banco serão baixadas e quantas já estão no cache.

## Editor visual

`python -m videoia --interface [roteiro.yaml]` abre um editor com:

- **lista de cenas** com miniaturas (adicionar, duplicar, reordenar, excluir);
- **linha do tempo interativa** com faixas de cenas, fala, textos, música, efeitos e trilhas extras (veja abaixo);
- **player** que mostra a prévia gerada, com a cena atual sincronizada na linha do tempo;
- **inspetor** para editar narração, imagem, vídeo próprio, câmera/keyframes, textos, efeitos,
  transição e música de cada cena, além das configurações do projeto;
- **Prévia rápida** e **Gerar vídeo**, com progresso e link para baixar o MP4.

### Linha do tempo (editor profissional — protótipo)

| Ação | Como |
|---|---|
| Posicionar o cursor | clique ou arraste na régua (também leva o player até aquele instante) |
| **Cortar** | com o cursor dentro de uma cena, botão **✂ Cortar** ou tecla `S`: divide a cena em duas (a fala é dividida na palavra mais próxima; vídeo próprio, textos, efeitos e clipes vão para a metade certa). Com um clipe de trilha selecionado, divide o clipe |
| Reordenar cenas | arraste o bloco da cena; uma barra azul mostra onde ela vai cair |
| Mudar a duração de uma cena | puxe a borda direita (cenas com fala mudam a pausa final) |
| Mover textos e efeitos | arraste; eles podem trocar de cena. Puxe as bordas de um texto para ajustar entrada e duração |
| Transição | clique no **⇄** entre duas cenas e escolha na lista |
| Trilhas extras | **+ Trilha de áudio** / **+ Camada**; arraste arquivos da aba **Trilhas** (mídia do projeto) para a trilha, ou para a faixa **Cenas** para criar uma cena nova |
| Mover / aparar clipes | arraste o clipe (inclusive para outra trilha do mesmo tipo); as bordas aparam o início (ajusta o corte do arquivo) e o fim. Os clipes de áudio mostram a **forma de onda** |
| Arrastar além da tela | ao chegar perto da borda da linha do tempo, ela rola sozinha (mesmo com o mouse parado) |
| Enviar arquivos | aba **Trilhas → ⬆ enviar arquivo**, ou solte arquivos do computador sobre a lista de mídia: são copiados para `midia/` do projeto (imagem, vídeo ou áudio; até 1 GB; nunca sobrescreve) |
| Ímã | as bordas grudam em cenas, clipes e no cursor; segure `Alt` para soltar |
| Desfazer / refazer | `Ctrl+Z`, `Ctrl+Shift+Z` (ou `Ctrl+Y`) — vale para qualquer alteração |
| Remover o item selecionado | `Delete` (sem item selecionado, exclui a cena, com confirmação) |
| **Reproduzir / pausar** | `Espaço` ou o botão ▶ da linha do tempo. Toca a prévia gerada a partir do cursor e o cursor acompanha o vídeo (a linha do tempo rola sozinha). Qualquer edição deixa a prévia desatualizada e para a reprodução |
| Mover o cursor | `←` `→` (0,1 s; com `Shift`, 1 s), `Home` / `End`, `Page Up` / `Page Down` (cena anterior / próxima) |
| **Zoom** | `+` `-`, botões **− +**, `0` ou **ajustar** (mostra o vídeo inteiro), `Ctrl` + roda do mouse (o instante sob o mouse não sai do lugar). De 2 a 300 px/s; o zoom fica preso ao cursor |
| **Copiar, recortar, colar** | `Ctrl+C`, `Ctrl+X`, `Ctrl+V` em texto, efeito ou clipe: cola no cursor (clipes na trilha selecionada do mesmo tipo) |
| Duplicar | `Ctrl+D`: o item selecionado vai logo depois do original; sem item selecionado, duplica a cena |
| Mover o item com o teclado | `,` e `.` movem 0,1 s (com `Shift`, 1 s) o texto, efeito ou clipe selecionado |
| **Mudo por trilha** | botão **M** no rótulo da trilha: silencia a trilha de áudio ou oculta a camada (reversível, sem apagar nada) |
| **Solo e bloqueio de trilha** | **S** no rótulo: com alguma trilha em solo, só as trilhas em solo entram no vídeo (as outras ficam apagadas na tela; o solo vale também na renderização; `mudo` vence o solo). Cadeado 🔓/🔒: trilha bloqueada não deixa mover, aparar, dividir, apagar, duplicar nem receber clipes (o inspetor fica só para leitura); o bloqueio é só do editor e não afeta o vídeo |
| **Selecionar vários itens** | `Shift` ou `Ctrl` + clique em textos, efeitos e clipes (de novo para tirar do grupo; clique simples volta a um só). `Delete`, `Ctrl+C/X/V`, `Ctrl+D` e `,` `.` valem para o grupo e a distância entre os itens é mantida ao colar e duplicar. **Retângulo de seleção:** arraste num espaço vazio das faixas (Textos, Efeitos e trilhas) para pegar os itens tocados (`Shift`/`Ctrl` somam; clique no vazio limpa). **Arrastar um item do grupo move todos**, mantendo a distância; textos e efeitos passam para a cena onde caírem (só não saem do início/fim do vídeo); `Alt` desliga o ímã. As teclas `,` e `.` continuam movendo dentro da cena de cada item. Clipes de trilha bloqueada ficam fora das ações que alteram |
| **Marcadores** | `M` marca o ponto do cursor (flag amarela na régua); arraste para mover, duplo clique para dar nome, `Delete` apaga, `Ctrl+←` / `Ctrl+→` vão ao anterior / próximo, `,` `.` ajustam o marcador selecionado. Ficam no YAML como `marcadores: [{em: 5.0, nome: Abertura}]` (tempo absoluto: se você reordenar cenas, eles não acompanham) e **não afetam o vídeo** nem invalidam a prévia |
| Lista de atalhos | botão ⌨ ou tecla `?` |

`Ctrl+S` salva. Na primeira vez que salva, o arquivo original é copiado para `.bak`
(comentários do YAML não são preservados ao salvar pelo editor). Os vídeos saem em
`saida/`. Se você não informar um roteiro, ele cria `projeto.yaml` com um modelo.

O editor só responde ao próprio computador (`127.0.0.1`) e recusa requisições de outros sites.

## Formato do roteiro

```yaml
titulo: Meu vídeo
plataforma: tiktok          # preset: tiktok | reels | shorts | youtube | instagram_feed | apresentacao
formato: horizontal         # horizontal (1920x1080) | vertical (1080x1920) | quadrado
fps: 24                     # 1 a 60
voz: pt-BR-AntonioNeural    # ou pt-BR-FranciscaNeural, pt-BR-ThalitaNeural...
velocidade: 1.0             # velocidade da fala, 0.8 a 1.3
estilo_visual: "ilustração digital, cores vibrantes"   # acrescentado ao prompt de toda cena
abertura: true              # título animado no começo
sfx_transicao: whoosh       # efeito sonoro em cada transição
transicao: fade             # transição padrão entre cenas
transicao_duracao: 0.5      # 0.1 a 3 s
pausa: 0.7                  # silêncio depois de cada fala
musica: {humor: calmo, volume: 0.22}    # calmo | inspirador | epico | alegre | tenso | nenhum
legendas:                   # true | false | "destaque" | bloco abaixo
  estilo: destaque          # classico | destaque | pop
  cor: "#FFE600"            # cor da palavra falada
  posicao: baixo            # topo | centro | baixo

cenas:
  - narracao: "Texto que será dublado e legendado."
    visual: "descrição da imagem para a IA"
    camera: zoom_in
    sfx: [whoosh]
```

### Presets de plataforma

`plataforma:` define formato, fps, estilo e posição das legendas e a transição padrão de uma
vez. Dentro do arquivo, qualquer campo que você escrever **vence** o preset. Na linha de
comando, `--plataforma` **vence** o arquivo, então dá para testar o mesmo roteiro em outro
formato sem editá-lo.

| Preset | Formato | Legendas | Transição |
|---|---|---|---|
| `tiktok`, `reels`, `shorts` | vertical, 30 fps | destaque, acima da área da interface do app | deslizar |
| `youtube` | horizontal, 30 fps | clássica | fade |
| `instagram_feed` | quadrado, 30 fps | destaque | fade |
| `apresentacao` | horizontal, 24 fps | clássica | dissolver |

### Opções de cada cena

| Campo | O que faz |
|---|---|
| `narracao` | texto dublado (e legendado). Sem narração, a cena dura `duracao` segundos |
| `narracao_audio` | usa uma **gravação sua** (mp3, wav, m4a…) como a fala da cena, no lugar da voz sintética (veja "Narração gravada por você") |
| `visual` | descrição da imagem gerada por IA (se vazio, usa a narração) |
| `imagem` | usa uma imagem sua (caminho relativo ao roteiro) em vez de gerar |
| `video` | usa um vídeo seu; `corte: [inicio, fim]` escolhe o trecho e `velocidade_video: 0.25–4` dá câmera lenta ou acelerada. O áudio original é descartado |
| `camera` | `zoom_in`, `zoom_out`, `pan_esq`, `pan_dir`, `pan_cima`, `pan_baixo`, `estatico` ou um bloco com `zoom`/`keyframes` (veja abaixo). Sem `camera`, a cena alterna movimentos sozinha |
| `transicao` | transição **ao entrar** na cena (veja a lista abaixo) |
| `musica` | muda o humor da música a partir desta cena, com crossfade (`nenhum` silencia) |
| `textos` | textos na tela (veja abaixo). `texto:` é um atalho para um único texto |
| `sfx` | efeitos sonoros: `[whoosh]` ou `[{nome: ding, em: 2.5, volume: 0.8}]` |
| `duracao`, `pausa` | duração de cena sem fala; silêncio após a fala |

**Câmera com keyframes** (`t` vai de 0 a 1; `x` e `y` de 0 a 1; `zoom` de 1 a 3):

```yaml
camera:
  keyframes:
    - {t: 0,   zoom: 1.0, x: 0.5, y: 0.5}
    - {t: 0.6, zoom: 1.5, x: 0.2, y: 0.4}
    - {t: 1,   zoom: 1.5, x: 0.8, y: 0.4}
  easing: suave             # linear | suave | acelerar | desacelerar
```

**Textos na tela:**

```yaml
textos:
  - texto: "HÁBITO 1"
    posicao: topo           # topo | centro | baixo
    estilo: destaque        # titulo (contorno) | destaque (caixa escura)
    animacao: pop           # pop | fade | subir | digitar | nenhuma
    em: 0.2                 # segundos após o início da cena
    duracao: 2.5            # omitido = até o fim da cena
    cor: "#FFE600"
    tamanho: 1.2            # multiplicador
```

### Personagens, falas e emoções (dublagem)

```yaml
personagens:
  Marta:
    descricao: mulher jovem, cabelo curto, casaco azul   # entra no prompt das imagens
    genero: f                  # ajuda a escolher a voz automática (m ou f)
    voz: pt-BR-FranciscaNeural # opcional; sem ela, escolhe-se uma voz diferente da do narrador
    tom: 0                     # -100 a 100 Hz, para diferenciar vozes parecidas
    referencia: marta.png      # imagem de referência (veja “Geração de imagens”)
    semente: 42                # semente fixa nas cenas em que ela aparece sozinha
  Beto: homem idoso de barba branca     # forma curta: só a descrição

cenas:
  - visual: Marta entra no farol escuro
    falas:
      - {personagem: Marta, texto: "Tem alguém aí?", emocao: medo}
      - "Beto: Só o vento, menina."      # forma curta  Nome: fala
      - {texto: "Ela respirou fundo."}   # sem personagem = narrador
```

Cada fala é dublada com a voz do personagem e as falas são unidas com uma pausa curta (0,30 s entre
personagens, 0,18 s do mesmo); as legendas palavra a palavra seguem o tempo de cada uma. Quem tem só
`narracao` continua igual. `emocao` (também aceita na cena, para o narrador): `neutra, alegre, triste, raiva,
medo, surpresa, sussurro, calma, misterio` (e apelidos como `feliz` ou `assustada`). Ela ajusta velocidade, tom e
volume no edge-tts e no eSpeak; é **prosódia, não atuação**, e o Piper a ignora.

`personagens: [Marta]` numa cena escolhe quem aparece na imagem; sem isso, vale quem tem o nome citado em
`visual`/`narracao` (`personagens: []` desliga a detecção).

**Sincronização labial:** não existe. As imagens são estáticas com câmera virtual, então não há boca para sincronizar;
isso só faria sentido com personagens animados.

### Narração gravada por você

Em vez da voz sintética, uma cena pode usar a sua gravação: `narracao_audio: gravacoes/cena1.mp3` (caminho relativo ao roteiro).
A cena dura a gravação mais as folgas de sempre, e a gravação entra no áudio no lugar da voz (a voz, a emoção e a velocidade
do roteiro não se aplicam nessa cena; não combina com `falas`). Escreva também a `visual` (a imagem não é deduzida de uma gravação).

Para a **legenda** há três jeitos:
- `narracao: "o texto que você gravou"`: a legenda usa esse texto com tempos **estimados** pela parte falada da gravação (como no eSpeak);
- `gravacao: {whisper: true}` no topo do roteiro (precisa de `pip install faster-whisper`): o Whisper dá o tempo real de cada palavra
  e, se a cena não tem `narracao`, também o texto. Opções: `idioma` (padrão `pt`) e `modelo` (padrão `small`). Os tempos ficam no cache;
- nenhum dos dois: a cena é dublada, mas sem legenda (o programa avisa no log).

```yaml
gravacao: {whisper: true, idioma: pt, modelo: small}
cenas:
  - visual: o narrador no estúdio
    narracao_audio: gravacoes/cena1.mp3     # o texto vem do Whisper
  - visual: um farol
    narracao: "Esta é a segunda cena."
    narracao_audio: gravacoes/cena2.wav     # legenda com o texto, tempos estimados
```

A gravação passa, por padrão, pelo **tratamento de voz embutido** (próxima seção); para usá-la como foi gravada: `gravacao: {tratar: false}`.
No editor: na cena, o campo **Arquivo de áudio** (com a lista dos áudios da pasta do projeto); em **Projeto → Gravação própria**, a correção do áudio (suave, médio, forte ou desligada) e a caixa do Whisper, que mostra idioma e modelo. Campos que o editor não conhece são preservados ao salvar. Testado só no Chromium automatizado.

### Corrigir o áudio de uma gravação (embutido, sem programa externo)

```
python -m videoia --tratar-audio minha_voz.m4a                         # grava minha_voz_tratado.wav e mostra antes/depois
python -m videoia --tratar-audio minha_voz.m4a --nivel-tratamento forte -o limpa.wav
```

A cadeia usa só o que o videoia já tem (numpy e scipy; o FFmpeg só decodifica o arquivo): (1) tira o nível contínuo e os graves
abaixo de 80 Hz (zumbido de rede, vento, pancadas); (2) reduz o ruído constante (chiado, ventilador) por subtração espectral, com o perfil
do ruído tirado dos trechos mais quietos **da própria gravação**; (3) comprime a dinâmica, para o volume ficar parecido de uma frase à
outra; (4) leva a fala ao nível-alvo e limita o pico em -1 dBFS sem cortar seco. Níveis: `suave` (padrão), `medio` e `forte`.

O programa **mede** antes e depois (nível da fala, ruído de fundo, pico, relação sinal/ruído) e avisa quando o tratamento não resolve:
amostras estouradas (clipping), pouca diferença entre fala e ruído (ou gravação sem nenhuma pausa, de onde sai o perfil do ruído) e
gravação baixa demais. **Ele não ouve**: subtração demais deixa a voz "metálica", e nenhum tratamento recupera um trecho estourado nem
tira outra voz ao fundo. Ouça o resultado e, se soar artificial, volte para `suave` ou `tratar: false`. Numa cena, o nível vem de
`gravacao: {tratar: suave|medio|forte|false}`.

### Geração de imagens (provedores)

| Provedor | O que é | Referência de personagem |
|---|---|---|
| `pollinations` | IA gratuita pela web, sem chave | não usa |
| `a1111` | Stable Diffusion **local** (AUTOMATIC1111/Forge iniciado com `--api`) | sim, via ControlNet/IP-Adapter configurado |
| `openai` | API paga estilo OpenAI (`/images/generations` e, com referência, `/images/edits`) | sim (modelos `gpt-image-*`) |
| `comfyui` | **ComfyUI** local com o **seu** workflow (qualquer modelo: SDXL, Flux...) | sim, com `workflow_referencia` |
| `procedural` | arte abstrata offline | não |
| `auto` | tenta `pollinations`; sem internet usa `procedural` e avisa | — |

Escolha com `--imagens a1111` ou no roteiro (a linha de comando vale mais que o roteiro, exceto `auto`):

```yaml
imagens:
  provedor: a1111
  url: http://127.0.0.1:7860     # só a1111; também VIDEOIA_A1111_URL
  modelo: meu_modelo.safetensors # a1111: checkpoint; openai: gpt-image-1 (padrão), dall-e-3...
  passos: 25
  cfg: 7
  negativo: borrado, deformado
  controlnet: {modelo: "ip-adapter_sd15 [hash]", modulo: ip-adapter_clip_sd15, peso: 0.8}   # opcional
```

**Chaves e segurança:** a chave da API paga vem **somente** da variável de ambiente `OPENAI_API_KEY` (ou
`VIDEOIA_API_KEY`) e o endereço da API só de `VIDEOIA_IMAGENS_URL` (padrão `https://api.openai.com/v1`).
Nada disso é lido do YAML: assim um roteiro de outra pessoa não consegue mandar a sua chave para outro lugar.

**Consistência dos personagens:** a descrição entra no prompt, a semente fixa é reaproveitada e a referência é enviada
quando o provedor aceita. Isso **ajuda** a manter o personagem parecido, mas nenhum desses recursos garante o mesmo rosto
em todas as cenas. Se a imagem da reserva procedural foi usada por falta de internet, ela fica salva à parte
(`*_proc.png`) e **não** substitui a imagem de IA quando a internet voltar.

### Geração visual com ComfyUI (imagens, vídeo por IA e personagens)

Exemplo completo: `exemplos/geracao_visual.yaml`. Fluxo recomendado:

```bash
python -m videoia roteiro.yaml --estimar        # conta imagens/vídeos por IA a gerar e o que já está no cache
python -m videoia roteiro.yaml --referencias    # gera personagens/<nome>.png (retrato) de cada personagem
python -m videoia roteiro.yaml                  # gera o vídeo (--sem-movimento-ia para pular a animação por IA)
```

**Workflows.** No ComfyUI ative o *Dev mode* nas configurações e use **Save (API Format)** (o JSON do menu normal
não serve; o programa avisa). Depois troque, no JSON, os valores que devem variar pelos marcadores abaixo
(`"text": "{{prompt}}"`; um campo que seja só o marcador mantém o tipo: `"seed": "{{semente}}"` vira número).
Marcador desconhecido dá erro, para não mandar `{{pormpt}}` ao seu modelo.

**Conferir o workflow antes de gerar.** `python -m videoia --validar-workflow meu_workflow.json` (ou `--tipo-workflow video` para um
workflow imagem→vídeo) não gera nada: confere o formato da API, se as ligações entre nós existem e os marcadores (desconhecido =
erro; sem `{{prompt}}`/`{{semente}}`/tamanho = aviso). Com o ComfyUI ligado (`VIDEOIA_COMFY_URL` ou `http://127.0.0.1:8188`) confere
também, no **seu** ComfyUI, se cada nó existe (custom node instalado?), se `ckpt_name`, `sampler_name`, LoRAs e outros valores de
lista existem (o modelo de exemplo `TROQUE_PELO_SEU_MODELO.safetensors` é apontado, com os nomes que você tem) e se há um nó de
saída. Com ele desligado, só o arquivo é conferido. O `--diagnostico meu.yaml` faz a mesma conferência dos workflows do roteiro.
O código de saída é 1 quando há falha. Testado contra um ComfyUI simulado (as rotas `/system_stats` e `/object_info/<nó>`
seguem a documentação, não foram chamadas num ComfyUI real).

| Marcador | Valor |
|---|---|
| `{{prompt}}` `{{negativo}}` `{{semente}}` | descrição (cena + personagens + estilo), `imagens.negativo`, semente |
| `{{largura}}` `{{altura}}` | tamanho em múltiplos de 8, limitado por `lado_max` (1024 imagens, 768 vídeo) |
| `{{referencia}}` | imagem de referência do personagem (enviada ao ComfyUI; nó `LoadImage`) |
| `{{imagem}}` `{{quadros}}` `{{fps}}` | só no vídeo por IA: imagem da cena, nº de quadros e fps do clipe |

Os dois modelos de partida em `exemplos/workflows/` (`imagem_basico.json` e `video_svd_vhs.json`) **não foram
testados com um ComfyUI real**: troque o nome do modelo e confira nós/versões; o de vídeo usa o nó *Video Helper Suite*
(`VHS_VideoCombine`) para salvar MP4. O programa pega a primeira saída de imagem (imagens) ou de vídeo/GIF (vídeo).

```yaml
imagens:
  provedor: comfyui
  url: http://127.0.0.1:8188          # padrão; também VIDEOIA_COMFY_URL
  workflow: workflows/imagem.json
  workflow_referencia: workflows/com_referencia.json   # usado se a cena tem personagem com retrato
  tempo_limite: 900                   # segundos por imagem
video_ia:
  workflow: workflows/video.json      # precisa de {{imagem}}
  quadros: 25
  fps: 12
  ajuste: vai_e_volta                 # clipe mais curto que a cena: vai_e_volta | congelar | desacelerar (até 2x)
  todas: false                        # true = anima todas as cenas com imagem gerada
cenas:
  - visual: ...
    movimento_ia: ondas batendo       # true | false | texto de como deve se mover
    semente: 1234                     # semente só desta cena (vale mais que a do personagem)
```

- **Vídeo por IA é opcional e nunca derruba o vídeo:** se o ComfyUI falhar numa cena, ela usa a câmera virtual e
  aparece um `AVISO`. A prévia rápida (`--rapido`) não anima por IA. Cenas sem fala usam `duracao` (ou 3 s).
- **Personagens:** `--referencias` salva um retrato em `personagens/<nome>.png`; cenas com o personagem passam a usá-lo
  como referência **sem** precisar escrever `referencia:` (a `referencia:` do roteiro vale mais). Só vale com IA de
  verdade: se não houver provedor, dá erro em vez de salvar arte abstrata. Confira o retrato; apague e rode de novo
  (ou `--refazer`) se não agradou. Trocar a imagem muda o cache das cenas que a usam.
- **Editor:** em *Cena → Imagem e movimento por IA*, “Gerar só a imagem” e “Gerar imagem + movimento” mostram a cena
  sozinha, usando o mesmo cache do vídeo final; em *Projeto → Personagens*, “Gerar retrato de referência”.
- O cache muda quando você edita o conteúdo do workflow, o prompt, a semente ou a referência.

### Cancelar e desempenho

No editor há o botão **Cancelar geração**. As cenas são animadas em paralelo (`--paralelo N`; `1` = uma por vez) e
os clipes só entram no cache depois de prontos, então cancelar ou cair a energia não deixa arquivo pela metade.

### Sons ambientes e mixagem

```yaml
ambiente: mar                 # som de fundo inicial (opcional)
mixagem:                      # tudo opcional; 1 = volume normal
  voz: 1.0
  efeitos: 1.0
  ambiente: 0.3
  ducking: 0.55               # 0 a 1: quanto música e ambiente abaixam enquanto alguém fala
  loudness: -16               # opcional: volume geral desejado em LUFS (-30 a -8); sem isso o volume não é mexido
cenas:
  - {visual: praia ao amanhecer, narracao: "..."}                 # continua com o mar
  - {visual: janela na tempestade, narracao: "...", ambiente: chuva}
  - {visual: sala fechada, narracao: "...", ambiente: nenhum}     # corta o ambiente
```

**Medidor de mixagem.** A cada vídeo, a etapa 4 mostra o volume médio (dBFS, só nos trechos audíveis) da voz, da música, dos efeitos, do ambiente e das trilhas, mais o volume final (média, pico e **LUFS**, medido pelo FFmpeg) e avisa em português quando algo foge do usual: voz baixa (< -28 dBFS), música a menos de 10 dB da voz enquanto ela fala (o usual é 12 a 25 dB), soma comprimida no limite de 0,95 e volume geral muito alto (> -9 LUFS) ou baixo (< -26 LUFS). São **referências comuns, não regras: ouça o resultado**. Com `loudness:` o programa aplica um ganho simples para chegar ao alvo (até +12 dB, sem passar de -1 dBFS de pico; não comprime, e se o pico impedir ele avisa que não chegou). No editor, o cartão **Mixagem do último vídeo** (abaixo do player) mostra essas barras, o LUFS e os avisos logo depois de cada geração; se você editar o projeto depois, ele fica esmaecido e marcado como desatualizado. A linha **agora** do cartão é um medidor ao vivo: enquanto o vídeo gerado toca no editor, mostra o volume (dBFS) do que está saindo e volta a "—" ao pausar. Os exemplos saem em torno de -20 LUFS com a voz do eSpeak; as plataformas costumam normalizar perto de -14, então `loudness: -16` é um bom ponto de partida (a voz de verdade pode ter outro nível: confira o aviso).

Ambientes: `chuva, vento, mar, fogo, floresta, noite, cidade` (apelidos como `ondas`, `lareira`, `natureza`).
Cenas seguidas com o mesmo ambiente formam um trecho contínuo, sem emenda; a troca é suave. Efeitos novos
para `sfx`: `trovao, passos, porta, sino, explosao, vidro` (além de `whoosh, riser, ding, click, hit, pop, sucesso`).
O importador de livros sugere o ambiente pelo texto (mar, tempestade, floresta, cidade, noite…) e corta o som de
fora em cenas fechadas (quarto, sala, igreja…).

**Suas próprias gravações:** coloque arquivos numa pasta `sons/` ao lado do roteiro (ou numa pasta indicada em `VIDEOIA_SONS`):

```
sons/ambientes/chuva.mp3        # substitui a chuva sintética
sons/ambientes/taverna cheia.wav  # nome novo: use  ambiente: taverna cheia
sons/efeitos/porta.wav          # substitui o efeito "porta"
```

Formatos: wav, mp3, ogg, flac, m4a, aac, opus. Ambientes curtos são repetidos com crossfade e o volume é padronizado
(um mesmo `mixagem.ambiente` serve para todos); efeitos são limitados a 8 s. O programa **não traz gravações**: use só
arquivos que você tenha direito de usar (CC0, licença própria etc.). Os nomes aparecem nos menus do editor.

**Limite importante:** são texturas **sintéticas** (ruído filtrado + eventos aleatórios), boas como fundo discreto, mas
não soam como gravações reais. Para som realista, ponha o seu arquivo numa trilha de áudio (`trilhas:`, com `repetir`).
No editor: aba da cena → *Som ambiente*, aba Projeto → *Mixagem e ambiente*, e uma faixa **Ambiente** na linha do tempo.

### Trilhas extras (áudio e camadas)

Além da narração, da música e dos efeitos de cada cena, o roteiro aceita `trilhas`: faixas livres
de **áudio** (música extra, som ambiente, narração gravada, o áudio de um vídeo) e de **camada**
(logotipo, marca d'água, vídeo em janela). Veja `exemplos/trilhas/`.

```yaml
trilhas:
  - nome: Ambiente
    tipo: audio                 # audio | camada
    volume: 0.7
    mudo: false
    solo: false                 # true: só as trilhas em solo entram no vídeo
    bloqueada: false            # true: o editor não deixa mexer nos clipes (o render ignora)
    clipes:
      - arquivo: ambiente.wav   # relativo ao roteiro
        cena: 1                 # opcional: o clipe fica preso à cena (acompanha se ela mudar)
        em: 0.5                 # segundos a partir da cena (ou do início do vídeo, sem `cena`)
        duracao: 10             # opcional: sem ela, vai até o fim do vídeo
        corte: [2, null]        # trecho do arquivo; fim null = até o final do arquivo
        fade: 1.5               # ou fade_in / fade_out
        volume: 1.0
        repetir: true           # loop até completar a duração
        duck: true              # abaixa a música e a voz enquanto toca
  - nome: Marca
    tipo: camada
    clipes:
      - {arquivo: logo.png, duracao: 8, posicao: topo_dir, tamanho: 0.12, opacidade: 0.9}
      # posicao: topo_esq | topo_dir | baixo_esq | baixo_dir | centro | topo | baixo
      # ou x / y (centro do clipe, de 0 a 1); tamanho = largura em fração do vídeo
```

Clipes que começam depois do fim do vídeo são ignorados e os que passam do fim são cortados.
Imagens e vídeos (`.png .jpg .webp .mp4 .mov .mkv .webm`) servem de camada; áudio aceita
`.mp3 .wav .ogg .m4a .aac .flac .opus` e também o som de um vídeo.

### Listas disponíveis

- **Transições:** corte, fade, escurecer, clarear, dissolver, deslizar_esq, deslizar_dir,
  deslizar_cima, deslizar_baixo, cortina, circulo, zoom, pixelar, radial, fatias
- **Efeitos:** whoosh, transicao, riser, ding, click, hit, impacto, pop, sucesso
- **Música:** calmo, inspirador, epico, alegre, tenso (sintetizadas, sem direitos autorais)
- **Legendas:** `classico` (blocos de 2 linhas), `destaque` (3–4 palavras, a falada muda de
  cor), `pop` (uma palavra por vez, com efeito de estouro)

## Como funciona cada parte

| Parte | Motor padrão | Alternativas |
|---|---|---|
| Dublagem | **edge-tts** (grátis, precisa de internet), ou **kokoro** (offline, `--instalar-voz`) | `piper` (offline, informe o modelo `.onnx` em `voz:`), `espeak` (offline, robótica), `openai` (serviço compatível), `elevenlabs` |
| Imagens | **pollinations.ai** (IA, grátis, sem chave) | `procedural` (arte abstrata offline) |
| Sincronia das legendas | tempo real de cada palavra, informado pelo edge-tts | estimativa pelo tamanho das palavras (outros motores) |
| Música e efeitos | sintetizados com numpy | — |
| Mixagem | a música abaixa sozinha quando há fala (*ducking*) | — |

No modo `auto`, se um motor online falhar o programa **não quebra**: troca por uma reserva
offline e avisa no terminal (imagens abstratas; voz eSpeak ou, na falta dele, vídeo sem fala).

## Plano de desenvolvimento

| Módulo | Escopo | Situação |
|---|---|---|
| 1. Editor profissional | linha do tempo com cortes, arrastar e soltar, múltiplas trilhas e transições | **protótipo avançado**: cortes, arrastar e soltar, várias trilhas, transições, forma de onda, reprodução com cursor, zoom, copiar/colar/duplicar, teclado, mudo/solo/bloqueio por trilha e seleção de vários itens, retângulo de seleção e arraste do grupo (este documento, “Linha do tempo”) |
| 2. Roteiro inteligente | importar capítulos de livros, separar cenas, storyboard e prompts | **protótipo pronto** (seção “Roteiro inteligente”); também **tema → roteiro** por modelo de texto e **geração em lote** |
| 3. Geração visual | geradores de imagem/vídeo e referências para manter personagens | **parcial**: provedores pollinations, Stable Diffusion local, API estilo OpenAI, **ComfyUI** (workflow seu), procedural; **imagem→vídeo por IA** via ComfyUI; retratos de referência, semente por cena, `--estimar` e prévia de uma cena no editor. **banco de mídia** (Pexels/Pixabay) por cena. Tudo testado só com servidores simulados; a qualidade e a consistência dependem do seu modelo |
| 4. Dublagem | vozes pt-BR, personagens, emoções, diálogos, sincronia labial | **parcial**: voz por personagem, falas com emoção, diálogos atribuídos pelo importador (heurística). pausas `[pausa: Ns]`, motores por serviço (`openai`, `elevenlabs`). Sem sincronia labial |
| 5. Música e efeitos | trilha, ambientes, efeitos de ação, mixagem e volume | **parcial**: música por humor, 7 ambientes e 15 efeitos sintéticos, *ducking* ajustável, volumes de voz/efeitos/ambiente. Sem biblioteca de gravações reais |
| 6. Renderização | montagem automática, legendas, transições, MP4 até 1080p | **pronto** (1080p horizontal; 1080×1920 vertical; prévia rápida) |

Limites do protótipo do módulo 1: não há várias camadas de vídeo de cena (as cenas são
sequenciais), a reprodução usa o vídeo gerado (sem prévia ao vivo das edições).

## Estrutura do código

```
videoia/
  roteiro.py      leitura, validação e presets do YAML
  llm.py          roteiro e metadados por modelo de texto (OpenAI-compatível/Ollama), com validação da resposta
  banco.py        vídeos e fotos de banco gratuito (Pexels/Pixabay): busca, cache e créditos
  ffmpeg_baixar.py --instalar-ffmpeg: FFmpeg pronto do FFmpeg-Builds (SHA-256, extração segura)
  diagnostico.py  --diagnostico: confere o computador e os serviços sem gerar nada
  tratamento.py   --tratar-audio e a limpeza das gravações: graves/zumbido, ruído, compressão, nível (numpy/scipy)
  transcricao.py  --transcrever e --legendar: Whisper local (faster-whisper) -> .srt/.ass/.json/.txt ou legenda gravada no vídeo
  teste_real.py   --teste-real: gera uma cena de verdade com os seus serviços e escreve o relatório
  livro.py        importação de livros: capítulos, cenas, personagens, humor, prompts e storyboard
  voz.py          dublagem, emoções, voz por personagem e tempo por palavra (kokoro / edge-tts / piper / espeak)
  voz_baixar.py   --instalar-voz: baixa o modelo Kokoro (SHA-256) e testa
  imagens.py      provedores de imagem (pollinations, a1111, openai, comfyui, procedural), personagens, retratos e cache
  comfy.py        cliente do ComfyUI (enviar imagem, rodar workflow, esperar, baixar) e marcadores {{...}}
  comfy_validar.py  --validar-workflow: confere o JSON do workflow (arquivo, nós, modelos, saída) sem gerar nada
  movimento.py    imagem -> vídeo por IA (workflow do ComfyUI) e encaixe na duração da cena
  animacao.py     câmera virtual com keyframes; cenas com vídeo, corte e velocidade
  legendas.py     legendas animadas e textos na tela (arquivo ASS)
  transicoes.py   transições (xfade do FFmpeg)
  audio.py        músicas, efeitos, sons ambientes, crossfade entre humores e mixagem
  video.py        junção das cenas com transições, camadas (logo/PiP) e render final
  cli.py          linha de comando e orquestração do pipeline
  servidor.py     servidor local do editor visual
  web/            editor visual: index.html (só a estrutura), editor.css e 9 arquivos JS carregados em ordem
                  (01-base: estado e modelo · 02-inspetor · 03-linha-do-tempo · 04-navegacao-edicao · 05-arrastar ·
                  06-cortes-historico-trilhas · 07-livro-banco-tema · 08-acoes · 09-inicio). São scripts comuns que
                  dividem as mesmas variáveis globais: a ordem dos <script> em index.html importa. O servidor só
                  entrega /web/<nome>.js e .css
videoia_app.py, construir_executavel.py, construir_windows.bat, construir_linux_mac.sh, .github/workflows/executavel.yml   empacotamento (executável)
testes/           test_novidades.py (tema→roteiro, banco, lote, pausas, vozes por serviço; servidores simulados), test_livro.py, test_personagens.py, test_comfy.py, test_comfy_validar.py, test_video_ia.py, test_referencias.py (serviços
                  simulados), test_editor.py e test_editor_linha.py (servidor + navegador real, se houver Playwright: teclado, zoom, copiar/colar, solo/bloqueio, seleção múltipla, reprodução), test_teste_real.py (cena real, relatório e confirmação), test_transcricao.py (Whisper simulado, legenda gravada no vídeo), test_gravacao.py (narração gravada pelo usuário: leitura, cache, legenda e render), test_tratamento.py (limpeza de voz medida em fala sintética), test_voz_kokoro.py (voz offline: escolha, emoção, auto, instalação), test_audio.py e test_pipeline.py (render completo, paralelo, cancelamento). Rode tudo com `python -m pytest testes -rs`: o que depende de uma ferramenta que falta (Playwright, eSpeak, FFmpeg) aparece como *skipped*, não como aprovado. `testes/_pulo.py` faz esse pulo. O workflow `.github/workflows/testes.yml` roda a suíte completa no GitHub (Python 3.11 e 3.13, com FFmpeg, eSpeak NG e Chromium instalados)
```

Para ligar outro gerador de imagens, escreva uma função `(Pedido, destino)` como `_a1111` em `imagens.py` e
registre o nome em `MOTORES` e em `GeradorImagens._ia`. Para outra voz, veja `voz.sintetizar`.

## Limitações conhecidas

- Sem `video_ia`, as imagens são estáticas com câmera virtual. Com `video_ia`, o movimento é o que o **seu** modelo
  produz (clipes curtos, em geral 2–5 s; o programa os estende com vai-e-volta/congelar, não cria movimento novo).
- **Teste controlado com fala real:** com o `espeak-ng` instalado, `python -m pytest testes/test_pipeline.py` sintetiza fala de
  verdade (sem internet) e confere que as emoções mudam tom e ritmo, que cada personagem tem voz diferente e que as
  legendas começam e terminam a menos de 0,2 s da voz. No eSpeak os tempos das palavras são estimados (ele não
  informa); no edge-tts vêm do próprio serviço. Sem o `espeak-ng`, esse teste é pulado.
- **Não testado com serviços reais** (o ambiente de desenvolvimento não tinha internet nem GPU): edge-tts,
  pollinations, Stable Diffusion local, ComfyUI (imagens e vídeo) e a API paga foram testados só com simulações do formato dos pedidos, e
  nenhum áudio foi ouvido por uma pessoa. Rode um vídeo curto com cada serviço que for usar antes de um projeto longo.
- **Roteiro por modelo de texto, banco de mídia (inclusive as opções com miniatura no editor) e vozes por serviço** (`--tema`, `busca:`, `openai`, `elevenlabs`): testados só com servidores simulados que imitam o formato dos pedidos; Pexels, Pixabay, OpenAI, ElevenLabs e Ollama reais não foram testados. A qualidade e a veracidade do roteiro dependem do modelo; as licenças e os créditos das mídias de banco são responsabilidade sua.
- **Não incorporado do MoneyPrinterTurbo:** publicação automática (TikTok/YouTube) e API/Docker (a transcrição Whisper existe como `--transcrever`/`--legendar`, para arquivos prontos; ela não substitui os tempos das vozes dos roteiros) — ver o documento de comparação no projeto.
- **Importador:** testado com um livro sintético de 141 mil palavras/40 capítulos (≈ 8 s, 18 MB de memória) e com PDFs simulados; não com livros reais. A atribuição de falas é heurística (travessão ou aspas, com verbo de fala): “disse ele/ela” só é resolvido quando há um único candidato do gênero (o gênero vem da descrição ou do fim do nome, que erra em nomes como Luca ou Nicola), e uma cena cortada no meio de uma fala entre aspas fica como narração. Revise no editor.
- A música e os efeitos são sintéticos: bons como fundo, mas não substituem uma trilha composta.
- Emojis nos textos dependem de uma fonte de emoji instalada no seu sistema; sem ela, saem
  minúsculos ou como quadradinhos.
- As fontes usadas são Arial (ou a equivalente do sistema).
- Termos de uso do pollinations.ai e das vozes do edge-tts podem mudar; confira antes de uso
  comercial.
- Não há desfoque nem filtros de cor. O áudio original de um vídeo usado como *cena* é
  descartado; para aproveitá-lo, coloque o mesmo arquivo numa trilha de áudio.

## Licença
Código sob a licença MIT (arquivo `LICENSE`). As ferramentas e serviços que o videoia usa têm licenças e termos próprios:
o FFmpeg baixado por `--instalar-ffmpeg` é a variante GPL (veja a seção "FFmpeg pronto"), e as mídias do Pexels/Pixabay e as
imagens ou vozes geradas por serviços externos seguem os termos de cada serviço (confira os créditos em `banco_creditos.txt`).
