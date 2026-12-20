# Definition of Done (DoD) — FertiPartner

A **Definition of Done** estabelece os critérios mínimos de qualidade, arquitetura, segurança e documentação exigidos antes de qualquer tarefa ser considerada concluída.

---

## 1. Código e Arquitetura

- [ ] A solução atende aos requisitos da tarefa operando **exclusivamente com dados reais** (sem dados mockados ou sintéticos na aplicação).
- [ ] Respeita integralmente a Clean Architecture em `src/app/` (`presentation/` sem regras de negócio; `domain/` e `application/` sem imports de `presentation/` ou `streamlit`).
- [ ] Tipagem estática completa verificada sem erros via `uv run pyright`.
- [ ] Zero emojis em interfaces, mensagens de sistema e textos institucionais.
- [ ] Zero credenciais, chaves ou fragmentos de segredos expostos em código, URLs, logs ou UI.

---

## 2. Testes e Qualidade (TDD)

- [ ] Comportamentos novos ou corrigidos especificados por testes unitários antes da implementação (ciclo RED -> GREEN -> REFACTOR).
- [ ] Suíte unitária completa passando localmente (`uv run pytest tests/unit -q`).
- [ ] Testes de fronteira arquitetural e contratos de páginas aprovados.
- [ ] Sem regressões em funcionalidades existentes.

---

## 3. Documentação e Governança

- [ ] Explicações conceituais, metodológicas e de software consolidadas no `README.md` (mantendo a UI limpa).
- [ ] Documentos vivos afetados em `docs/` atualizados com o estado real da aplicação.
- [ ] Novos ADRs registrados em `docs/architecture/decisions/` quando houver decisão arquitetural estruturante.
- [ ] Plano da tarefa atualizado e movido de `plans/active/` para `plans/completed/` ao finalizar.

---

## 4. Integração e Controle de Alterações

- [ ] Alterações desenvolvidas em branch dedicada (nunca diretamente na `main`).
- [ ] Workflow de CI (`.github/workflows/ci.yml`) verde.
- [ ] Operações de `git merge` e `git push` executadas apenas após confirmação explícita.
