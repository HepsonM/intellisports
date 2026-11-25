# Fase 1 — Base

Concluída em 21/11/2026.

## Como rodar

```powershell
# Uma vez: copiar .env.example para .env e preencher (o .env local já foi gerado com segredos aleatórios).
docker compose --profile dev up -d --build
# Painel: http://127.0.0.1:3100   API (direto): http://127.0.0.1:18100/api/health
```

No primeiro acesso, o painel pede para criar a conta. O cadastro exige a declaração de 18+ e fecha depois da
primeira conta.

Testes:

```powershell
cd backend; uv run pytest -q; uv run ruff check .; uv run mypy
cd frontend; npm run lint; npx tsc --noEmit; npm run build
```

## O que foi entregue

| Área | Conteúdo |
|---|---|
| Infra | `compose.yaml` (`name: intellisports`, perfis dev/prod, TimescaleDB pg17, Redis, limites de CPU/memória). Portas só em 127.0.0.1: painel 3100, API 18100, Postgres 15433, Redis 16380 |
| Modo papel | `BETTING_MODE` aceita só `paper` (comparação exata); qualquer outro valor derruba a configuração com `RealBettingForbiddenError` |
| Tetos de risco | `risk_limits.py`: 1% por aposta, 1/4 de Kelly, perda diária 3%, queda 15%, 1 aposta por mercado/jogo, exposição por rodada 5%, odds 1,40–5,00. `UserRiskLimits` só aceita valores dentro dos tetos |
| Autenticação | Argon2, JWT de 15 min, refresh opaco rotativo em cookie httpOnly `is_refresh` (reuso de token antigo derruba todas as sessões), 2FA TOTP sem reuso de código, 5 falhas em 15 min → 429 |
| Cofre | Fernet com chave mestra no `.env`; API e logs só mostram `****a1b2`. Provedores: football-data.org, The Odds API, OddsPapi (teste só na Fase 2) e API do Claude. Nenhuma casa de apostas |
| Jogo responsável | Aviso fixo em todas as telas, 18+ no cadastro, página de ajuda (UBS, CAPS, Disque 136, CVV 188, SAMU 192), pausa voluntária que só pode ser criada ou estendida |
| Painel | Tema escuro/claro, modo daltonismo, verde-gramado provisório, glossário com 38 termos (tooltip + página), `ChartGuide`, estados de carregamento/vazio/erro |
| Onboarding | 9 passos com progresso salvo. Prontos: conceitos com mini-quiz, por que a maioria perde, a lei (MP 1.394), banca e calculadora de Kelly fracionado, fontes de dados, chave do Claude |
| Qualidade | 99 testes no backend, ruff, mypy estrito nas partes críticas, pre-commit com gitleaks, CI no GitHub Actions |

## Testes das partes críticas

- `test_paper_mode.py`: só `paper` passa; `real`, `live`, `PAPER`, `paper ` com espaço, vazio etc. falham.
- `test_risk_limits.py`: tetos iguais às regras; afrouxar qualquer limite falha; apertar é aceito.
- `test_auth.py`: 18+ obrigatório, cadastro fechado, bloqueio por tentativas, rotação e reuso do refresh, 2FA.
- `test_security.py`: Argon2, JWT (expiração, segredo errado), TOTP sem reuso, cofre sem vazar a chave.
- `test_connections.py`: segredo nunca volta pela API nem vai para o banco ou os logs em texto puro; testes de
  conexão com respostas simuladas (sem rede).
- `test_responsible.py`: pausa não encurta, não cancela, tem limites.
- `test_config_and_logging.py`: a web não sobe sem segredos; logs JSON só com campos permitidos.

## Ocorrência durante a fase

Já existia nesta máquina um projeto Compose anterior chamado `intellisports` (setembro de 2026), com os containers
`api`, `collector` e `web` parados e o volume `intellisports_pgdata` (PostgreSQL 16, 2,3 GB).

- O primeiro `docker compose up` substituiu o container antigo `intellisports-db-1`. Containers não guardam dados.
- O PostgreSQL 17 recusou abrir o volume antigo e não gravou nele. O volume foi conferido depois: continua intacto.
- O banco novo usa o volume `intellisports_sportsdb`.
- Os containers antigos `intellisports-api-1` e `intellisports-web-1` têm os mesmos nomes dos serviços do perfil
  `prod`. Subir o perfil `prod` substituiria esses containers parados (os dados do volume antigo continuariam
  intactos).
- 21/11/2026: com autorização do usuário, o volume `intellisports_pgdata` foi apagado.
