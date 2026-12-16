# GameFrame: portal de notícias de games

Games no Brasil, no mundo e na mesa de cartas. Notícias **coletadas, conferidas e escritas do nosso jeito**, publicadas sozinhas todo dia.

```
gameframe/
├── site/                     ← o site (HTML5 + CSS + JS puro, sem servidor)
│   ├── index.html
│   ├── css/style.css
│   ├── js/app.js
│   └── data/noticias.json    ← o robô escreve aqui; o site lê daqui
├── robo/
│   ├── coletor.py            ← robô de pauta (coleta → confere → redige → checa originalidade)
│   ├── fontes.json           ← lista de feeds RSS por editoria (edite à vontade)
│   └── requirements.txt
└── .github/workflows/publicar.yml   ← roda o robô todo dia e publica o site
```

## Como o robô trabalha

1. **Coleta**: lê os feeds RSS de cada editoria (`brasil`, `mundo`, `cards`, `dc500`) das últimas 48 h. A editoria `dc500` (Commander Duel 500) também lê a lista de artigos do MTGDC500, que não tem RSS, olhando até 45 dias para trás; a aba dela traz um guia fixo do formato (em `site/index.html`, `#dc500-tpl`) acima das matérias.
2. **Agrupamento**: junta matérias de veículos diferentes sobre o mesmo assunto.
3. **Conferência**: só vira pauta o assunto confirmado por **2 ou mais fontes independentes**, ou publicado por fonte marcada `"confiavel": true`. Também pula o que já foi publicado.
4. **Redação**: o Google Gemini (`gemini-3.8-flash`, **plano grátis**) escreve uma matéria **nova** em PT-BR, só com fatos das fontes, marcando rumores como rumores. Pode recusar a pauta (`publicar=false`) se não for sobre games, se for publicidade ou se o material for fraco.
5. **Originalidade**: compara nosso texto com o das fontes (sequências de 6 palavras). Acima de 6% de coincidência, reescreve; se continuar parecido, descarta.
6. **Publicação**: grava em `site/data/noticias.json`, com links para as fontes no rodapé de cada matéria. A imagem da manchete é a de compartilhamento escolhida pelo próprio veículo (`og:image` ou a imagem do RSS). Ela é exibida direto do servidor da fonte, com crédito e link, e nunca é copiada para o site. Sem imagem, entra a capa ilustrada da editoria.

Conteúdo de exemplo vem marcado com `"exemplo": true` e some na primeira execução real.

## Rodar na sua máquina

```powershell
cd gameframe
python -m venv .venv
.venv\Scripts\pip install -r robo\requirements.txt

# só ver a pauta do dia (sem IA, sem custo, não grava nada)
.venv\Scripts\python robo\coletor.py --simular

# rodar de verdade (precisa da chave grátis do Gemini, ver abaixo)
.venv\Scripts\python robo\coletor.py --por-editoria 5

# ver o site
cd site; python -m http.server 8000     # abra http://localhost:8000
```

**Chave da IA (grátis):** entre em https://aistudio.google.com com sua conta Google → **Get API key → Create API key**. Não precisa ativar cobrança.

