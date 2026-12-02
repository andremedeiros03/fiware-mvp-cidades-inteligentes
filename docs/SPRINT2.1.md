# Sprint 2.1 — Segurança e conformidade acadêmica

Natal Smart Traffic — UFRN / Instituto Metrópole Digital

## Objetivo e escopo

Integrar identidade e autorização à API, proteger a infraestrutura de demonstração local e atualizar a visualização histórica para os cinco corredores da Sprint 1. O projeto utiliza tráfego sintético; não representa trânsito em tempo real nem controla semáforos físicos.

## Implementação

- Keyrock e MySQL em `docker-compose.keyrock.yml`, com porta 3005 restrita ao localhost e banco sem porta publicada.
- Aplicação OAuth 2.0 Natal Smart Traffic, fluxo Authorization Code, papéis `citizen` e `traffic_manager`, respectivamente com 10 e 11 permissões. Somente o gestor pode acessar `GET /admin/diagnostics`.
- FastAPI como ponto de aplicação das decisões (PEP), consultando o Keyrock (PDP). Sessão local em memória, cookie HttpOnly/SameSite=Lax, state OAuth, proteção CSRF para requisições autenticadas por cookie, suporte a Bearer e revogação no logout. Os endpoints funcionais exigem autenticação e autorização; `/health` continua público.
- Onze mapeamentos de portas da infraestrutura principal restritos a `127.0.0.1`.
- Mosquitto com autenticação obrigatória e ACL: `iot_agent` opera tópicos JSON; `simulador` publica em `/json/chave-trafego/+/attrs`. Os dois simuladores recebem credenciais via ambiente e aguardam a confirmação MQTT de conexão. Arquivos de configuração em `mosquitto/`; credenciais e hashes fora do Git. O script de inicialização copia os arquivos para um diretório com permissões restritas antes de iniciar o broker.
- Grafana com senha administrativa alterada, acesso anônimo desativado e credencial de inicialização fora do código. Dashboard provisionado `grafana/dashboards/salgado-filho.json` (UID mantido: `salgado-filho`), com dados dos 15 sensores e cinco corredores via Draco/PostgreSQL. Nove consultas validadas pela API do Grafana; período padrão de 27/11/2026 a 03/12/2026, horário de Fortaleza.

## Evidências e resultados

| Validação | Resultado observado |
| --- | --- |
| OAuth diretamente no Keyrock | 22/22 decisões de autorização corretas; identidades e aplicação conferidas; revogação HTTP 200 |
| MQTT | 6/6 testes de conexão e bloqueio de publicação fora da ACL |
| Grafana | anônimo 401, senha padrão 401, nova senha 200 |
| Consultas dos nove painéis | 9/9, incluindo 6.048 observações por corredor e 30.240 no período |
| Testes Python | 114 aprovados em 4,50 s (97 anteriores + 17 novos) |
| Contagens totais antes e após restringir portas | CrateDB: 32.305; PostgreSQL: 32.310, sem redução |
| Semana sintética de referência | CrateDB: 30.237; PostgreSQL: 30.240, diferença preexistente de três amostras |

As contagens totais e as contagens da semana são distintas: os registros adicionais estão fora do período de referência. Os testes de conexão e ACL não comprovam por si só a persistência de novas medições.

## Matriz de acesso

| Método e recurso | Cidadão | Gestor |
| --- | --- | --- |
| GET /traffic/current | Permit | Permit |
| GET /traffic/history | Permit | Permit |
| GET /analytics/current | Permit | Permit |
| GET /analytics/history | Permit | Permit |
| GET /analytics/hourly | Permit | Permit |
| GET /analytics/daily | Permit | Permit |
| GET /analytics/best-period | Permit | Permit |
| GET /analytics/weekday-weekend | Permit | Permit |
| POST /routes/compare | Permit | Permit |
| POST /agent/chat | Permit | Permit |
| GET /admin/diagnostics | Deny | Permit |

O Keyrock retorna a decisão de autorização. O FastAPI aplica HTTP 401 para falta de autenticação e HTTP 403 para ausência de permissão, de acordo com os testes automatizados. A indisponibilidade do Keyrock não deve liberar o acesso.

## Executar no ambiente local existente (PowerShell)

Preserve os volumes Docker, o grafo e o inventário geográfico originais. Não repita a simulação da semana de referência. Os arquivos abaixo são locais, ignorados pelo Git e necessários ao ambiente; não compartilhe seus conteúdos:

