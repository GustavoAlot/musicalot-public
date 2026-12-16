# Capturas para o portfólio

As capturas devem mostrar a interface real com dados fictícios, sem e-mails, tokens, nomes de contas ou playlists pessoais. O servidor de demonstração usa os mesmos HTML, CSS e módulos da interface; apenas as respostas de dados são simuladas. Ele não usa banco, credenciais nem serviços externos e não executa transferências.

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

Capture a área útil da página, sem barras do navegador ou do sistema. Use uma janela de 1440 px de largura no computador e 390 px no celular, com escala de 100%. Aguarde o carregamento completo e confira se não há avisos ou diálogos inesperados.

Priorize estas vistas:

1. Tela inicial pública com o cartão de entrada.
2. Área de transferência com o início do histórico.
3. Revisão com indicadores, filtros e uma escolha de versão aberta.
4. Área de transferência no celular.

Salve os arquivos aprovados em `assets/showcase/`, com nomes descritivos e versões PNG para exportação. As imagens só devem entrar no README depois de capturadas e conferidas visualmente. Identifique-as como demonstração com dados fictícios no texto e nas descrições alternativas.

Este guia prepara os cenários; a presença dele não significa que as capturas já tenham sido produzidas.