**Custo: zero.** O `gemini-3.8-flash` é gratuito no plano Free do Google AI Studio. Regras do plano grátis:
- Há limite de pedidos por minuto e por dia (veja os seus em https://aistudio.google.com/rate-limit). O robô espera 6 s entre pedidos e, se a cota do dia acabar, salva o que já escreveu e para sem erro. A cota renova à meia-noite do Pacífico (~5h de Brasília).
- No plano grátis o Google pode usar o conteúdo enviado para melhorar os produtos dele. Como enviamos só notícias públicas, isso não é problema.
- Pautas recusadas também gastam cota, por isso o robô tenta no máximo 3 pautas por vaga.

## Colocar no ar com publicação automática (grátis: GitHub Pages)

1. Crie uma conta em https://github.com e um repositório novo (ex.: `gameframe`).
2. Envie esta pasta:
   ```powershell
   git init; git add .; git commit -m "GameFrame"
   git branch -M main
   git remote add origin https://github.com/SEU_USUARIO/gameframe.git
   git push -u origin main
   ```
3. No repositório: **Settings → Secrets and variables → Actions → New repository secret**, com nome `GEMINI_API_KEY` e valor igual à sua chave do Google AI Studio.
4. **Settings → Pages → Source: GitHub Actions**.
5. **Actions → "Robô de notícias + publicação" → Run workflow** para a primeira rodada. Depois disso ele roda sozinho **duas vezes por dia, por volta de 06:17 e 16:43 (Brasília)** — o GitHub pode atrasar ou pular agendamentos em horários de pico.

O site fica em `https://SEU_USUARIO.github.io/gameframe/` até você ligar o domínio.

## Segunda IA grátis: Groq (opcional, recomendado)

O plano grátis do Gemini permite só cerca de 20 pedidos por dia no modelo principal. Quando os modelos do Gemini ficam sem cota, o robô passa a usar a **Groq** (modelos abertos `gpt-oss`, plano grátis de cerca de 1.000 pedidos por dia), se houver chave.

1. Crie uma conta grátis em https://console.groq.com e gere uma chave em **API Keys** → **Create API Key**.
2. No GitHub: repositório → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**. Nome: `GROQ_API_KEY`; valor: a chave.
3. Para rodar no seu computador, acrescente `GROQ_API_KEY=...` ao arquivo `.env`.

Sem essa chave, o robô funciona só com o Gemini, como antes.

## Painel do admin

Acesse **`/admin.html`** no seu site (`https://gameframe.com.br/admin.html`). A página não tem link no menu e pede para os buscadores não indexarem.

- **Login:** seu repositório (`usuario/gameframe`) mais um **token do GitHub**. Quem confere o token é o próprio GitHub, então ninguém consegue entrar só abrindo o código do site.
- **Como criar o token:** GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → *Only select repositories* (só o do GameFrame) → Permissions → **Actions: Read and write** e **Contents: Read and write**. Se vazar, revogue na mesma tela e crie outro.
- O token fica salvo só no seu navegador (se marcar "Lembrar neste aparelho"). O botão "Sair" apaga.

**Abas do painel**
- **Robô:** mostra se o robô já rodou hoje, tem o botão **"Rodar o robô agora"** (3, 5 ou 8 matérias por editoria) e as últimas execuções com link para o log.
- **Pedir matéria:** escreva um tema (ou use os atalhos do Commander Duel 500: metagame da semana, comandantes em alta, resultado do CLM), escolha a editoria e, se quiser, cole até 3 links de referência. O robô busca o tema no Google Notícias (30 dias) e, no DC500, nos artigos e no metagame do MTGDC500, e escreve **uma** matéria. Sem fontes suficientes (2 veículos, um link seu ou uma fonte confiável), ele não escreve nada e o pedido aparece como "Sem matéria" (o log explica). Na linha de comando: `python robo/coletor.py --tema "..." --editoria-pedido dc500 [--links "url1 url2"]`.
- **Matérias:** busca e filtro; **editar** título, linha fina, texto, editoria, tipo, tags, fontes e imagem (por endereço ou **enviando do computador**: a imagem é reduzida e salva em `site/img/uploads/`); **fixar no topo**; **ocultar** (a matéria some do site mas fica no arquivo, para o robô não publicar o mesmo assunto de novo); **criar matéria nova** à mão. Cada salvamento vira um commit e o site atualiza em 1 a 2 minutos.
- **Fontes:** liga/desliga cada feed do robô, marca como confiável ou brasileira, adiciona e remove feeds. Vale a partir da próxima rodada.
- **Estatísticas:** números do conteúdo (matérias por dia, por editoria, por IA, fontes e assuntos mais usados) e atalho para o Google Analytics.

Pode editar com o robô rodando: no fim da rodada ele junta as matérias novas com a versão do repositório, e as suas edições prevalecem (`robo/mesclar.py`).

As rodadas automáticas continuam ativas. Se preferir rodar **só pelo botão**, apague as linhas `schedule:` e `- cron:` do arquivo `.github/workflows/publicar.yml`.

## Rodar o robô no seu PC com a chave num arquivo

Crie o arquivo `gameframe\.env` (ele já está no `.gitignore`, então nunca vai para o GitHub) com uma linha:

```
GEMINI_API_KEY=sua-chave-do-google
```

Depois rode `.venv\Scripts\python robo\coletor.py`.

## Domínio próprio: passo a passo

### Domínio escolhido: **gameframe.com.br**

Registre no Registro.br (~R$ 40/ano). Se quiser proteger o nome, registre também `gameframe.gg` ou `gameframe.com` e redirecione para o `.com.br`. O arquivo `site/CNAME` já contém `gameframe.com.br`.

### Registrando um .com.br (Registro.br)

1. Acesse https://registro.br e pesquise o nome.
2. Crie sua conta (pede **CPF** ou **CNPJ**, e-mail e telefone; ative a verificação em duas etapas).
3. Clique em **Registrar**, escolha 1 a 10 anos e pague por **PIX, boleto ou cartão**. Ativa em minutos com PIX ou cartão; boleto leva até 3 dias úteis.
4. Em **Domínios → seu domínio → DNS**, use "Utilizar DNS do Registro.br" e adicione:
   - 4 registros **A** para `@` (raiz): `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   - 1 registro **CNAME** `www` → `SEU_USUARIO.github.io`
5. No GitHub: **Settings → Pages → Custom domain**, digite `gameframe.com.br`, salve e marque **Enforce HTTPS** quando liberar (até 24 h).
6. O arquivo `site/CNAME` com `gameframe.com.br` já está no projeto.

### Depois do domínio

- Crie o e-mail `contato@gameframe.com.br` (o site já mostra esse endereço na seção "Como fazemos"): ImprovMX (grátis, redireciona para o seu Gmail e funciona com o DNS do Registro.br, basta adicionar os registros MX que ele indicar) ou Zoho Mail (caixa própria, grátis até 5 contas).
- Cadastre o site no **Google Search Console** e no **Google Notícias (Publisher Center)** para aparecer nas buscas.
- Quiser monetizar? Google AdSense só aprova com domínio próprio e algumas semanas de conteúdo.

## Anúncios e privacidade

O site já vem com:
- **Política de privacidade** (`site/privacidade.html`), escrita para a LGPD e com o texto que o AdSense exige sobre cookies do Google.
- **Aviso de cookies**, com "Aceitar" e "Recusar". O script de anúncios do Google **só carrega se o leitor aceitar**. O link "Preferências de cookies" no rodapé reabre o aviso.
- **Três espaços de anúncio:** faixa abaixo da manchete, retângulo na coluna lateral e um bloco no meio de cada matéria. Enquanto o AdSense não estiver ativo, eles mostram **"Anuncie no GameFrame"** com o seu e-mail, o que já serve para vender patrocínio direto a lojas, eventos e times.

### Ativando o Google Analytics
1. Em https://analytics.google.com crie uma conta e uma **propriedade** "GameFrame" (fuso de Brasília, moeda Real) e um **fluxo de dados da Web** com `https://gameframe.com.br`.
2. No fluxo, em **Medição otimizada** → engrenagem, **desligue "Alterações de página com base em eventos do histórico de navegação"**: o site já envia cada troca de tela sozinho, e deixar ligado contaria visitas em dobro.
3. Copie o **ID de métricas** (começa com `G-`), coloque em `ANALYTICS` no início de `site/js/anuncios.js` e faça commit.
4. O Analytics só carrega para quem aceita os cookies (LGPD); a política de privacidade já explica isso.

### Ativando o Google AdSense
1. Espere ter algumas semanas de conteúdo no ar. Revise algumas matérias à mão: isso ajuda muito na aprovação.
2. Cadastre-se em https://adsense.google.com com o site `gameframe.com.br`.
3. Para a verificação, o AdSense oferece o **ads.txt**. Crie o arquivo `site/ads.txt` com a linha que ele mostrar (algo como `google.com, pub-XXXXXXXXXXXXXXXX, DIRECT, f08c47fec0942fa0`) e faça commit.
4. Depois de aprovado, crie 3 blocos de anúncio (Anúncios → Por bloco de anúncios → Display) e preencha `CLIENTE` e `SLOTS` no início de `site/js/anuncios.js`.
5. Faça commit. Os espaços passam a mostrar anúncios para quem aceitou os cookies.

## Cuidados editoriais e legais

- O robô **não copia texto**: escreve matéria própria e sempre credita e linka as fontes.
- **Imagens têm dono** (o veículo ou a empresa do jogo), mesmo quando a notícia é livre. O site mostra a imagem de compartilhamento da fonte com crédito e link, como fazem os agregadores, mas isso não equivale a uma licença. Se algum veículo pedir, remova o campo `"imagem"` daquela matéria em `site/data/noticias.json` (aparece a capa ilustrada). Para tirar todas as imagens de uma fonte, remova-a de `robo/fontes.json` ou peça que eu crie uma lista de bloqueio.
- Revise o portal de vez em quando. IA pode errar (principalmente um modelo rápido e grátis); tenha um canal de correção (o e-mail de contato) e corrija rápido.
- Para tirar uma matéria do ar, apague o item dela em `site/data/noticias.json` e faça commit.