- `.env.keyrock`: `KEYROCK_DB_ROOT_PASSWORD`, `KEYROCK_DB_PASSWORD`, `KEYROCK_ADMIN_PASSWORD`, `KEYROCK_SESSION_SECRET`, `KEYROCK_ENCRYPTION_KEY`.
- `.env.mqtt-iot`: `IOTA_MQTT_USERNAME=iot_agent`, `IOTA_MQTT_PASSWORD`.
- `.env.mqtt-simulator`: `MQTT_USERNAME=simulador`, `MQTT_PASSWORD`.
- `.env.mqtt-passwd`: hashes Mosquitto correspondentes às duas contas, gerados com `mosquitto_passwd -U`; não é um arquivo de variáveis de ambiente do Compose.
- `.env.grafana`: `GF_SECURITY_ADMIN_PASSWORD` (senha de inicialização; a senha de um volume existente é alterada na interface do Grafana).

Em uma instalação nova, gere segredos aleatórios distintos para todos os campos de senha/chave e os hashes MQTT correspondentes antes de iniciar os serviços. Não reutilize credenciais públicas. A instalação vazia requer provisionamento de entidades, importação/geração do inventário e simulação conforme `SPRINT1.md`; o dashboard contém IDs do inventário utilizado no experimento e deve ser regenerado se o inventário mudar. No Keyrock, registre a aplicação com URL `http://localhost:5173`, callback `http://localhost:8000/auth/callback`, Authorization Code e os papéis/permissões acima; crie e autorize os usuários de teste sem privilégios administrativos globais. Obtenha o Client ID e Client Secret da aplicação criada. O ambiente já existente não precisa repetir esses passos.

```powershell
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml up -d
docker compose up -d
$env:KEYROCK_URL = 'http://localhost:3005'; $env:KEYROCK_REDIRECT_URI = 'http://localhost:8000/auth/callback'
$env:KEYROCK_CLIENT_ID = Read-Host 'Client ID da aplicacao Keyrock'
$env:KEYROCK_CLIENT_SECRET = [System.Net.NetworkCredential]::new('', (Read-Host 'Client Secret' -AsSecureString)).Password
python -m pytest -q tests/
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Configure também o provedor LLM conforme `SPRINT2.md` na sessão do servidor. Utilize `localhost` no navegador para manter o mesmo host do callback e do cookie. Endpoints: `/auth/login`, `/auth/callback`, `/auth/me`, `POST /auth/logout`, `/admin/diagnostics`. Para POST autenticado por cookie, envie o `csrf_token` retornado por `/auth/me` no cabeçalho `X-CSRF-Token`. Não guarde tokens OAuth no localStorage. A sessão local é perdida ao reiniciar o backend.

Para executar o simulador Python no host, carregue as variáveis a partir de `.env.mqtt-simulator`, sem exibi-las:

```powershell
Get-Content .env.mqtt-simulator | ForEach-Object { $k,$v = $_ -split '=',2; [Environment]::SetEnvironmentVariable($k,$v,'Process') }
```

Não publique novas medições sobre a semana de referência. O simulador legado em Docker deve ser reconstruído antes do uso após as alterações de código.

## Conformidade com a terceira unidade

| Requisito | Solução |
| --- | --- |
| Context Broker | Orion-LD |
| Histórico | QuantumLeap/CrateDB e Draco/PostgreSQL |
| Identidade e segurança | Keyrock + FastAPI |
| Visualização | Grafana |
| Componente de integração com LLM | Serviço personalizado com Gemini/Groq e ferramentas de análise histórica e roteamento |
| Três modelos distintos | RoadSegment, Device e TrafficFlowObserved |

O componente LLM atende funcionalmente à integração solicitada; sua aceitação como GE do trabalho deve ser confirmada com a professora. Alert é opcional, fora do escopo desta entrega.

## Limitações e pendências transferidas para a Sprint 3

- Confirmar a renderização do novo dashboard no Grafana: o arquivo foi salvo e as nove consultas passaram, mas a atualização automática ainda não havia sido confirmada no retorno do script.
- Validar no navegador o fluxo OAuth completo pelo FastAPI (cidadão e gestor), incluindo logout e acesso administrativo, durante a integração do frontend. O teste real direto ao Keyrock e os testes automatizados da API já passaram.
- Validar a ingestão autenticada ponta a ponta com dados de teste isolados, sem alterar a semana histórica de referência.
- Ambiente acadêmico local, sem TLS; PostgreSQL ainda usa credencial padrão, CrateDB sem autenticação e serviços acessíveis por processos locais. Não constitui configuração de produção. Rotação das credenciais dos bancos, separação adicional de privilégios, isolamento de rede, HTTPS e sessões compartilhadas ficam como trabalho futuro.
- O diretório `alertas/` não integra o fechamento desta sprint até que seu conteúdo seja revisado.

## Próxima sprint — Frontend

React, TypeScript e Vite; layout responsivo; sessão Keyrock/FastAPI; mapa Leaflet/OpenStreetMap; dashboard histórico e atual (último snapshot sintético); comparação de rotas; assistente Gemini/Groq; integração e demonstração final. Priorizar autenticação e consumo da API já existente antes de novas funcionalidades.
