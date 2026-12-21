# BD2627 — Sistema de Rastreabilidade (BookLedger)

Trabalho prático da UC de **Bases de Dados (2026/2027)** — Universidade da Beira Interior (Engenharia Informática).

O objetivo é conceber e implementar um sistema de rastreabilidade da cadeia de fornecimento alimentar (ex.: bacalhau da Noruega, carne, fruta, lacticínios e mercearia), recorrendo a uma estrutura inspirada em blockchain (**BookLedger**) em **Microsoft SQL Server** e a aplicações cliente em **Python (Tkinter)**.

---

## Estrutura do Repositório

```text
BD2627-Rastreabilidade/
├── sql/
│   ├── 01_criar_tabelas.sql        # Criação da BD, tabelas e restrições (3FN)
│   ├── 02_funcoes_procedures.sql   # Funções SHA-256, classificação e procedures do BookLedger
│   ├── 03_triggers_views.sql       # Triggers, vistas e índices (em desenvolvimento)
│   └── 04_permissoes.sql           # Roles e privilégios mínimos (em desenvolvimento)
├── dados/                          # Ficheiros CSV de referência e teste
├── apps/                           # Aplicações cliente em Python (Tkinter)
│   ├── app_a_produtores/
│   ├── app_b_lojas/
│   └── app_c_consumidor/
├── docs/                           # Diagramas (ERDPlus) e relatório
└── README.md