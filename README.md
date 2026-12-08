# Natal Smart Traffic

Projeto acadêmico de **André Fernandes Medeiros**, **UFRN — Instituto Metrópole Digital**, apresentado ao professor Stefano. O projeto estuda como uma cidade pode integrar observações de tráfego, comparar rotas e explicar o que os dados permitem concluir quando a instrumentação cobre apenas parte da rede viária.

O protótipo usa uma malha viária de Natal/RN e telemetria sintética. O painel acompanha os corredores instrumentados, o histórico compara períodos, o roteador estima alternativas e o assistente executa consultas em linguagem natural. Os sensores e semáforos são virtuais, inclusive quando instalados no modelo em cruzamentos marcados no mapa.

## Funcionalidades

- Painel de velocidade, ocupação, intensidade, congestionamento e horário simulado da observação.
- Mapa com controle das camadas, filtros por bairro e corredor e distinção entre limite administrativo, área técnica e instrumentação.
- Comparação de menor distância, menor tempo de referência e menor tempo dinâmico. As vias sem observação usam os pesos de referência.
- Histórico com filtros por cenário, bairro e corredor, resultados por período e lacunas explícitas.
- Assistente Gemini ou Groq, com chamadas de ferramentas, indicação de fonte e horário, Markdown e cópia de respostas.
- Keyrock com perfis cidadão e gestor, além de diagnóstico exclusivo do gestor.
- Alertas opcionais para trechos do protótipo e seleção virtual de planos de semáforo. O detector usa ocupação, eventos persistidos no SQLite e o relacionamento do alerta com o trecho.

## Arquitetura e comunicação

```mermaid
flowchart LR
    Sim[Simulador] -->|MQTT com usuário e ACL| Broker[Mosquitto]
    Broker -->|MQTT JSON| IoT[IoT Agent JSON]
    IoT -->|HTTP NGSI-LD| Orion[Orion-LD]
    Orion -->|Notificação HTTP| Q[QuantumLeap]
    Orion -->|Notificação HTTP| D[Draco]
    Orion -.->|Notificação HTTP opcional| A[Alertas]
    A -.->|NGSI-LD Alert e Device| Orion
    Q --> C[(CrateDB)]
    D --> P[(PostgreSQL)]
    C --> API[FastAPI]
    Orion --> API
    C --> Grafana
    P --> Grafana
    API <--> |OAuth 2.0 e autorização| K[Keyrock]
    API <--> |Ferramentas e respostas| L[Gemini ou Groq]
    UI[React e Leaflet] -->|HTTP via proxy Vite| API
```

O backend usa OSMnx e NetworkX para os grafos direcionados. O frontend usa React, TypeScript, Tailwind, TanStack Query, Leaflet e Recharts. A API histórica consulta o CrateDB. O PostgreSQL mantém uma trilha independente de persistência e alimenta o Grafana.

### Entidades NGSI-LD

| Modelo | Atributos relevantes |
| --- | --- |
| `TrafficFlowObserved` | `dateObserved`, `averageVehicleSpeed`, `intensity`, `occupancy`, `congested`, `dataProvider` e `refRoadSegment`. O provedor separa piloto, expansão e ensaio de banca. |
| `RoadSegment` | Geometria, extensão, velocidade de referência e identificador de corredor. As extensões `osmEdge`, `referenceSpeed` e `corridorId` ligam o inventário à malha. |
| `Device` | Sensores e semáforos com localização, `simulated`, `refRoadSegment`, `refObservation` quando aplicável, `osmTaggedSignal`, `signalState`, `signalPlan` e `greenDuration`. |
| `Alert` | Episódios de congestionamento do módulo opcional, com `alertSource`, `dateIssued`, `validTo` e `subCategory`. |

As entidades usam o tenant `transito` e contextos Smart Data Models de transporte, dispositivos e alertas. [Contratos da API](docs/API.md) · [Payload MQTT e exemplos](docs/mqtt.md)

### Subscrições Orion-LD

| Subscrição | Gatilho e destino |
| --- | --- |
| `quantumleap-trafficflowobserved` | Atualizações do fluxo observado via HTTP para o QuantumLeap, que persiste no CrateDB. |
| `draco-trafficflowobserved` | Atualizações do fluxo observado via HTTP para o Draco/NiFi, que persiste no PostgreSQL. |
| `alertas-trafego` | Opcional. Alterações de `occupancy` e `dateObserved` notificam o detector, com referência ao trecho. |
| `planos-semaforicos` | Opcional. Eventos `Alert` notificam o controlador virtual. O controlador de planos existente atua nos dois trechos legados cadastrados no módulo. |

