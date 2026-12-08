# Natal Smart Traffic

Projeto acadêmico da UFRN/IMD. A branch de desenvolvimento é `feature/frontend`.

- O React usa o proxy local `/api` para o FastAPI. O Keyrock decide acesso por método e recurso. Mantenha state OAuth, cookies HttpOnly, CSRF, revogação e o diagnóstico restrito a `traffic_manager`.
- Orion-LD fornece o último snapshot do simulador. O CrateDB fornece os agregados históricos por `dateObserved`, em America/Fortaleza. PostgreSQL/Draco e Grafana integram a infraestrutura de persistência e análise existente.
- O inventário geográfico e o GraphML em `geodata/output/` devem corresponder às entidades FIWARE. O agente usa o provedor configurado no backend.
- Preserve volumes, arquivos locais de credenciais, a semana histórica e as alterações do usuário. Identifique dados sintéticos em todas as telas.
- Rode `python -m pytest -q tests/`, `npm.cmd --prefix frontend run build` e `npm.cmd --prefix frontend run lint`. Consulte `docs/SPRINT3.md` para os critérios e o roteiro.
