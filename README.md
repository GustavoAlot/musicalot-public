<p align="center">
  <img src="src/musicalot/static/favicon.svg" alt="" width="64" height="64">
</p>

<h1 align="center">Musicalot</h1>
<p align="center"><strong>Troque de app. Leve suas playlists.</strong></p>
<p align="center">Do Spotify para o YouTube Music, com revisão das músicas e progresso salvo.</p>

<p align="center">
  <a href="https://musicalot.onrender.com">Acessar o site</a> ·
  <a href="#por-que-criei-o-musicalot">A história</a> ·
  <a href="#funcionalidades">Funcionalidades</a> ·
  <a href="#rodar-localmente">Rodar localmente</a>
</p>

## Por que criei o Musicalot

Uma playlist reúne muito mais do que uma lista de nomes: são músicas descobertas ao longo do tempo, versões escolhidas e uma ordem que faz sentido para quem escuta. Trocar de plataforma não deveria significar montar tudo de novo, faixa por faixa.

Criei o Musicalot a partir dessa necessidade: levar minhas playlists do Spotify para o YouTube Music sem depender de uma assinatura de transferência. Retomei um protótipo antigo e transformei a ideia em uma aplicação com um fluxo direto: colar o link, conferir os resultados e confirmar a criação da playlist.

Durante o desenvolvimento, o desafio passou a ser também lidar com o que acontece no caminho: músicas com nomes parecidos, versões ao vivo, faixas indisponíveis, falhas de conexão e limites das APIs. Por isso, a revisão e a possibilidade de continuar uma operação fazem parte da experiência.

Hoje, o Musicalot é um **projeto pessoal e de portfólio**, em evolução. Ele reúne interface, integrações externas, autenticação, persistência, testes e publicação em uma infraestrutura gratuita.

![Interface do Musicalot com formulário de transferência, conta demonstrativa e histórico. Todos os dados são fictícios.](assets/showcase/workspace-desktop.png)

## Conheça o site

