# Publicar uma versão local

Quem clona este projeto configura seu próprio cliente Google e executa o Musicalot em `127.0.0.1`. Compartilhar o código não habilita um serviço Web de múltiplos usuários.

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