Os históricos são assíncronos. Um ACK MQTT confirma a publicação. A persistência completa exige conferir também a chave de observação nos dois bancos.

### Segurança e ferramentas do assistente

O Keyrock usa OAuth 2.0 Authorization Code, callback local e papéis `citizen` e `traffic_manager`. O FastAPI verifica a permissão por método e rota e restringe o diagnóstico ao gestor. Sessões de navegador usam cookies HttpOnly e proteção CSRF para operações autenticadas por cookie. O logout encerra a sessão e tenta a revogação dos tokens. O Mosquitto exige usuário e senha, com ACLs distintas para simulador e IoT Agent. Os serviços acadêmicos ficam restritos ao host local. [Configuração e matriz de permissões](docs/SPRINT2.1.md)

| Gatilho da pergunta | Ferramentas |
| --- | --- |
| Situação atual ou dados dos sensores | `analyze_current_traffic`, `get_current_traffic` |
| Rotas e tempos | `compare_routes`, com origem e destino |
| Período, horário ou comparação semanal | `analyze_historical_traffic`, `analyze_hourly_traffic`, `analyze_daily_traffic`, `find_best_travel_period`, `compare_weekday_weekend` |

O assistente utiliza os resultados das ferramentas. Se o Orion-LD estiver entre dois instantes após até três tentativas, a análise pode usar o último snapshot integral do CrateDB, com fonte histórica e horário declarados. O roteamento mantém a exigência de sincronização no Orion-LD. Chaves dos provedores são configuradas no backend. As perguntas e os resultados das ferramentas são enviados ao provedor selecionado.

## Cobertura geográfica

O piloto possui **5 corredores, 15 sensores, 10 semáforos virtuais, 2.687 nós e 6.127 arestas direcionadas**. A Zona Sul expandida possui **15 corredores, 75 sensores, 60 semáforos virtuais, 11.899 nós e 26.857 arestas direcionadas**.

