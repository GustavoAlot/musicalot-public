# Musicalot

Exporta playlists públicas do Spotify para CSV/JSON e importa arquivos independentes no YouTube Music. Funciona localmente, sem TuneMyMusic, Soundiiz, Exportify, assinatura ou servidor pago.

O projeto oferece dois modos: **local**, em que quem clona configura seu próprio cliente Google, e **público**, em que quem mantém o site configura a integração uma vez e cada usuário entra com Google. A preparação do beta público inclui sessões, isolamento de dados, tokens criptografados, PostgreSQL e arquivos de deploy para Render Free + Supabase Free. O ambiente hospedado ainda precisa ser criado e validado; siga [o guia de produção](docs/PRODUCTION.md).

**Resultado real em 15/12/2026:** uma playlist foi exportada com **1.512/1.512 faixas**, na ordem original; CSV e JSON foram relidos e comparados integralmente. A transferência confirmada criou uma playlist privada e adicionou **197 músicas**, então pausou pelo limite do Google com o progresso salvo. A transferência completa ainda não foi concluída. Os arquivos pessoais e as credenciais ficam fora do Git. Veja [validação](docs/VALIDATION.md).

## Instalação e interface

Python 3.11+ e acesso à Internet. Ambiente validado: Windows, Python 3.14.6. Node é usado somente pelos testes da interface.

Execute na pasta que contém `pyproject.toml`. Quem clona o repositório entra diretamente nessa pasta:

```powershell
git clone https://github.com/GustavoAlot/musicalot.git
cd musicalot
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[web]"
.\.venv\Scripts\musicalot serve
```

Abra **http://127.0.0.1:8765**. O fluxo principal é **Transferir playlist**: cole a URL, acompanhe a busca, resolva as pendências e confirme a criação. **Já tenho um CSV ou JSON** e **Só exportar do Spotify** são ferramentas secundárias. Há progresso, pausa/retomada, downloads e filtros diretos para encontradas, duvidosas e não encontradas. Selecionar um candidato deixa uma escolha em rascunho; ela só é salva ao clicar em **Usar esta versão**, sem ser perdida pelas atualizações automáticas. Uma tarefa interrompida pelo encerramento do servidor aparece pausada no próximo início.

Local e produção usam a mesma `main` e o mesmo comando `musicalot serve`. A variável `MUSICALOT_ENV` seleciona `local` (padrão) ou `production`. No Render e no Docker, ela já está definida como `production`; os segredos são configurados no ambiente da hospedagem. O modo público exige a instalação extra `.[production]` e os parâmetros do [guia de produção](docs/PRODUCTION.md). Valores desconhecidos da variável são recusados, sem iniciar outro modo por engano.

O histórico identifica **Só extração**, **Importação de arquivo** e **Transferência completa** separadamente do status da operação. **Ver músicas e pendências** expande o próprio item; clicar novamente recolhe. A lista tem rolagem interna, sem navegar para outro bloco no fim da página. Confirmar uma versão ou pular uma música retorna à primeira página e ao início dessa lista, mantendo o filtro. Atualizações em segundo plano preservam sua posição enquanto você lê os resultados.

Para reproduzir todas as versões testadas:

```powershell
.\.venv\Scripts\python -m pip install -r requirements-lock.txt
.\.venv\Scripts\python -m pip install -e . --no-deps
```

Instalação apenas dos módulos de terminal: `python -m pip install -e .`. Para desenvolvimento, instale `python -m pip install -e ".[web,dev]"` dentro do ambiente virtual.

Em Linux/macOS:

```sh
git clone https://github.com/GustavoAlot/musicalot.git
cd musicalot
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[web]'
.venv/bin/musicalot serve
```

Esses comandos usam os mesmos módulos; a execução real foi validada no Windows. Nos exemplos seguintes, substitua `.\.venv\Scripts\musicalot` por `.venv/bin/musicalot` ao usar Linux/macOS.

