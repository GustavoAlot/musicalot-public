# Beta público gratuito

O código mais atual fica na `main`, para os dois ambientes. O mesmo comando, `musicalot serve`, seleciona o modo por `MUSICALOT_ENV`: `local` é o padrão e `production` inicia o site público. Docker e Render já definem `production`; quem roda localmente não precisa definir a variável. O atalho `musicalot production` continua aceito. No site, cada pessoa entra com Google; o servidor separa contas, tokens, arquivos e tarefas.

O deploy preparado combina **Render Free** e **Supabase Free**. Comece sem contratar planos, discos, IPv4 dedicado ou complementos pagos. O endereço `https://NOME.onrender.com` fornecido pelo Render dispensa comprar um domínio. Os planos gratuitos podem suspender serviços, limitar tráfego ou mudar suas condições; isto é um beta, sem disponibilidade contínua garantida. [Render](https://render.com/docs/free), [Supabase](https://supabase.com/pricing).

## 1. Criar o banco

1. Crie uma conta no Supabase e um projeto no plano **Free**, de preferência em uma região próxima à Virginia, onde está configurado o aplicativo.
2. Guarde a senha do banco em um gerenciador de senhas.
3. Em **Connect**, copie a URI do **Session pooler**, porta **5432**. A conexão usa TLS com verificação do certificado. O Session pooler oferece acesso IPv4 sem contratar o complemento de IPv4 dedicado. Não use **Transaction mode**, porta 6543: a coordenação do worker exige uma sessão persistente. [Conexões Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres).
4. A URI será o segredo `MUSICALOT_DATABASE_URL` no Render. A senha precisa estar codificada corretamente na URI, conforme o painel do provedor.
5. Em **Database Settings → SSL Configuration → Download certificate**, baixe a CA pública do Supabase. Cole o conteúdo completo, de `-----BEGIN CERTIFICATE-----` até `-----END CERTIFICATE-----`, na variável `MUSICALOT_DATABASE_CA_CERT` do Render. O pooler usa uma CA própria; os certificados do sistema não são suficientes. Não desative a verificação SSL. O aplicativo usa essa CA no pool e na conexão de coordenação, mantendo `verify-full`.

O aplicativo cria o schema privado `musicalot`. Não usa a API pública de dados do Supabase nem envia a senha do banco ao navegador. Registros e arquivos comprimidos ficam no PostgreSQL; o disco do contêiner é apenas cache recuperável. Tokens são criptografados com uma chave que fica fora do banco.

O Free oferece 500 MB de banco e tem limites de transferência; pode pausar por inatividade. Monitore o consumo e suspenda novas operações se atingir a capacidade. O projeto não cria complementos nem faz upgrade automático. Backups do banco e da chave de criptografia ficam sob responsabilidade de quem opera o serviço.

## 2. Criar o cliente Google Web

Use uma integração de produção administrada por você; não distribua suas credenciais aos usuários. O Google recomenda separar ambientes de desenvolvimento/teste e produção.

1. Habilite **YouTube Data API v3** no projeto Google.
2. Configure nome, e-mail de suporte e contato do responsável no Google Auth Platform.
3. Crie um cliente **Aplicativo da Web**. Guarde seu ID e segredo nos campos do Render indicados abaixo.
4. Depois que o Render informar o endereço do site, cadastre **exatamente** `https://NOME.onrender.com/api/auth/callback` nos URIs de redirecionamento desse cliente.
5. Informe a página inicial, `https://NOME.onrender.com/privacy` e `https://NOME.onrender.com/terms` nas configurações públicas do aplicativo.

O login pede `openid` para identificar a conta e a permissão YouTube necessária para criar e preencher playlists. O aplicativo não solicita e-mail ou perfil Google adicionais. A área de trabalho também é vinculada ao canal YouTube para que uma troca de canal não reaproveite operações de outro destino.

**Para liberar o uso a qualquer conta Google, conclua o processo de publicação/verificação exigido pelo Google.** Enquanto estiver em modo de teste, cadastre os usuários de teste. Apenas colocar o servidor no ar não elimina essa etapa. Podem ser necessários verificação de domínio, justificativa de escopos e demonstração em vídeo. O site aceita o valor da meta tag Search Console em `MUSICALOT_GOOGLE_SITE_VERIFICATION`. [Verificação de escopos](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification).

Confira as páginas de privacidade e condições no site e o e-mail de contato antes de solicitar a verificação. Não considere o texto uma aprovação automática das plataformas.

## 3. Gerar a chave e configurar o Render

Gere uma chave uma única vez em um terminal privado:

```powershell
python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Guarde a chave como segredo. Preserve-a em reinícios e novos deploys: trocá-la sem migrar os dados impede descriptografar os tokens existentes. Não publique a chave em commits, capturas de tela ou conversas.

No Render, crie um **Blueprint** a partir do repositório e da branch `main`, usando `render.yaml`. Autorize somente o repositório necessário no GitHub. O arquivo solicita um único Web Service no plano **Free**, sem banco pago ou disco persistente, com `MUSICALOT_ENV=production`.

Preencha os segredos solicitados:

| Variável | Valor |
|---|---|
| `MUSICALOT_DATABASE_URL` | URI privada do Session pooler Supabase |
| `MUSICALOT_DATABASE_CA_CERT` | Conteúdo PEM completo do certificado público baixado no painel Supabase |
| `MUSICALOT_ENCRYPTION_KEY` | Chave gerada e guardada por você |
| `MUSICALOT_GOOGLE_CLIENT_ID` | ID do cliente Google Web |
| `MUSICALOT_GOOGLE_CLIENT_SECRET` | Segredo do cliente Google Web |
| `MUSICALOT_CONTACT_EMAIL` | Seu endereço real de suporte/privacidade |

O endereço público é obtido de `RENDER_EXTERNAL_URL`. Para outro domínio, configure `MUSICALOT_PUBLIC_URL` com a origem HTTPS e atualize o callback e as páginas no Google. O servidor nunca monta o callback usando um Host enviado pelo usuário.

O auto-deploy está desativado. Confira o plano Free antes de confirmar a criação; não aceite conversão para plano pago para completar este guia. O deploy real exige entrar nas suas contas Render/Supabase e preencher os segredos pelos painéis, sem enviá-los ao GitHub.

## 4. Validar o ambiente

- `/healthz`: processo responde.
- `/readyz`: banco e coordenação do worker estão disponíveis.
- `/`: mostra login Google, privacidade e condições.
- Teste com duas contas e confirme que uma não vê o histórico da outra.
- Importe uma amostra pequena e confirme uma criação apenas quando quiser modificar a conta real.
- Faça um novo deploy e confira a retomada e os downloads. Uma operação interrompida aparece pausada e exige retomada manual, com reconciliação da playlist.
- Confira **Sair** e **Excluir meus dados**. Sair preserva o histórico; excluir revoga o acesso e apaga arquivos, tarefas e tokens. Playlists já criadas permanecem no YouTube. Um marcador sem tokens/arquivos impede que requisições atrasadas recriem os dados apagados.

Use uma instância e um worker. Uma trava PostgreSQL impede iniciar outro processo público concorrente. A fila é limitada e executa uma operação por vez; ela não requer contratar um worker separado. Nenhum job de adição é reiniciado automaticamente após cair a conexão ou reiniciar o servidor.

## Limites do beta

A cota padrão do Google permite aproximadamente **200 adições por dia para o site inteiro**, não por conta. Cada inserção custa 50 unidades, a criação custa 50 e leituras também consomem cota. Uma transferência grande pode exigir vários dias. Aumentar essa capacidade depende do Google; trocar contas não aumenta a cota do projeto. [Cota oficial](https://developers.google.com/youtube/data/determine_quota_cost).

Para conter o uso dos recursos gratuitos, o modo público aceita arquivos de até 10 MB, playlists de até 2.000 faixas, até 10 tarefas no histórico por área de trabalho e uma operação ativa por usuário. Há controles de frequência e capacidade de fila. Esses limites não são aplicados ao comando local `serve`. A tela evita baixar a lista novamente quando as correspondências não mudam e pausa o polling em abas ocultas.

Render Free pode dormir após 15 minutos sem tráfego e perder o disco local; o estado durável é recuperado do Supabase. O banco Free pode pausar após inatividade e tem limites de tamanho/tráfego. Não há custo contratado por estes arquivos, mas não há promessa de hospedagem gratuita ilimitada ou permanente.

## Docker e testes

Para outro ambiente com Docker, copie `.env.production.example` para `.env.production`, preencha os segredos e execute `docker compose up --build`. O serviço fica ligado a `127.0.0.1:10000`; coloque um proxy HTTPS na frente e cadastre sua origem em `MUSICALOT_PUBLIC_URL`. O `.env.production` é ignorado pelo Git. O comando Python não lê `.env` sozinho; Docker Compose ou a hospedagem injeta as variáveis.

Instalação de desenvolvimento com os módulos públicos:

```powershell
.\.venv\Scripts\python -m pip install -e ".[production,dev]"
.\.venv\Scripts\python -m pytest -q
npm.cmd test
```

Os testes públicos usam Google simulado e armazenamento SQLite por padrão. O contrato também pode rodar com PostgreSQL real: `MUSICALOT_TEST_DATABASE_URL` deve apontar apenas para `localhost`/`127.0.0.1`, um banco exclusivo `musicalot_test_*` e TLS com `PGSSLROOTCERT`. Esses testes recriam o schema somente nesse banco de teste. Nunca informe o banco de produção.

Nesta revisão, PostgreSQL 18.7 local com TLS verificado executou os testes de persistência e login. Docker não está instalado no ambiente de desenvolvimento utilizado; a imagem e o deploy Render/Supabase ainda precisam ser executados e validados no ambiente hospedado.
