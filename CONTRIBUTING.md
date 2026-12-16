# Contribuir com o Musicalot

Use Python 3.11+ para a aplicação e Node 24 para os testes da interface. A execução validada está descrita em `docs/VALIDATION.md`.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[production,dev]"
npm.cmd ci --ignore-scripts
```

## Branches e commits

Parta da `main` atualizada e crie uma branch por funcionalidade ou correção:

A `main` é a referência atual para todos os ambientes. As branches de trabalho são temporárias; local e produção são selecionados pelo ambiente, não por branches permanentes diferentes.

- `feat/descricao`: funcionalidade nova.
- `fix/descricao`: correção de comportamento existente.
- `docs/descricao`: documentação.
- `chore/descricao`: instalação, dependências ou manutenção.

Faça commits pequenos que expliquem uma mudança concreta. Exemplos: `feat(export): validate playlist completeness`, `fix(import): reconcile playlist conflicts`, `docs: explain Google quota recovery`. Evite misturar mudanças independentes no mesmo commit.

No VS Code, confira o diff em **Controle do Código-Fonte**, selecione apenas os arquivos daquela etapa e faça o commit. Confira o autor Git configurado no repositório antes de começar. Configurações de nome/e-mail são da pessoa que contribui; este projeto não altera a identidade Git de quem o clona.

## Validação

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m pip check
npm.cmd test
git diff --check
```

Os testes automatizados usam respostas controladas e não modificam contas reais. Um teste real de exportação e busca precisa de uma playlist pública e de uma exportação prévia; consulte o [guia local](docs/USAGE.md#verificação). Criação e adição em uma conta Google exigem confirmação explícita do dono da conta.

## Arquivos locais

Não versione configurações OAuth, tokens, `.env`, dados, exportações, bancos ou ambientes virtuais. Os caminhos de execução estão no `.gitignore`; revise arquivos novos e não use `git add -f` para incluí-los. Exemplos e testes devem usar dados fictícios e não conter credenciais reais.

A licença de distribuição será definida pelo autor posteriormente.