Na primeira execução, exportação e busca musical já funcionam sem login. Para criar a playlist no destino, configure seu próprio cliente Google em **Configuração do aplicativo** e use **Continuar com Google**, conforme o guia abaixo. Essa configuração é necessária em cada instalação local; o repositório não distribui um cliente compartilhado.

## Exportar sem login no Spotify

```powershell
.\.venv\Scripts\musicalot export "https://open.spotify.com/playlist/ID_DA_PLAYLIST" --output exports/playlist
```

Substitua `ID_DA_PLAYLIST` pelo ID da sua playlist pública. Gera os dois formatos. A URL aceita apenas HTTPS e `open.spotify.com/playlist/<id>`, incluindo prefixo de idioma e parâmetros de compartilhamento. Links encurtados não são seguidos automaticamente.

O extrator usa SpotifyScraper 3.9.2 com `max_tracks=None`, paginação de 100 itens e limite de duas requisições por segundo. Valida total, posições e revisão da playlist entre as páginas e em uma leitura final sem cache. Em caso de mudança ou resultado parcial, sai com erro e não publica o resultado como completo. Repita o mesmo comando para reaproveitar páginas válidas em cache por até uma hora.

Oito faixas da playlist de teste foram marcadas como indisponíveis pelo Spotify. Seus metadados foram preservados com `available=false`. O endpoint público não forneceu ISRC; o campo permanece `null`, sem códigos inventados. Álbuns, artistas, IDs, URLs, títulos e durações foram recuperados para todas as 1.512 faixas.

## Buscar e revisar sem modificar contas

```powershell
.\.venv\Scripts\musicalot prepare exports/playlist.json --limit 5
```

O comando retorna o ID da operação. CSV e JSON da mesma exportação geram a mesma identidade. Repetir `prepare` retoma as buscas, preserva decisões e tenta novamente os erros. `--limit 5` cria uma operação de amostra distinta da playlist inteira; sem essa opção, processa todas as faixas.

```powershell
.\.venv\Scripts\musicalot report ID_DA_OPERACAO
.\.venv\Scripts\musicalot review ID_DA_OPERACAO 3 --video-id ID_DO_CANDIDATO
# Ou decidir explicitamente não importar a faixa:
.\.venv\Scripts\musicalot review ID_DA_OPERACAO 3 --skip
```

O melhor candidato com pontuação **acima de 50%** é aprovado automaticamente, conforme a preferência do usuário. Exatamente 50% ou menos permanece pendente; a proximidade de outro candidato não exige revisão. Você ainda pode escolher outra versão ou pular uma faixa. Use um `video_id` presente nos candidatos do relatório. Todas as pendências devem ter uma decisão antes de criar a playlist, inclusive as músicas não encontradas. Isso impede que uma aprovação tardia altere a ordem já importada.

Ao iniciar o servidor ou retomar `prepare`, buscas salvas cuja importação ainda não começou são reclassificadas usando os candidatos já pesquisados. Escolhas manuais e decisões de pular são preservadas; playlists com criação/adição já iniciada mantêm suas decisões e a identidade da operação, evitando gerar uma segunda importação.

## Conectar a conta de destino

A busca pública funciona sem conexão. No uso normal, basta clicar em **Continuar com Google**, escolher a conta e conceder acesso às playlists na página oficial do Google. Informar ou verificar apenas um e-mail não autoriza acesso à conta YouTube.

Antes disso, **quem configura o aplicativo** precisa registrar a integração uma vez no Google Cloud. Essa etapa fica separada em **Configuração do aplicativo**, sem pedir arquivos técnicos no login normal:

