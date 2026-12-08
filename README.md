# Natal Smart Traffic

A Sprint 4 expande o inventário para a Zona Sul de Natal e mantém a semana histórica do piloto consultável. O mapa separa o limite administrativo, a área do grafo e os segmentos com sensores. Consulte a [metodologia, a validação e o roteiro](docs/SPRINT4.md).

No Windows, prepare `.env.backend` com base em `.env.backend.example` e execute `.\iniciar_projeto.ps1` no PowerShell com os serviços FIWARE e Keyrock ativos. Selecione `NST_NETWORK=zona-sul-v1` para usar o inventário expandido gerado localmente. A interface abre em `http://localhost:5173`.

Projeto acadêmico de mobilidade urbana inteligente — UFRN / Instituto Metrópole Digital. Expande a solução FIWARE de cidades inteligentes com uma malha viária direcionada, telemetria sintética, análise histórica, roteamento dinâmico e um assistente de IA com chamadas de ferramentas.

**Escopo da Sprint 2:** backend experimental para uma região piloto de Natal/RN. O mapa usa dados do OpenStreetMap; as condições de tráfego são simuladas, não medições reais. O sistema não é um navegador de trânsito real nem opera semáforos físicos.

## Arquitetura

```mermaid
flowchart TD
    S[Simulador de tráfego] --> M[Mosquitto MQTT]
    M --> I[IoT Agent JSON]
    I --> O[Orion-LD]
    O --> Q[QuantumLeap]
    Q --> C[CrateDB]
    O --> D[Draco]
    D --> P[PostgreSQL]
    O --> B[Serviços Python]
    C --> B
    G[OSMnx / NetworkX] --> B
    B --> A[FastAPI]
    B --> T[8 ferramentas locais]
    T <--> L[Agente Gemini ou Groq]
    L --> A
    A -. próxima sprint .-> F[Frontend]
```

O agente interpreta dados calculados pelos serviços; não substitui os algoritmos de análise e roteamento. O histórico analítico utiliza CrateDB; PostgreSQL oferece uma segunda trilha de persistência para conferência. O Grafana integra a infraestrutura preexistente.

## Resultados validados na Sprint 2

| Indicador | Resultado |
|---|---:|
| Nós / arestas direcionadas | 2.687 / 6.127 |
| Sensores / corredores | 15 / 5 |
| Observações esperadas (7 dias) | 30.240 |
| CrateDB / PostgreSQL | 30.237 / 30.240 |
| Cobertura CrateDB | 99,9901% |
| Snapshots completos | 2.015 |
| Testes automatizados | 97 aprovados (4,17 s) |
| Endpoints funcionais (sem raiz/docs) | 11 |
| Ferramentas do agente | 8 |
| Ganho demonstrativo sob um cenário histórico | 54,53 s (37,8%) |

## Execução local (Windows / PowerShell)

Pré-requisitos: Git, Docker com Compose, Python 3.13 (ambiente usado na validação), arquivos geográficos da Sprint 1 e, para o agente, uma chave válida de um dos provedores.

Em uma instalação nova, na raiz do repositório:

```powershell
python -m venv .venv-sprint1
.\.venv-sprint1\Scripts\Activate.ps1
python -m pip install -r geodata/requirements.txt -r backend/requirements.txt
docker compose up -d
docker compose ps
```

Consulte [Sprint 1](docs/SPRINT1.md) para provisionamento, MQTT, extração geográfica e testes curtos. Não reprovisione nem publique novamente a semana de referência em um ambiente que já contém esses registros. O diretório `geodata/output/` é ignorado pelo Git: preserve o GraphML e o inventário originais junto aos dados persistentes. Uma extração nova pode produzir IDs diferentes. Se estiver montando um ambiente vazio, gere e valide os arquivos (`python -m geodata.extract_network`) antes de provisionar, seguindo a Sprint 1. O relatório histórico não é restaurado automaticamente ao clonar o repositório.

### Selecionar o provedor de IA

Gemini (principal na demonstração):

```powershell
$env:LLM_PROVIDER = "gemini"; $env:GEMINI_MODEL = "gemini-3.5-flash-lite"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Informe sua chave Gemini" -AsSecureString)).Password
```

Groq (alternativa; padrão do código quando `LLM_PROVIDER` está ausente):

```powershell
$env:LLM_PROVIDER = "groq"; $env:GROQ_MODEL = "openai/gpt-oss-120b"
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Informe sua chave Groq" -AsSecureString)).Password
```

O arquivo `.env.example` é uma referência, não carrega variáveis automaticamente. A escolha é manual; não há failover automático. Modelos, cotas e disponibilidade dependem do provedor e da conta. Nunca versione chaves. O agente envia perguntas e resultados de ferramentas ao provedor selecionado.

### Executar backend e testes

```powershell
python -m pytest -q tests/
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Swagger: http://127.0.0.1:8000/docs — OpenAPI: http://127.0.0.1:8000/openapi.json. Execute o servidor no mesmo terminal que contém as variáveis do provedor. A API foi validada localmente; não exponha os serviços a redes públicas sem autenticação e controles adicionais.

### Demonstração histórica

Com o inventário e a semana de referência já disponíveis:

```powershell
python -m backend.services.historical_route_demo --max-snapshots 10 --output historical_route_demo.json
```

O arquivo `historical_route_demo.json` contém o resultado e as geometrias para visualização posterior. Preserve a evidência original antes de repetir a exportação. A demonstração lê o CrateDB e atualiza pesos em memória; não publica no MQTT nem modifica o Orion-LD.

## Documentação

- [Sprint 1 — geodata e provisionamento](docs/SPRINT1.md)
- [Sprint 2 — relatório técnico e evidências](docs/SPRINT2.md)
- [API REST](docs/API.md)
- [MQTT](docs/mqtt.md)
- [Relatório anterior](docs/relatorio.md)

A Sprint 3 integra painel, mapa, comparação de rotas, histórico e assistente no frontend. Os dados exibidos são sintéticos e vêm dos serviços FIWARE ou da evidência histórica identificada na interface. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Frontend e demonstração acadêmica

Com o Keyrock e o FastAPI em execução conforme a Sprint 2.1, inicie o frontend em outro terminal. Se o FastAPI já estiver ativo, confirme que ele executa a revisão atual com as variáveis locais de autenticação e IA.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

Abra `http://localhost:5173` e entre com uma conta Keyrock autorizada. Use `localhost` no navegador para o compartilhamento local de cookies entre as portas 5173, 8000 e 3005. A opção **Sair** encerra a sessão do navegador e permite testar o outro papel na mesma janela. Os blocos do mapa OpenStreetMap precisam de acesso à internet.

```powershell
python -m pytest -q tests/
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
```

Para o roteiro, os critérios de aceite e os detalhes dos dados, consulte a [Sprint 3](docs/SPRINT3.md).

## Sprint 2.1 - Seguranca e conformidade

Consulte a [documentacao da Sprint 2.1](docs/SPRINT2.1.md).
