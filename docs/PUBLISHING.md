# Publicação do código e revisão de credenciais

## Repositório público independente

O código para clonagem está em [GustavoAlot/musicalot-public](https://github.com/GustavoAlot/musicalot-public). Ele foi preparado com uma clonagem independente e apenas a linha de commits da aplicação atual, incluindo a documentação. Não é um fork do repositório privado do protótipo. O commit antigo com tokens não faz parte dos objetos transferidos.

Os registros de auditoria abaixo se referem ao repositório privado de origem, antes desta separação. A recomendação de revogar as autorizações antigas continua válida para aquele protótipo; ela não indica que os tokens estejam neste repositório público. O repositório de origem deve permanecer privado.

## Revisão de 15/12/2026

Foi feita uma clonagem nova do remoto, incluindo todas as referências anunciadas pelo GitHub, com `main` em `34e8800`. Nas 13 branches, 13 commits e 115 objetos de conteúdo/commit analisados naquele momento, não foram encontrados os nove valores privados locais usados na comparação, padrões de tokens reais ou diretórios de dados/credenciais. Cinco alertas de URLs PostgreSQL foram revisados: eram placeholders dos exemplos e senhas fictícias dos testes.

Também foram consultados os metadados do repositório: não havia pull requests, issues, releases, execuções de Actions, artefatos ou forks. Essa revisão cobre o conteúdo disponível naquele momento e não é uma garantia de ausência de qualquer segredo desconhecido.

**O repositório privado de origem não deve ser tornado público:** o commit do protótipo não vem na clonagem atual, mas ainda respondeu à consulta direta por SHA no GitHub de origem. Ele continha tokens de acesso e renovação de Google e Spotify. A revogação não foi confirmada pelo responsável. Remover o arquivo, reescrever a branch ou publicar um repositório independente não invalida esses tokens.

### Revogar as autorizações antigas

1. No Google, abra [conexões com terceiros](https://myaccount.google.com/connections), identifique a integração usada pelo protótipo e remova seu acesso. Se for a mesma integração da instalação atual, será necessário reconectar o Musicalot depois. Apenas sair da conta no aplicativo não confirma a revogação no Google.
2. No Spotify, abra [aplicativos autorizados](https://www.spotify.com/account/apps/) e remova o acesso da integração antiga. A versão atual busca playlists públicas sem OAuth do Spotify.
3. Se algum segredo de cliente ou outra chave também tiver sido compartilhado fora do histórico revisado, substitua-o no provedor e atualize a configuração privada correspondente. Nunca cole tokens em issues, commits ou na documentação.
4. Confira novamente a consulta ao commit antigo e, se necessário, solicite ao [GitHub Support](https://support.github.com/) a remoção de referências ou visualizações retidas. A limpeza no GitHub não substitui a revogação no provedor. Veja [remoção de dados sensíveis](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

Não publique os relatórios locais de auditoria: eles ficam em `data/`, que é ignorado pelo Git. Os arquivos privados e o backup do protótipo também permanecem somente na instalação local.

## Instalação independente

Quem clona este projeto configura seu próprio cliente Google e executa o Musicalot em `127.0.0.1`, conforme o [guia local](USAGE.md). Compartilhar o código não provisiona uma hospedagem de múltiplos usuários.

A `main` contém a versão atual para uso local e para o beta público. O ambiente é escolhido por `MUSICALOT_ENV`, conforme `PRODUCTION.md`. Publicar o código no GitHub não cria automaticamente contas de hospedagem nem conclui a verificação OAuth.

## Conteúdo da distribuição

Inclua `src/`, `tests/`, `scripts/`, `docs/`, `README.md`, `CONTRIBUTING.md`, `.gitignore`, `pyproject.toml`, `requirements-lock.txt`, `package.json` e `package-lock.json`. O código distribuído contém apenas a aplicação atual, sem os diretórios do protótipo anterior.

Credenciais, tokens, `.env`, bancos, `data/`, `exports/`, `secrets/`, ambientes virtuais, builds e dependências locais ficam fora do Git. O programa não carrega `.env` automaticamente; a configuração normal usa o JSON importado na interface. Backups privados também não fazem parte da distribuição.

## Histórico e identidade

A base desta versão começa com um histórico limpo, sem depender dos commits do protótipo. Branches de funcionalidade partem dessa base, com commits separados para instalação, exportação, matching/OAuth, importação, interface e documentação. Consulte `CONTRIBUTING.md` para continuar esse padrão.

Antes de enviar, confira a autoria dos commits, o conteúdo das branches e os arquivos que serão publicados. O `.gitignore` protege arquivos novos, mas não remove credenciais já existentes em commits anteriores. Nunca mescle novamente um histórico que contenha segredos. Tokens anteriormente expostos precisam ser revogados nas plataformas, mesmo após sua remoção do histórico distribuído.

Ao substituir uma branch remota com histórico independente, revise o SHA remoto e use uma atualização com lease, após autorização de quem mantém o repositório. Isso reescreve o histórico da branch; cópias existentes precisam ser atualizadas de acordo. Evite `push --mirror`, que pode incluir refs não destinadas à publicação.

## Conferência

```powershell
.\.venv\Scripts\python -m pip install -e ".[web,dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m pip check
npm.cmd ci --ignore-scripts
npm.cmd test
git status --short
git diff --check
git log --format="%h %an <%ae> %s" main
```

Revise os arquivos novos, o diff selecionado e todos os commits das branches que serão enviados. `git diff --check` não é um scanner de credenciais. Uma instalação limpa deve abrir a interface sem conta conectada e permitir configurar um cliente próprio.

Os resultados e limites conhecidos estão em `VALIDATION.md`. A transferência integral ainda não foi concluída na validação real. A licença de distribuição será escolhida pelo autor posteriormente.