1. Abra **Configuração do aplicativo**, no cartão YouTube Music.
2. No Google Cloud, crie um projeto, habilite **YouTube Data API v3** e configure o Google Auth Platform. Se estiver em teste, inclua seu e-mail em **Público-alvo → Usuários de teste**.
3. Em **Clientes**, crie um cliente OAuth do tipo **Aplicativo da Web** e cadastre `http://127.0.0.1:8765/api/auth/callback` em **URIs de redirecionamento autorizados**. Salve e baixe o JSON atualizado. Esse foi o tipo validado nesta instalação. O código também aceita **App para computador**, coberto por testes controlados.
4. Importe esse arquivo na configuração do Musicalot. Ele é salvo em `secrets/client.json`; IDs e segredos não são retornados pela API nem incluídos em relatórios.
5. A integração está configurada. No uso normal, clique em **Continuar com Google**, escolha a conta na aba oficial do Google e conceda a permissão. Ao retornar, o app valida o acesso ao YouTube Music e mostra o nome da conta conectada. A configuração é reutilizada nos próximos acessos.

Também é possível pré-configurar o cliente pelo ambiente do processo, sem importação de JSON pela interface. Defina `YTMUSIC_CLIENT_ID`, `YTMUSIC_CLIENT_SECRET` e `YTMUSIC_CLIENT_TYPE=installed` (Desktop) ou `web`. Para um cliente Web, defina também `YTMUSIC_REDIRECT_URI` com o endereço exato cadastrado no Google. Essas variáveis são de quem mantém a instalação; não são solicitadas ao usuário no login. Reinicie o servidor depois de alterá-las. O arquivo local `secrets/client.json`, quando presente, tem precedência.

O login usa Authorization Code com **PKCE S256**, estado aleatório de uso único com validade de dez minutos e retorno para o endereço local `/api/auth/callback`. Endpoints de autorização e troca de código são fixos do Google; URLs enviadas no arquivo de configuração são ignoradas. Cancelar uma conexão impede salvar um token cuja troca ainda estava em andamento. Tokens e códigos de autorização não são devolvidos ao frontend; o callback redireciona para uma página limpa. É possível verificar novamente, trocar de conta ou desconectar pela interface.

O modo local também aceita um cliente do tipo **Aplicativo da Web**, desde que o endereço exato exibido na configuração (por exemplo, `http://127.0.0.1:8765/api/auth/callback`) esteja cadastrado nos URIs de redirecionamento do Google. Para o site público, use o comando e a configuração separados do [guia de produção](docs/PRODUCTION.md), com callback HTTPS e as verificações exigidas pelo Google.

Se você já criou um cliente Web, adicione o endereço local de retorno no Google Cloud, salve e **baixe um JSON atualizado depois dessa alteração**. Em seguida, importe esse arquivo em **Configuração do aplicativo**. O arquivo baixado antes da alteração pode não conter o endereço necessário. Para um cliente Desktop, o cadastro manual desse URI não é necessário. Em ambos os casos, habilite YouTube Data API v3 no mesmo projeto e, se a tela de consentimento estiver em teste, inclua o e-mail da conta usada nos usuários de teste. Depois, **Continuar com Google** inicia a autorização; apenas criar o ID do cliente ainda não conecta uma conta.

O comando de terminal `auth` continua disponível para o fluxo anterior de dispositivos. **Somente esse fluxo** requer um cliente **TVs and Limited Input devices** e as variáveis abaixo:

```powershell
$env:YTMUSIC_CLIENT_ID = "SEU_CLIENT_ID"
$env:YTMUSIC_CLIENT_SECRET = "SEU_CLIENT_SECRET"
$env:YTMUSIC_CLIENT_TYPE = "device"
.\.venv\Scripts\musicalot auth
```

No fluxo de dispositivos, abra a URL oficial e informe o código visível. Em ambos os fluxos, sua senha é digitada somente no Google. Os tokens são salvos em `secrets/oauth.json`, com renovação pelo endpoint oficial do Google; o arquivo permanece sensível, sem criptografia em repouso. No Windows, herda as permissões locais da pasta do usuário; em POSIX, pasta/arquivo recebem permissões 700/600. O app não lê cookies, perfis de navegador nem tokens do protótipo. Desconectar remove a cópia local dos tokens; a revogação completa pode ser feita nas permissões da sua conta Google.