**[Abrir o Musicalot →](https://musicalot.onrender.com)**

A versão hospedada permite conhecer a interface. Para usar as funções da conta, entre pelo Google e autorize o acesso na página oficial do provedor. Cada pessoa usa sua própria conta; o histórico e os arquivos são separados por usuário.

**O consentimento Google ainda está em fase de testes:** o login fica restrito às contas cadastradas como usuários de teste pelo responsável. Ter o site publicado não significa que o acesso já esteja liberado para qualquer conta Google. A liberação geral depende das etapas de publicação e verificação do Google.

As transferências autorizadas usam a conta real e criam playlists privadas no YouTube. Confira as músicas antes de confirmar. As páginas de [privacidade](https://musicalot.onrender.com/privacy) e [condições de uso](https://musicalot.onrender.com/terms) estão disponíveis no site.

## Funcionalidades

- **Transferência pelo link:** exporta a playlist pública do Spotify, busca as músicas no YouTube Music e apresenta os resultados para revisão.
- **Revisão das correspondências:** filtros para músicas encontradas, pendências e não encontradas; escolha de outra versão ou decisão de pular uma faixa.
- **Confirmação antes de criar:** a playlist só é criada após a revisão e uma confirmação explícita.
- **Progresso salvo:** operações podem ser pausadas e retomadas, inclusive quando a cota do Google se esgota.
- **Arquivos independentes:** exportação em CSV e JSON e importação de um arquivo já existente, como alternativas ao fluxo completo.
- **Histórico organizado:** identifica extrações, importações de arquivo e transferências, com as músicas expandidas no próprio item.
- **Uso local ou hospedado:** a mesma base de código atende à instalação pessoal e ao site com contas separadas.

O fluxo principal é:

**Link do Spotify → busca das músicas → revisão → confirmação → playlist privada no YouTube Music.**

O aplicativo transfere referências às músicas. Ele não baixa nem hospeda arquivos de áudio.

## Conheça as telas

Capturas da aplicação real com **dados fictícios**, geradas em um ambiente isolado. Nenhuma conta Google ou playlist pessoal foi usada nesses cenários.

### Revisão das músicas

Resultados, pendências e alternativas de versão aparecem no próprio item do histórico.

![Revisão de uma playlist fictícia no Musicalot, com indicadores, filtros e opções de versão abertas.](assets/showcase/review-desktop.png)

<details>
<summary><strong>Entrada e experiência no celular</strong></summary>

![Tela pública de entrada do Musicalot, com botão de login Google.](assets/showcase/landing-desktop.png)

<p>
  <img src="assets/showcase/workspace-mobile.png" alt="Transferência e histórico no celular, com dados fictícios." width="280">
  <img src="assets/showcase/review-mobile.png" alt="Revisão de músicas no celular, com dados fictícios." width="280">
</p>

</details>

As seis imagens em PNG ficam em [assets/showcase](assets/showcase/). Para reproduzi-las, veja o [guia de capturas](docs/SHOWCASE.md).

## Um projeto gratuito, com limites reais

O ambiente hospedado é mantido como **demonstração de portfólio e projeto pessoal**, usando Render Free e Supabase Free. A disponibilidade depende desses serviços e das plataformas de música; não há garantia de funcionamento contínuo ou de capacidade para uso em grande escala.

| Limitação | O que isso significa na prática |
| --- | --- |
| Hospedagem gratuita | O Render pode suspender o serviço após inatividade; o primeiro acesso pode demorar. O Supabase também pode pausar o projeto por inatividade. |
| Cota do YouTube | A cota padrão permite aproximadamente 200 adições por dia, descontadas a criação e as leituras. No site, essa cota é compartilhada por todos os usuários. Playlists grandes podem precisar de vários dias. |
| Limites do beta hospedado | Até 2.000 faixas por operação, arquivos de até 10 MB e 10 operações no histórico de cada usuário. |
| Correspondência entre catálogos | A pontuação é uma heurística, não uma garantia de acerto. O melhor resultado acima de 50% é selecionado automaticamente e pode ser trocado na revisão. |
| Disponibilidade das músicas | Playlists precisam ser públicas no Spotify. Uma faixa ou versão pode não existir no catálogo de destino ou estar indisponível na região. |
| Acesso Google | Enquanto o consentimento estiver em teste, somente contas cadastradas pelo responsável conseguem entrar no site. |

A cota padrão dos métodos de playlist é de 10.000 unidades por dia: criar uma playlist custa 50 e adicionar cada faixa custa outras 50, além das leituras. O Musicalot salva o progresso quando a cota acaba; a continuação é manual, após sua renovação. Veja os [custos da API](https://developers.google.com/youtube/data/determine_quota_cost), os [limites do Render Free](https://render.com/docs/free) e do [Supabase Free](https://supabase.com/pricing).

Na validação real, uma playlist foi exportada com **1.512 de 1.512 faixas**, preservando a ordem. A importação criou uma playlist privada e chegou a **197 adições** antes de pausar por cota. A transferência integral e a retomada real no dia seguinte ainda não foram concluídas nessa validação. Os detalhes ficam no [registro de validação](docs/VALIDATION.md).

## Tecnologias e decisões

| Área | Tecnologias |
| --- | --- |
| Aplicação e API | Python, FastAPI e Uvicorn |
| Interface | HTML, CSS e JavaScript, sem etapa de build |
| Spotify | SpotifyScraper para metadados de playlists públicas |
| YouTube Music | ytmusicapi para busca pública e YouTube Data API para criar e preencher playlists |
| Autenticação | Google OAuth 2.0 com PKCE |
| Persistência | SQLite no modo local; PostgreSQL no modo hospedado |
| Hospedagem | Docker, Render Free e Supabase Free |
| Testes | pytest e testes nativos do Node.js com happy-dom |

As credenciais ficam fora do repositório. No ambiente hospedado, os tokens são criptografados antes de serem gravados no banco e as operações são vinculadas à conta e ao canal de destino. No modo local, a configuração e os tokens ficam na pasta privada `secrets/`, fora do Git; os tokens locais não têm criptografia em repouso.

## Rodar localmente

É possível usar a aplicação na própria máquina sem depender da disponibilidade do site. **Cada instalação local precisa configurar seu próprio projeto e cliente OAuth no Google para criar playlists.** As credenciais do ambiente hospedado não são distribuídas com o código.

Requisitos: **Python 3.11+** e conexão com a Internet. O ambiente validado foi Windows com Python 3.14.6; Node.js só é necessário para executar os testes da interface e gerar as capturas de portfólio.

### Windows / PowerShell

```powershell
git clone https://github.com/GustavoAlot/musicalot-public.git
cd musicalot-public
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[web]"
.\.venv\Scripts\musicalot serve
```

### Linux / macOS

```sh
git clone https://github.com/GustavoAlot/musicalot-public.git
cd musicalot-public
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[web]'
.venv/bin/musicalot serve
```

Abra **http://127.0.0.1:8765**. A exportação e a busca funcionam sem conectar uma conta. Para criar a playlist, abra **Configuração do aplicativo**, configure seu cliente Google e use **Continuar com Google**.

O passo a passo de OAuth, os comandos de terminal, a retomada de operações e as soluções para erros comuns estão no **[guia de uso local](docs/USAGE.md)**. Linux/macOS ainda não tiveram execução real validada nesta revisão.

Local e hospedado usam a mesma branch `main`. `MUSICALOT_ENV=local` é o padrão; `MUSICALOT_ENV=production` ativa o modo hospedado, que exige suas próprias variáveis e infraestrutura. Para publicar outra instância, siga o [guia de produção](docs/PRODUCTION.md).

## Documentação

- [Instalação, configuração Google e uso local](docs/USAGE.md)
- [Hospedagem, variáveis e limites de operação](docs/PRODUCTION.md)
- [Arquitetura e decisões técnicas](docs/DECISIONS.md)
- [Testes realizados e limites da validação](docs/VALIDATION.md)
- [Capturas de tela com dados fictícios](docs/SHOWCASE.md)
- [Cuidados antes de publicar o código](docs/PUBLISHING.md)
- [Contribuição, branches e commits](CONTRIBUTING.md)

## Autor

Desenvolvido por **[GustavoAlot](https://github.com/GustavoAlot)** como projeto pessoal e parte do portfólio.

O Musicalot é um projeto independente, sem vínculo oficial com Spotify, YouTube ou Google.
