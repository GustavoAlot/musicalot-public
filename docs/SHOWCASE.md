# Capturas para o portfólio

As capturas devem mostrar a interface real com dados fictícios, sem e-mails, tokens, nomes de contas ou playlists pessoais. O servidor de demonstração usa os mesmos HTML, CSS e módulos da interface; apenas as respostas de dados são simuladas. Ele não usa banco, credenciais nem serviços externos e não executa transferências.

## Gerar automaticamente

Instale as dependências de desenvolvimento e o navegador isolado do Playwright:

```sh
npm ci
npx playwright install chromium
npm run capture:showcase
```

Python 3.11+ precisa estar disponível como `python`. Se necessário, defina `SHOWCASE_PYTHON` com o caminho do seu executável. No PowerShell, use `npm.cmd` e `npx.cmd` caso a política de execução bloqueie os comandos sem extensão.

O capturador inicia um servidor temporário em uma porta livre de `127.0.0.1`, abre um Chromium sem janela e cria um contexto novo para cada tamanho de tela. Ele não usa seu Opera, Edge, perfis pessoais, cookies ou autorizações Google. Requisições para outros endereços são bloqueadas. O navegador e o servidor temporários são encerrados ao final, inclusive em caso de erro.

São gerados seis PNGs e um manifesto em [`assets/showcase/`](../assets/showcase/): entrada, área de trabalho e revisão, para computador e celular. A execução é explícita e substitui esses arquivos; os testes comuns não regeneram imagens.

## Abrir os cenários

Na raiz do repositório, execute com Python 3.11+:

```sh
python scripts/showcase.py --port 8767
```

O servidor escuta somente `127.0.0.1`. Encerre com `Ctrl+C`.

| Cena | Endereço | Conteúdo |
| --- | --- | --- |
| Entrada | http://127.0.0.1:8767/?scene=landing | Apresentação e cartão de login Google |
| Área de trabalho | http://127.0.0.1:8767/?scene=workspace | Formulário de transferência, conta demonstrativa e histórico |
| Revisão | http://127.0.0.1:8767/?scene=review | Histórico com resultados e pendências expandidos |

Os controles de navegação, filtros e abertura de versões usam a interface normal. Ações que exigem uma gravação mostram um aviso de demonstração. Downloads, login real e links de políticas não são implementados nesse servidor; use o aplicativo normal para testar esses fluxos.

## Padrão das imagens

Capture a área útil da página, sem barras do navegador ou do sistema. A automação usa uma janela de 1440 px de largura no computador e 390 px no celular. A captura móvel tem densidade 2 para exportação mais nítida. A revisão é recortada ao cartão da operação; no computador, exibe as alternativas de versão abertas, e no celular, o filtro de músicas não encontradas. As demais cenas incluem a página inteira.

Priorize estas vistas:

1. Tela inicial pública com o cartão de entrada.
2. Área de transferência com o início do histórico.
3. Revisão com indicadores, filtros e uma escolha de versão aberta.
4. Área de transferência no celular.

Salve os arquivos aprovados em `assets/showcase/`, com nomes descritivos e versões PNG para exportação. As imagens só devem entrar no README depois de capturadas e conferidas visualmente. Identifique-as como demonstração com dados fictícios no texto e nas descrições alternativas.

O capturador aguarda o carregamento dos dados e das fontes e recusa capturas com erros de JavaScript, avisos inesperados ou transbordamento horizontal. Ainda assim, confira visualmente as imagens depois de alterar a interface. Elas ilustram a experiência de uso; os dados e os resultados de busca demonstrativos não comprovam uma transferência real.
