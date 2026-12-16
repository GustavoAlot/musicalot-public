# Validação

Data: 15/12/2026. Ambiente executado: Windows, Python 3.14.6, SpotifyScraper 3.9.2 e ytmusicapi 1.12.4. Dependências fixadas em `requirements-lock.txt`.

## Testes automatizados

**95 testes Python e 21 testes da interface passaram.** Cobrem contrato CSV/JSON, paginação, recusa de extração parcial, matching, limite estrito de 50%, decisões manuais, importação, locks, proteção HTTP, configuração Google e OAuth com PKCE.

As falhas simuladas incluem resposta perdida de criação/adição, inserção parcial, edição externa, cota esgotada, HTTP 409 temporário, ocorrência já aplicada e duplicata recusada. Conferência do prefixo, limite de tentativas e preservação da pendência são verificados. As respostas controladas de OAuth cobrem estado de uso único, cancelamento, expiração e ausência de segredos nas respostas.

Os testes da interface usam happy-dom 21.0.4. Cobrem confirmação separada da seleção, preservação de rascunhos e cliques durante atualizações, tipos no histórico, expansão no próprio item, filtros, rolagem interna e confirmação explícita da criação. Não equivalem a uma revisão visual em navegador.

`pip check`, compilação Python, verificação de sintaxe JavaScript e `git diff --check` passaram. Starlette emite um aviso de depreciação sobre httpx no TestClient, sem falhar os testes.

## Integração real

| Verificação | Resultado observado |
|---|---|
| Playlist pública Spotify | 1.512/1.512 faixas recuperadas em 16 páginas |
| CSV e JSON | Relidos e comparados integralmente, com posições contínuas e ordem preservada |
| Faixas indisponíveis | 8 ocorrências preservadas com seus metadados |
| ISRC | Não fornecido pelo endpoint público; mantido nulo |
| Revisão da playlist | Conferida entre páginas e na leitura final |
| Busca no YouTube Music | Executada com metadados reais, sem modificar contas |
| Google OAuth | Autorização real com cliente Web e usuário de teste |
| API oficial | Conta e biblioteca responderam HTTP 200 |
| Transferência confirmada | Playlist privada criada e 197 músicas adicionadas |
| Retomada | Conferência real do prefixo com 81 itens; mesma playlist retomada sem nova criação |
| Limite do Google | Operação pausada com 197 adições, estado persistido e nenhuma adição pendente de confirmação |

Os dados, nomes de conta, arquivos exportados e credenciais usados nessas verificações ficam fora do repositório. Nenhum serviço comercial intermediário foi usado.

## Instalação independente

Uma cópia dos arquivos de código foi instalada em um ambiente virtual vazio, sem dados ou credenciais da instalação original. `pip install -e ".[web,dev]"`, `pip check`, `musicalot --help` e todos os testes Python passaram nesse ambiente. A página inicial, a configuração sem conta conectada e os arquivos complementares da interface responderam HTTP 200 pelo TestClient.

O wheel foi gerado e inspecionado: contém os sete arquivos de `static/` e não inclui os diretórios de dados, credenciais ou exportações. A checagem de distribuição também compara arquivos com padrões e valores sensíveis locais, sem imprimi-los.

## Limites desta validação

A transferência integral e a retomada real após renovação da cota ainda não foram concluídas. A recusa real de uma ocorrência repetida e uma renovação OAuth forçada não têm validação dedicada; seus caminhos foram testados com respostas controladas.

Linux/macOS, outras versões de Python e a interface renderizada em um navegador real não foram executados nesta revisão. O runtime de navegador disponível não tinha um navegador conectado. A licença foi adiada por decisão do autor.

## Preparação do beta público

Correção TLS do deploy: **125 testes Python passaram**, incluindo seis casos da configuração de CA. Os 19 testes PostgreSQL também passaram usando a CA via `MUSICALOT_DATABASE_CA_CERT`, com certificado e hostname verificados. O diagnóstico sem autenticação do pooler hospedado identificou uma cadeia assinada pela Supabase Intermediate 2021 CA; a confiança padrão do sistema não a validou. O certificado do painel agora pode ser configurado explicitamente no Render, sem reduzir o modo `verify-full`. O deploy hospedado deve ser repetido com essa variável preenchida.

A suíte atual passou com **119 testes Python e 24 testes da interface**. Os casos adicionais verificam sessões seguras, rotação do cookie, vínculo do OAuth ao navegador, PKCE, cancelamento durante a troca do código, isolamento entre duas contas, bloqueio de leitura/revisão/retomada/download de tarefas de outra conta, exclusão e gravações atrasadas. Tokens são criptografados e vinculados à área de trabalho; uma credencial copiada entre áreas é recusada. A renovação usa o cofre criptografado sem criar arquivos de token. A seleção por `MUSICALOT_ENV` também foi testada, incluindo modo local padrão, produção, prioridade de porta e recusa de valores inválidos.

**19 testes de persistência e login também passaram com PostgreSQL 18.7 real**, em servidor temporário na interface de loopback, com certificado TLS e `sslmode=verify-full`. Os binários oficiais foram conferidos pelo SHA-256 publicado pelo fornecedor. O servidor de teste foi encerrado ao final. Google foi simulado nesses testes; nenhuma conta real ou playlist foi modificada nessa etapa.

O deploy foi preparado para Render Free + Supabase Free, com imagem Python oficial identificada por digest, configuração de segredos, health checks e documentação. Docker não está instalado no ambiente de desenvolvimento; o build foi executado no Render durante a publicação.

## Ambiente hospedado em 15/12/2026

O serviço foi publicado em https://musicalot.onrender.com após a configuração do certificado CA do Supabase. Em verificações HTTP de leitura, a página inicial, `/readyz`, `/privacy` e `/terms` responderam 200. A configuração pública indicou OAuth configurado e sessão anônima; a consulta anônima às tarefas foi recusada com 401. Os callbacks local e hospedado foram salvos no cliente Google Web.

Isso confirma a disponibilidade das rotas verificadas e a prontidão reportada pelo serviço, sem comprovar uma transferência completa no ambiente hospedado. O login Google real no domínio público e a liberação do consentimento para qualquer conta ainda não tiveram conclusão confirmada nesta revisão. Consulte `PRODUCTION.md`.

O ajuste do cartão de entrada e a inclusão do favicon passaram pelos 24 testes da interface e pelos 10 testes das rotas local/pública. O SVG foi servido com HTTP 200 e tipo `image/svg+xml` no TestClient local. Não houve inspeção visual em navegador nessa etapa.

## Capturas de portfólio

Em uma etapa posterior, foram geradas e inspecionadas seis capturas reais da interface com Playwright 1.66.0 e Chromium isolado: entrada, transferência/histórico e revisão, em computador e celular. A automação usa os arquivos reais da interface com respostas fictícias de um servidor local independente. Nenhum banco, credencial ou perfil pessoal é carregado; requisições para fora do servidor temporário são bloqueadas.

Os seis cenários concluíram sem erros de JavaScript, avisos inesperados ou transbordamento horizontal. A revisão no computador mostra alternativas de versão abertas; no celular, mostra o filtro de músicas não encontradas. Os 24 testes da interface também passaram após a inclusão da ferramenta de captura. Essas imagens validam a apresentação dos cenários demonstrativos, sem comprovar login Google ou transferência reais. A geração pode ser repetida com `npm run capture:showcase`; veja `SHOWCASE.md`.