A Zona Sul inclui Lagoa Nova, Candelária, Capim Macio, Neópolis, Nova Descoberta, Pitimbu e Ponta Negra. A área técnica preserva o piloto e inclui acessos adjacentes. Os cinco trechos instrumentados da Avenida Abel Cabral ficam em Nova Parnamirim. A parcela **0,6877%** é a razão entre a extensão instrumentada e a extensão direcionada do grafo. [Metodologia e inventário](docs/SPRINT4.md) · [OpenStreetMap — ODbL 1.0](https://www.openstreetmap.org/copyright) · [IBGE — Malha de Bairros do Censo 2022](https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_de_setores_censitarios__divisoes_intramunicipais/censo_2022/bairros/gpkg/UF/RN/)

## Instalação e execução no Windows

Pré-requisitos: Git, Python 3.13, Node.js, Docker Desktop com Compose e uma chave Gemini ou Groq para o assistente. Execute na raiz do repositório.

```powershell
python -m venv .venv-sprint1
.\.venv-sprint1\Scripts\python.exe -m pip install -r geodata/requirements.txt -r backend/requirements.txt
npm.cmd --prefix frontend ci
if (!(Test-Path geodata/output)) { Expand-Archive -LiteralPath geodata/inventarios-v0.4.0.zip -DestinationPath geodata/output }
```

O ZIP tem grafos e inventários congelados, configurações cartográficas e hashes. Ele permite reproduzir os IDs usados pelo código e pelo Grafana. Em uma instalação existente, preserve `geodata/output/`. O ZIP não contém bancos, credenciais ou registros de simulação. Para gerar novos recortes, veja a documentação das [Sprints 1](docs/SPRINT1.md) e [4](docs/SPRINT4.md).

**Em uma instalação nova**, copie os modelos conforme a tabela, somente quando os arquivos locais ainda não existirem. Substitua os valores ilustrativos por segredos locais distintos. Use a mesma senha PostgreSQL para os serviços que compartilham a instância.

| Modelo | Destino local |
| --- | --- |
| `.env.example` | `.env` |
| `.env.keyrock.example` | `.env.keyrock` |
| `.env.grafana.example` | `.env.grafana` |
| `.env.mqtt-iot.example` | `.env.mqtt-iot` |
| `.env.mqtt-simulator.example` | `.env.mqtt-simulator` |
| `.env.backend.example` | `.env.backend` ou configuração interativa do inicializador |

Gere `.env.mqtt-passwd` no diretório do projeto com `mosquitto_passwd` 2.0, em modo interativo. Use as mesmas senhas de `.env.mqtt-iot` e `.env.mqtt-simulator`. A opção `-c` é reservada à criação do arquivo novo.

```powershell
if (!(Test-Path .env.mqtt-passwd)) { docker run --rm -it --entrypoint mosquitto_passwd --mount "type=bind,source=$((Get-Location).Path),target=/work" eclipse-mosquitto:2.0.22 -c /work/.env.mqtt-passwd iot_agent }
docker run --rm -it --entrypoint mosquitto_passwd --mount "type=bind,source=$((Get-Location).Path),target=/work" eclipse-mosquitto:2.0.22 /work/.env.mqtt-passwd simulador
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml up -d
docker compose up -d
docker compose --profile setup run --rm provisionamento
.\.venv-sprint1\Scripts\python.exe -m sprint1.provision
.\.venv-sprint1\Scripts\python.exe -m sprint1.provision --inventory geodata/output/zona-sul-v1
```

Execute o provisionamento inicial apenas em um ambiente novo. Para incluir alertas em uma instalação nova, suba `docker compose --profile alertas up -d alertas` antes do setup e defina `ENABLE_ALERTAS=true` na configuração do Compose. O serviço é opcional e fica na rede interna Docker.

No portal Keyrock em `http://localhost:3005`, crie a aplicação Authorization Code com callback `http://localhost:8000/auth/callback`, cadastre os dois papéis e aplique a [matriz de permissões](docs/SPRINT2.1.md). Configure o ID e o segredo da aplicação e a chave do provedor em `.env.backend` ou informe-os pelos prompts seguros.

```powershell
$env:NST_NETWORK='zona-sul-v1'; $env:LLM_PROVIDER='gemini'; .\iniciar_projeto.ps1
Invoke-RestMethod http://localhost:5173/api/health
```

Abra `http://localhost:5173` com um usuário Keyrock. O health deve exibir `0.4.0` e `zona-sul-v1`. A documentação interativa da API fica em `http://localhost:8000/docs`; o Grafana, em `http://localhost:3000`.

### Gerar dados em uma instalação vazia

Carregue as credenciais de MQTT existentes sem imprimir seus valores. Para um ensaio isolado e curto, publique uma observação com o verificador da banca. O teste reduzido expande o ensaio para os 75 sensores. Em bancos já usados, consulte os checkpoints e evite republicar janelas existentes.

```powershell
Get-Content .env.mqtt-simulator | ForEach-Object { $k,$v=$_ -split '=',2; if($k -in @('MQTT_USERNAME','MQTT_PASSWORD')){[Environment]::SetEnvironmentVariable($k,$v,'Process')} }
.\.venv-sprint1\Scripts\python.exe -m sprint1.demo_banca
.\.venv-sprint1\Scripts\python.exe -m sprint1.expand_simulation --smoke --window 1 --spacing 0.15
```

A [Sprint 1](docs/SPRINT1.md) detalha a geração do piloto em uma janela inédita. A [Sprint 4](docs/SPRINT4.md) descreve os checkpoints, a semana expandida e o roteiro de seis minutos. O arquivo `historical_route_demo.json` contém um percurso arquivado que pode ser mostrado sem regenerar a semana de referência.


## Instalação e execução no Linux

Referência para uma instalação nova em **Ubuntu 24.04 LTS de 64 bits**. Em WSL2 com Docker Desktop, habilite a integração com a distribuição e pule a instalação do Docker Engine abaixo. Use um diretório no sistema de arquivos Linux, por exemplo `~/projetos`.

### 1. Pré-requisitos

No Ubuntu, instale os utilitários e o Docker Engine com o plug-in Compose:

```bash
sudo apt update
sudo apt install -y git curl ca-certificates unzip iproute2 nano tzdata
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Inicie uma nova sessão para aplicar o grupo `docker`, que concede privilégios equivalentes a root. Em um host que já tem Docker, use a instalação disponível e verifique `docker info` e `docker compose version`. [Docker Engine no Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

Instale Python 3.13 com uv e Node.js 24 LTS com nvm na sua conta:

```bash
curl -fsSL https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.13
export NVM_DIR="$HOME/.nvm"
if [ ! -s "$NVM_DIR/nvm.sh" ]; then
    git clone --depth 1 --branch v0.40.4 https://github.com/nvm-sh/nvm.git "$NVM_DIR"
fi
. "$NVM_DIR/nvm.sh"
nvm install 24
nvm use 24
node --version
npm --version
docker info --format '{{.ServerVersion}}'
docker compose version
```

Em um novo Bash, carregue `nvm.sh` e execute `nvm use 24` novamente, ou coloque esses comandos no seu perfil. [Python com uv](https://docs.astral.sh/uv/guides/install-python/) · [Node.js](https://nodejs.org/en/download) · [nvm](https://github.com/nvm-sh/nvm/tree/v0.40.4)

### 2. Código, dependências e inventários

```bash
mkdir -p ~/projetos
cd ~/projetos
git clone --branch v0.4.1 https://github.com/andremedeiros03/fiware-mvp-cidades-inteligentes.git
cd fiware-mvp-cidades-inteligentes
"$(uv python find 3.13)" -m venv .venv-sprint1
. .venv-sprint1/bin/activate
python -m pip install -r geodata/requirements.txt -r backend/requirements.txt
npm --prefix frontend ci
mkdir -p geodata/output
unzip -n geodata/inventarios-v0.4.0.zip -d geodata/output
```

O ZIP inclui o piloto e a Zona Sul. A opção `-n` preserva arquivos já existentes.

### 3. Configuração local e autenticação MQTT

```bash
umask 077
for file in .env .env.keyrock .env.grafana .env.mqtt-iot .env.mqtt-simulator .env.backend; do
    if [ ! -e "$file" ]; then cp "$file.example" "$file"; fi
    chmod 600 "$file"
done
nano .env .env.keyrock .env.grafana .env.mqtt-iot .env.mqtt-simulator
```

Substitua os exemplos de senhas e chaves por segredos locais distintos. Mantenha os usuários MQTT `iot_agent` e `simulador` para corresponder à ACL, e `POSTGRES_USER=draco_user` e `POSTGRES_DB=fiware_data` para usar os verificadores de ingestão. A senha PostgreSQL fica em `.env` e é compartilhada pelos componentes via Compose. As credenciais do Keyrock e do Grafana ficam nos respectivos arquivos locais.

Crie o arquivo do broker em modo interativo, informando as mesmas senhas usadas nos dois arquivos MQTT. Se o arquivo já existir, preserve-o. Caso um dos comandos falhe, complete o cadastro do usuário ausente com `mosquitto_passwd` sem `-c`.

```bash
if [ ! -e .env.mqtt-passwd ]; then
    docker run --rm -it --user "$(id -u):$(id -g)" --entrypoint mosquitto_passwd \
        --mount "type=bind,source=$PWD,target=/work" eclipse-mosquitto:2.0.22 \
        -c /work/.env.mqtt-passwd iot_agent &&
    docker run --rm -it --user "$(id -u):$(id -g)" --entrypoint mosquitto_passwd \
        --mount "type=bind,source=$PWD,target=/work" eclipse-mosquitto:2.0.22 \
        /work/.env.mqtt-passwd simulador &&
    chmod 600 .env.mqtt-passwd
fi
```

### 4. Contêineres, FIWARE e Keyrock

Valide os dois arquivos Compose antes de iniciar. Em uma instalação nova, rode o setup do FIWARE para configurar os serviços e as subscrições, e em seguida provisione as entidades NGSI-LD dos dois inventários:

```bash
docker compose config --quiet
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml config --quiet
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml up -d
docker compose up -d
docker compose --profile setup run --rm provisionamento
python -m sprint1.provision
python -m sprint1.provision --inventory geodata/output/zona-sul-v1
```

Em `http://localhost:3005`, entre com `admin@nataltraffic.local` e a senha administrativa configurada em `.env.keyrock`. Registre uma aplicação OAuth Authorization Code com URL `http://localhost:5173` e callback `http://localhost:8000/auth/callback`. Crie dois usuários de teste sem privilégios administrativos globais e atribua os papéis `citizen` e `traffic_manager` segundo a matriz da Sprint 2.1. [Permissões do Keyrock](docs/SPRINT2.1.md)

Abra `.env.backend` com `nano .env.backend`. Preencha `KEYROCK_CLIENT_ID` e `KEYROCK_CLIENT_SECRET`. Para Gemini, use `LLM_PROVIDER=gemini` e preencha `GEMINI_API_KEY`. Para Groq, use `LLM_PROVIDER=groq` e preencha `GROQ_API_KEY`. É possível informar as credenciais faltantes pelos prompts ocultos do inicializador. Use variáveis de ambiente para escolher o inventário e o provedor em uma execução específica:

```bash
NST_NETWORK=zona-sul-v1 LLM_PROVIDER=gemini ./iniciar_projeto.sh
```

O frontend abre em `http://localhost:5173`, a API em `http://localhost:8000/docs` e o Grafana em `http://localhost:3000`. Use o usuário `admin` e a senha inicial de `.env.grafana` para entrar em um Grafana novo. Em outro terminal, confira que o proxy retorna a versão da API `0.4.0` e o inventário selecionado:

```bash
curl -fsS http://localhost:5173/api/health
```

Use `NST_NETWORK=piloto-v1` para o piloto ou `LLM_PROVIDER=groq` para Groq. O script roda em primeiro plano e encerra os próprios processos se houver erro ou se receber Ctrl+C. O argumento `--non-interactive` exige que as credenciais estejam configuradas previamente. Se as portas estiverem ocupadas, encerre a execução anterior no terminal em que ela foi iniciada.

### 5. Dados sintéticos, testes e encerramento

Para gerar dados em uma instalação vazia, use o ensaio isolado da banca ou o teste reduzido da Zona Sul. Os comandos abaixo pressupõem valores MQTT sem aspas no arquivo, como no modelo. Carregue somente as duas variáveis esperadas e mantenha-as no subshell do ensaio:

```bash
(
    while IFS='=' read -r name value || [ -n "$name" ]; do
        case "$name" in MQTT_USERNAME|MQTT_PASSWORD) export "$name=${value%$'\r'}" ;; esac
    done < .env.mqtt-simulator
    python -m sprint1.demo_banca
    python -m sprint1.expand_simulation --smoke --window 1 --spacing 0.15
)
python -m pytest -q tests/ alertas/
npm --prefix frontend run build
npm --prefix frontend run lint
bash -n iniciar_projeto.sh
if command -v shellcheck >/dev/null; then shellcheck iniciar_projeto.sh; fi
```

O histórico oficial não acompanha o repositório. Em um ambiente já em uso, confira os checkpoints antes de gerar qualquer dado. [Cenários e roteiro de demonstração](docs/SPRINT4.md)

Encerre o inicializador com Ctrl+C. Para parar também a infraestrutura deste projeto, confira primeiro que não há uma simulação em andamento. Os comandos `stop` preservam contêineres e volumes para a próxima execução:

```bash
docker compose stop
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml stop
deactivate
```

## Resultados validados e limites

- Consolidação da entrega: **133 testes Python aprovados**, build e lint do frontend aprovados e validação da configuração dos dois arquivos Compose.
- Semana piloto: **30.237 de 30.240** observações no CrateDB, **99,9901%** de cobertura, e **30.240** no PostgreSQL. O experimento arquivado estima **54,53 s** de economia, cerca de **37,8%**.
- Expansão: teste reduzido com **150 chaves por banco**, rotas verificadas entre três pares de bairros e ensaio de banca com a mesma chave no Orion-LD, CrateDB e PostgreSQL. A campanha oficial de 151.200 chaves esperadas por banco é acompanhada por lote. As lacunas registradas impedem declarar cobertura integral.
- As datas das séries pertencem ao relógio sintético. Os resultados dependem do grafo congelado, da largura da cobertura, da disponibilidade dos serviços e do provedor escolhido. O roteamento pode recusar um snapshot que esteja em transição.
- O repositório entrega o código e a geografia de referência. O histórico completo permanece nos volumes do ambiente que executou a simulação. As validações de navegador e do provedor ao vivo são registradas separadamente dos testes automatizados em [Sprint 4](docs/SPRINT4.md).

```powershell
python -m pytest -q tests/ alertas/
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
```

Mais contexto em [Sprint 2 — roteamento e IA](docs/SPRINT2.md), [Sprint 2.1 — segurança](docs/SPRINT2.1.md), [Sprint 3 — interface](docs/SPRINT3.md) e [referência da API](docs/API.md).