As políticas do consentimento Google, a conta de teste e a expiração/revogação podem exigir nova autorização. Referências: [OAuth para apps de computador](https://developers.google.com/identity/protocols/oauth2/native-app) e [fluxo de dispositivos do ytmusicapi](https://ytmusicapi.readthedocs.io/en/stable/setup/oauth.html).

## Criar ou retomar a playlist

**Este comando altera a conta conectada. Execute somente depois de revisar o relatório.**

```powershell
.\.venv\Scripts\musicalot apply ID_DA_OPERACAO --confirm
```

Cria uma playlist **privada** pela YouTube Data API oficial. Adiciona uma faixa por requisição, com posição explícita e progresso salvo por ocorrência. Ocorrências repetidas não são removidas da entrada; se a API recusar uma repetição, a importação pausa sem descartá-la nem contabilizá-la como adicionada. Repetir o comando usa a mesma playlist e reconcilia as adições com o conteúdo remoto. O relatório final contém o link do YouTube Music. Use uma pasta `--data-dir` distinta para cada conta de destino; a identidade da operação não inclui uma conta Google.

A cota padrão do projeto Google é de **10.000 unidades por dia** para esses métodos. Criar a playlist custa 50 unidades e adicionar cada ocorrência custa outras 50, além das leituras. Isso permite aproximadamente 199 adições no primeiro dia, se o projeto não tiver outro consumo relevante. Uma playlist com 1.500 músicas exige cerca de 75.050 unidades, mais as verificações: com a cota padrão, a importação precisa continuar em vários dias. A cota é compartilhada pelo projeto, inclusive em um futuro serviço público. [Custos e renovação da cota](https://developers.google.com/youtube/data/determine_quota_cost).

Quando o Google recusa uma operação por falta de cota, o Musicalot pausa com o progresso salvo. Aguarde a renovação e use **Continuar importação** na revisão, ou execute `apply --confirm` novamente. Reconectar a conta não aumenta a cota. O limite não dispara cobrança automática; um pedido de aumento está sujeito à análise do Google. A busca musical pública permanece separada, via ytmusicapi, sem consumir chamadas de busca da Data API.

A cota renova à meia-noite no horário do Pacífico: às 5h de Brasília durante o horário padrão de lá e às 4h durante o horário de verão. A retomada é manual; o aplicativo não agenda uma execução para o dia seguinte. Você pode fechar o servidor e voltar depois, preservando a pasta `data/` e a configuração em `secrets/`.

Uma resposta de escrita perdida não é repetida automaticamente. A adição pendente é salva antes da requisição e, na retomada, o conteúdo remoto é comparado com a sequência exata esperada. Se ela já estiver lá, é reconhecida sem duplicação. Estados antigos com lotes pendentes continuam compatíveis. Se houve inserção parcial ou edição externa, a operação para para intervenção, sem apagar conteúdo remoto. Uma rejeição explícita da API limpa a pendência daquela requisição, permitindo retomada segura sem tratá-la como uma escrita de resultado incerto.

Conflitos HTTP 409 durante uma adição exigem leitura da playlist e conferência do marcador e da sequência completa. Se a ocorrência exata já estiver presente, o progresso avança sem reenviá-la. Se só o prefixo confirmado estiver presente, conflitos temporários recebem no máximo três novas tentativas, com espera de 1, 2 e 4 segundos e nova conferência a cada conflito. Conteúdo divergente ou leitura inconclusiva mantém a escrita pendente. A razão `videoAlreadyInPlaylist` é tratada separadamente: quando a nova ocorrência não aparece na posição esperada, a operação pausa sem pular a faixa. [Erros documentados da API](https://developers.google.com/youtube/data/reference/rest/v3/errors#playlistItems_youtube.playlistItems.insert).

Se o lote não apareceu e você verificou que não há escrita ainda em processamento, `apply ID --confirm --retry-uncertain` autoriza nova tentativa **apenas quando o prefixo confirmado está intacto**. Sem uma chave de idempotência oferecida pela plataforma, não há garantia absoluta de execução única diante de uma resposta indefinidamente atrasada; o padrão é interromper na incerteza.

Uma criação sem resposta é procurada pelo marcador `[musicalot:ID]` na descrição. Se não for identificada com segurança, o programa não cria outra. Recupere com:

```powershell
.\.venv\Scripts\musicalot attach ID_DA_OPERACAO ID_DA_PLAYLIST
.\.venv\Scripts\musicalot apply ID_DA_OPERACAO --confirm
```

`attach` exige o marcador correspondente. As decisões ficam bloqueadas depois de iniciar a criação. `Ctrl+C` interrompe o terminal; executar novamente retoma o estado persistido.

## Transferência com arquivo intermediário

```powershell
.\.venv\Scripts\musicalot transfer "https://open.spotify.com/playlist/ID_DA_PLAYLIST" --output exports/backup --limit 5
```

O comando executa `export` e entrega o caminho do JSON salvo a `prepare`. Os arquivos CSV/JSON permanecem disponíveis. A criação exige revisão e `apply --confirm` separado. Na interface, o formulário principal segue o mesmo fluxo e pede uma confirmação clara em uma janela antes de criar a playlist.

## Formatos de arquivo

JSON versão 1: objeto com `name`, `description`, `owner`, `url`, `spotify_id`, `total_tracks`, `exported_at` (UTC), `complete`, `schema_version` e `tracks`. Cada faixa tem `position`, `title`, `artists` (lista), `album`, `duration_ms`, `spotify_id`, `url`, `isrc` e `available`. Campos não disponíveis são `null`.

CSV: UTF-8 com BOM, cabeçalho convencional e campos citados conforme CSV. `artists` contém uma lista JSON para preservar artistas com vírgulas/ponto e vírgula; os metadados são repetidos em colunas `playlist_*`, permitindo importar o CSV sozinho. Um CSV externo pode conter apenas `title,artists`, com artistas separados por `;`; as posições são inferidas se ausentes. Campos de metadados, se presentes, devem ser consistentes entre linhas. CSV vazio contém apenas cabeçalho; nesse caso, use o JSON para preservar os metadados da playlist vazia.

Posições fora de ordem, lacunas, tipos inválidos, extrações marcadas incompletas ou divergência do total são recusados. O tamanho máximo de entrada é 100 MB como proteção de memória; não há limite comercial de faixas.

## Arquitetura, persistência e limites

```text
Spotify URL → extractor.py → CSV + JSON em disco
                                      ↓
CSV/JSON externo → files.py → importer.py → youtube.py → YouTube Music
                                   ↕
                             matching.py / SQLite

cli.py e web.py chamam os mesmos módulos
```

O importador não importa nem faz requisições ao Spotify. `files.py` é um contrato de dados sem dependências de plataforma. FastAPI serve HTML/CSS/JavaScript sem build, escolhido para manter uma aplicação local simples. O repositório contém a aplicação Python atual e os testes da interface.

`data/musicalot.sqlite3` guarda tarefas, resultados por posição, decisões e lotes pendentes em WAL. `data/sources/` preserva a entrada de cada operação; `data/reports/` contém relatórios; `data/spotify-cache/` contém páginas públicas sem tokens. Pesquisas no YouTube ficam em cache por sete dias. Backup para retomada: preserve **toda a pasta `data/` e os arquivos intermediários**; proteja `secrets/` separadamente.

A concorrência de rede é limitada a uma operação por worker/processo e protegida por locks do sistema operacional para impedir duas execuções da mesma operação. Leituras têm retries limitados, backoff exponencial, jitter e respeito a `Retry-After`. A pausa aguarda a requisição em andamento; um lote já enviado é concluído ou reconciliado na retomada.

SpotifyScraper e as buscas públicas do ytmusicapi usam endpoints web não oficiais, sujeitos a mudanças e restrições. A verificação de conta, leitura de playlists e criação/adição usam `official_youtube.py`, pela YouTube Data API oficial. Não prometemos disponibilidade permanente nem aprovação oficial das plataformas. Não há proxy rotativo, resolução de CAPTCHA, extração de cookies ou contorno de bloqueios. Itens removidos/episódios omitidos pelo scraper fazem a contagem falhar; o app recusa chamar esse resultado de completo. A pontuação é heurística e não uma probabilidade calibrada; Art Tracks recebem preferência, sem equivaler a certificação independente de autoria. Buscas usam o catálogo em inglês e podem variar por região.

O servidor escuta apenas `127.0.0.1`, sem CORS aberto, aceita hosts locais, exige token de sessão para mutações e rejeita origens externas. Não publique esse servidor na Internet. Exportações, banco, tokens, ambiente virtual e credenciais são ignorados pelo Git. Cada instalação mantém sua própria autorização Google fora dos arquivos versionados.

## Verificação

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m pip check
# Testes dos cliques e da atualização da interface (Node somente para desenvolvimento):
npm.cmd ci --ignore-scripts
npm.cmd test
# Com o servidor iniciado e acesso à Internet: teste real somente de leitura
.\.venv\Scripts\python scripts/validate_live.py --export exports/playlist
```

O script real requer uma exportação prévia no caminho informado por `--export`. Ele valida os arquivos, executa Transferir pela API com amostra de cinco faixas e testa os downloads. Não autentica nem modifica contas. Com a autorização já salva, `scripts/diagnose_google.py` verifica a conta e lista as playlists pela API oficial, sem criar ou alterar playlists e sem imprimir tokens. Os testes unitários usam respostas controladas e um catálogo em memória para injetar falhas; não substituem evidência real das integrações. OAuth, criação e adição foram validados nesta instalação após confirmação explícita do dono da conta. Veja [decisões e pesquisa](docs/DECISIONS.md) e [resultados dos testes](docs/VALIDATION.md).

## Problemas comuns

| Mensagem ou situação | Como continuar |
|---|---|
| Porta 8765 em uso / erro 10048 | Abra `http://127.0.0.1:8765`; pode haver um Musicalot já aberto. Para outra porta: `musicalot serve --port 8766`. Em um cliente Google Web, cadastre também o callback exato dessa porta e importe o JSON atualizado. |
| App Google não verificado / acesso bloqueado | Com o app em **Testando**, inclua o mesmo e-mail do login nos usuários de teste do projeto. Confira se está no projeto do cliente importado. |
| YouTube Data API desativada | Ative **YouTube Data API v3** no projeto do cliente e use **Verificar conexão**. |
| Nenhum canal YouTube encontrado | Abra o YouTube com a conta escolhida, conclua a configuração do canal e verifique novamente. |
| Limite de requisições após cerca de 200 adições | Aguarde a renovação diária e use **Continuar importação** na mesma operação. |
| Conflito HTTP 409 | A importação confere o destino e tenta novamente conflitos temporários. Se continuar pausada, confira a mensagem da operação; uma repetição recusada não é pulada automaticamente. |
| Token revogado ou expirado | Reconecte pelo Google. No modo de teste do Google, novas autorizações podem ser necessárias. Preserve `data/` para manter o progresso. |
| Músicas não encontradas | Escolha outra versão disponível ou pule explicitamente antes de iniciar a criação. O score acima de 50% é uma heurística e pode aprovar uma versão incorreta. |

## Publicação do código

O código pode ser compartilhado para uso local. O deploy do beta público segue o [guia de produção](docs/PRODUCTION.md); criar o serviço e concluir a verificação Google ainda são etapas de quem mantém a instalação.

Os procedimentos de revisão e publicação estão em [publicação](docs/PUBLISHING.md). Para contribuir, siga a organização de branches e commits em [CONTRIBUTING.md](CONTRIBUTING.md).

A licença de distribuição será definida pelo autor posteriormente.
