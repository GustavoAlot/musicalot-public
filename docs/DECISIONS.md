# Arquitetura e decisões

## Arquivos como contrato entre as plataformas

O extrator lê uma playlist pública do Spotify e grava CSV e JSON. O importador recebe esses arquivos, sem importar o extrator nem consultar o Spotify. O fluxo completo da interface também passa pelo arquivo salvo. `files.py` valida posições, contagem, metadados e versão do formato.

Python, dataclasses, SQLite e FastAPI permitem usar os mesmos módulos pelo terminal e pela interface local. A interface usa HTML, CSS e módulos JavaScript, sem build de frontend. Node é necessário somente para os testes de DOM.

## Extração do Spotify

SpotifyScraper 3.9.2 recupera metadados públicos com paginação e `max_tracks=None`. O adapter verifica contagem, posições e revisões entre as páginas e em uma consulta final. Um fallback parcial não é aceito como exportação completa. Itens indisponíveis são preservados, e campos ausentes permanecem nulos.

O adapter usa endpoints web não oficiais, sujeitos a alterações. Não usa login Spotify, cookies do navegador, proxy rotativo nem mecanismos de contorno de bloqueios. A API oficial do Spotify exige uma integração própria; ela não foi implementada como fallback. [SpotifyScraper](https://spotifyscraper.readthedocs.io/en/latest/).

## Busca e operações no YouTube

As buscas públicas usam o catálogo musical do ytmusicapi 1.12.4, com título, artistas, álbum e duração. Resultados ficam em cache por sete dias. Conta, biblioteca, criação e adição usam exclusivamente a YouTube Data API oficial; os endpoints autenticados não oficiais não são usados.

O login no navegador usa Authorization Code com PKCE S256, estado aleatório de uso único e expiração de dez minutos. O cliente JSON fica em `secrets/client.json`; tokens ficam em `secrets/oauth.json`. O callback processa o código no backend e redireciona para uma URL limpa. Cancelar uma autorização impede salvar um resultado atrasado. O adapter renova tokens pelo endpoint oficial do Google, preservando refresh token e escopo. A opção de autorização por dispositivo no terminal exige um cliente Google próprio desse tipo.

Cada ocorrência aprovada recebe uma chamada `playlistItems.insert`, com posição explícita. A cota padrão para esses métodos é de 10.000 unidades por projeto/dia; criar uma playlist custa 50 e cada adição custa 50, além das leituras. A cota é uma limitação do Google e pode exigir retomada em outros dias. [Custos oficiais](https://developers.google.com/youtube/data/determine_quota_cost).

## Matching e revisão

O ranking compara título (0,46), artistas (0,30), duração (0,18) e álbum (0,06). Campos ausentes redistribuem pesos e podem reduzir o score. Versões divergentes recebem penalidades. ISRC, quando disponível nos dois catálogos, participa da avaliação. Art Tracks recebem preferência de 0,025.

O melhor candidato com score estritamente maior que 0,50 é aprovado automaticamente, sem exigir margem para o segundo. Exatamente 0,50 ou menos permanece pendente. A pontuação é uma heurística, não uma probabilidade calibrada. É possível revisar a versão ou pular a faixa antes da criação. `match_policy` versiona a regra de aprovação; reclassificações preservam decisões manuais e não alteram destinos já iniciados.

Selecionar um candidato deixa um rascunho; confirmar é uma ação separada. Atualizações periódicas preservam rascunhos, botões e rolagem. O histórico identifica o tipo de operação e expande a revisão dentro do próprio item.

## Persistência e retomada

SQLite em WAL guarda tarefas, resultados por posição, decisões e adições pendentes. Locks do sistema operacional impedem duas execuções da mesma operação. Antes de criar ou adicionar, a intenção é persistida. Uma criação sem resposta é recuperada por marcador. Uma adição sem resposta exige comparar a sequência remota inteira com o prefixo esperado; a presença do vídeo em qualquer outra posição não confirma aquela ocorrência.

Timeouts e HTTP 5xx de escrita não recebem repetição automática. Conflitos HTTP 409 exigem conferir marcador e sequência; se o prefixo anterior permanecer intacto, há no máximo três novas tentativas, com esperas de 1, 2 e 4 segundos. A ocorrência exata já aplicada é reconhecida sem reenvio. Divergência ou leitura inconclusiva preserva a pendência. `videoAlreadyInPlaylist` pausa sem descartar uma ocorrência da entrada. [Erros de playlistItems](https://developers.google.com/youtube/data/reference/rest/v3/errors#playlistItems_youtube.playlistItems.insert).

Rejeição por cota pausa com progresso salvo. A retomada após a renovação é manual. A plataforma não oferece uma chave de idempotência para essas escritas; não há garantia absoluta diante de respostas indefinidamente atrasadas. A operação para quando não consegue comprovar o resultado.

## Escopo local

O servidor escuta em `127.0.0.1`, aceita hosts locais e exige token de sessão nas mutações. Não há isolamento de múltiplos usuários. Cada pessoa que clona configura sua própria integração Google. Um serviço público requer outra etapa de implementação, com sessões e isolamento de contas, credenciais, arquivos e tarefas.

## Entrada pública preparada

`musicalot production` usa uma fábrica separada e configuração obrigatória pelo ambiente. Sessões HTTP-only com cookies Secure e CSRF vinculam o navegador ao login Google; a área de trabalho deriva da identidade OpenID e do canal YouTube. O cliente é configurado pelo operador e não pode ser substituído por uploads no site.

PostgreSQL mantém registros por área de trabalho, tokens criptografados e arquivos comprimidos recuperáveis após perder o cache. Uma trava de sessão coordena uma instância e um executor limitado. Exclusão invalida sessões e gerações de autorização para bloquear gravações atrasadas. A interface pública oferece login, logout, exclusão de dados e páginas de privacidade/condições; evita repetir listas inalteradas no polling. O processo local e seu armazenamento permanecem separados. Os limites e a validação hospedada pendente estão em `PRODUCTION.md`.
