# FiniFácil

Sistema **privado e open source** de finanças pessoais, feito para rodar na sua
própria VPS: você vê quanto tem, para onde o dinheiro vai e — o principal —
**o que acontece nos próximos meses se gastar demais hoje**.

Interface para computador, em português e R$, com barra lateral, cartões e
ícones em SVG. Sem dependências: só Python 3 (biblioteca padrão) e SQLite.


## Funcionalidades

- **Visão geral** — saldo atual, saldo projetado no fim do mês, receitas e
  despesas previstas, gráfico de evolução e despesas por categoria.
- **Lançamentos** — receitas e despesas com categoria, data, recorrência
  semanal/mensal/anual e lançamentos futuros. Busca e filtros.
- **Previsão** — projeção mês a mês e simulador **"e se eu gastar demais"**:
  informe um gasto extra neste mês (e/ou todo mês) e veja o impacto no saldo
  de cada mês seguinte, quando o saldo fica negativo ou o orçamento estoura e
  quanto economizar por mês para se recuperar.
- **Saldo dia a dia** — grade estilo planilha, com os meses lado a lado:
  saldo projetado de cada dia, fins de semana destacados, saldo negativo em
  vermelho e os lançamentos de cada dia ao clicar. O simulador reflete na grade.

  
- **Importar** — suba planilha de lançamentos (**CSV, TSV ou Excel .xlsx**) ou
  extrato da conta bancária (**OFX, QIF ou CSV**), vários arquivos de uma vez,
  ou cole o texto. O sistema detecta as colunas, sugere categorias, marca
  duplicados e mostra uma prévia editável — só grava após a sua confirmação,
  com resumo e opção de desfazer. Extrato em PDF não é lido: baixe do banco
  em OFX ou CSV.

  
- **Comparar anos** — ano contra ano anterior por mês e por categoria, em R$ e
  %, incluindo o mesmo mês do ano passado.
- **Orçamento** — orçamento mensal e limites por categoria, com barras de uso.
- **Metas** — objetivos com valor alvo, aportes e prazo.
- **Relatórios para baixar** — CSV de lançamentos (com período), mensal, anual
  e por categoria, além de relatório para imprimir/salvar em PDF.
- **Privado por padrão** — login com **e-mail e senha**, senha com hash
  PBKDF2, sessão em cookie `httpOnly` e limite de tentativas. Tem
  **"Esqueci minha senha"**: link de redefinição com validade de 1 hora e uso
  único, enviado por e-mail via SMTP (configurável) — sem SMTP, o link fica
  registrado no log do servidor para o dono da VPS. Começa vazio; os exemplos
  são marcados e removíveis.

  
## Instalação na VPS (Docker)

Você precisa de uma VPS pequena (1 GB de RAM basta) e um domínio ou subdomínio
apontando para ela, ex.: `finifacil.seudominio.com.br`.

```bash
# 1. Instale o Docker (Ubuntu/Debian)
curl -fsSL https://get.docker.com | sh

# 2. Baixe o projeto
git clone https://github.com/eudanfk/finifacil-.git
cd finifacil

# 3. Configure e-mail e senha inicial (é o seu login)
cp .env.example .env
nano .env        # defina ADMIN_EMAIL e uma senha forte, só sua

# 4. Suba o sistema (escuta só em 127.0.0.1:8080)
docker compose up -d --build
```

### HTTPS com Caddy (recomendado)

```bash
# instale o Caddy: https://caddyserver.com/docs/install
cp Caddyfile.example /etc/caddy/Caddyfile
nano /etc/caddy/Caddyfile   # troque pelo seu domínio
systemctl reload caddy
```

O Caddy obtém o certificado HTTPS sozinho. Depois é só abrir
`https://finifacil.seudominio.com.br` e entrar com o e-mail e a senha do `.env`.

> A senha do `.env` só é usada na primeira subida, para criar a conta.
> Depois de entrar, apague a linha `ADMIN_PASSWORD` do `.env`.
>
> Vem de uma versão antiga, com `ADMIN_USER`? Defina `ADMIN_EMAIL` no `.env`
> e suba de novo: a conta antiga é migrada para esse e-mail, com a mesma senha.

### Sem Docker

```bash
ADMIN_EMAIL=voce@exemplo.com ADMIN_PASSWORD='sua-senha-forte' python3 server.py
# abre em http://localhost:8080 (coloque um proxy HTTPS na frente para uso real)
```

## Esqueci minha senha

Na tela de login, clique em **"Esqueci minha senha"**, informe o e-mail da
conta e você recebe um link para criar uma nova senha. O link vale por
**1 hora**, funciona **uma única vez** e, ao redefinir, todas as sessões
abertas são encerradas. A resposta da tela é sempre a mesma, exista a conta
ou não, para não revelar e-mails cadastrados.

Para o e-mail sair de verdade, configure no `.env`:

```bash
APP_URL=https://finifacil.seudominio.com.br   # endereço público, monta o link
SMTP_HOST=smtp.seuprovedor.com.br
SMTP_PORT=587                                  # 587 = STARTTLS, 465 = SSL
SMTP_USER=voce@exemplo.com
SMTP_PASSWORD=sua-senha-de-app
SMTP_FROM=voce@exemplo.com                     # opcional; padrão: SMTP_USER
```

Sem SMTP configurado, nenhum e-mail é enviado — o link de redefinição é
registrado no log do servidor, para o dono da VPS recuperar o acesso:

```bash
docker compose logs finifacil | grep "Recuperação de senha"
```

## Backup e atualização

Os dados ficam num único arquivo SQLite dentro do volume Docker:

```bash
# backup
docker compose cp finifacil:/data/financas.db ./backup-$(date +%F).db

# restaurar (com o sistema parado)
docker compose down
docker compose run --rm -v "$PWD:/backup" finifacil cp /backup/backup-AAAA-MM-DD.db /data/financas.db
docker compose up -d

# atualizar para a versão mais nova
git pull && docker compose up -d --build
```

## Segurança

- Use uma senha forte e única; login e recuperação de senha têm limite de
  tentativas por IP, e o token de redefinição é guardado com hash no banco.
- Mantenha `COOKIE_SECURE=1` atrás de HTTPS (padrão no `docker-compose.yml`).
- O app escuta só em `127.0.0.1` — quem expõe para a internet é o Caddy/Nginx.
- Firewall da VPS: libere só 22 (SSH), 80 e 443.
- Nunca publique seu `.env` nem o arquivo do banco — o `.gitignore` já os exclui.
- Faça backup do banco regularmente (acima).

## Estrutura

```
server.py            # servidor + API (Python stdlib, sem dependências)
public/              # interface (HTML, CSS e JS, ícones SVG inline)
Dockerfile           # imagem do app
docker-compose.yml   # sobe o app em 127.0.0.1:8080 com volume de dados
Caddyfile.example    # exemplo de HTTPS com Caddy
.env.example         # modelo de configuração (sem segredos)
```

## Licença

Este é um projeto **open source**, licenciado sob a [licença MIT](LICENSE):
você pode usar, copiar, **alterar, distribuir e revender/comercializar** o
software sem problemas, desde que mantenha o aviso de direitos autorais:

> Copyright (c) 2026 Danilo (eudanfk)

Ou seja: pode fazer o que quiser com o código — só não apague os créditos do
autor original. O software é fornecido "como está", sem garantias.
