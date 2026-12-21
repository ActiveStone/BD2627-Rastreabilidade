USE RastreabilidadeBD;
GO

/* ========================================================================
   Controlo de acessos 
   Criação de Roles e atribuição de privilégios mínimos com GRANT / REVOKE / DENY
   ========================================================================= */

-- 1. Criação das funções (roles) da base de dados
IF DATABASE_PRINCIPAL_ID('role_administrador') IS NULL
    CREATE ROLE role_administrador;
IF DATABASE_PRINCIPAL_ID('role_operador') IS NULL
    CREATE ROLE role_operador;
IF DATABASE_PRINCIPAL_ID('role_gestor_loja') IS NULL
    CREATE ROLE role_gestor_loja;
IF DATABASE_PRINCIPAL_ID('role_consumidor') IS NULL
    CREATE ROLE role_consumidor;
GO

/* =========================================================================
   2. PERFIL: ADMINISTRADOR (role_administrador)
   Pode: Validar cadeias, consultar auditoria e estatísticas globais,
         gerir utilizadores e consultar todas as tabelas/vistas.
   Não pode: Alterar ou apagar blocos do BookLedger nem eventos.
   ========================================================================= */
-- Leitura geral (para estatísticas globais, auditoria e gestão)
GRANT SELECT ON SCHEMA::dbo TO role_administrador;

-- Gestão de utilizadores
GRANT INSERT, UPDATE, DELETE ON dbo.UTILIZADOR TO role_administrador;

-- Validação de cadeias e funções auxiliares
GRANT EXECUTE ON dbo.sp_ValidarCadeiaLote TO role_administrador;
GRANT EXECUTE ON dbo.fn_CalcularHashBloco TO role_administrador;
GRANT EXECUTE ON dbo.fn_ClassificarAlerta TO role_administrador;

-- Registo de auditoria de validação
GRANT INSERT ON dbo.AUDITORIAVALIDACAO TO role_administrador;

-- Bloqueio explícito de imutabilidade
DENY UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_administrador;
DENY UPDATE, DELETE ON dbo.EVENTO TO role_administrador;
DENY INSERT ON dbo.BLOCOLEDGER TO role_administrador;
GO

/* =========================================================================
   3. PERFIL: OPERADOR (role_operador)
   Pode: Criar lotes, consultar lotes/produtos/empresas/certificações,
         registar eventos (com selagem automática), associar documentos
         e consultar alertas.
   Não pode: Alterar ou apagar eventos, blocos ou vendas.
   ========================================================================= */
-- Consultas necessárias à Aplicação A
GRANT SELECT ON dbo.PRODUTO TO role_operador;
GRANT SELECT ON dbo.EMPRESA TO role_operador;
GRANT SELECT ON dbo.CERTIFICACAO TO role_operador;
GRANT SELECT ON dbo.LOJA TO role_operador;
GRANT SELECT ON dbo.LOTE TO role_operador;
GRANT SELECT ON dbo.EVENTO TO role_operador;
GRANT SELECT ON dbo.DOCUMENTO TO role_operador;
GRANT SELECT ON dbo.ALERTA TO role_operador;
GRANT SELECT ON dbo.BLOCOLEDGER TO role_operador;

-- Vistas úteis
GRANT SELECT ON dbo.vw_Ultimos5Lotes TO role_operador;
GRANT SELECT ON dbo.vw_AlertasAtivos TO role_operador;
GRANT SELECT ON dbo.vw_RastreabilidadeLote TO role_operador;

-- Operações de escrita permitidas
GRANT INSERT ON dbo.LOTE TO role_operador;
GRANT INSERT ON dbo.DOCUMENTO TO role_operador;
GRANT UPDATE (notificacoes_ativas) ON dbo.UTILIZADOR TO role_operador;

-- Registo de eventos APENAS via Stored Procedure (garante atomicidade e selagem)
GRANT EXECUTE ON dbo.sp_RegistarEventoComBloco TO role_operador;
GRANT EXECUTE ON dbo.fn_CalcularHashBloco TO role_operador;
GRANT EXECUTE ON dbo.fn_ClassificarAlerta TO role_operador;

-- Bloqueios explícitos
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_operador;
DENY INSERT, UPDATE, DELETE ON dbo.EVENTO TO role_operador;
DENY INSERT, UPDATE, DELETE ON dbo.VENDA TO role_operador;
DENY DELETE ON dbo.LOTE TO role_operador;
GO

/* =========================================================================
   4. PERFIL: GESTOR DE LOJA (role_gestor_loja)
   Pode: Consultar produtos/lotes/stock, registar recepções (eventos)
         e vendas, e gerir alertas (resolver e notificações).
   Não pode: Alterar blocos ou eventos, nem gerir utilizadores.
   ========================================================================= */
-- Consultas necessárias à Aplicação B
GRANT SELECT ON dbo.PRODUTO TO role_gestor_loja;
GRANT SELECT ON dbo.EMPRESA TO role_gestor_loja;
GRANT SELECT ON dbo.LOJA TO role_gestor_loja;
GRANT SELECT ON dbo.LOTE TO role_gestor_loja;
GRANT SELECT ON dbo.EVENTO TO role_gestor_loja;
GRANT SELECT ON dbo.VENDA TO role_gestor_loja;
GRANT SELECT ON dbo.ALERTA TO role_gestor_loja;

-- Vistas úteis
GRANT SELECT ON dbo.vw_Ultimos5Lotes TO role_gestor_loja;
GRANT SELECT ON dbo.vw_AlertasAtivos TO role_gestor_loja;
GRANT SELECT ON dbo.vw_StockPorLote TO role_gestor_loja;
GRANT SELECT ON dbo.vw_RastreabilidadeLote TO role_gestor_loja;

-- Operações de escrita permitidas
GRANT INSERT ON dbo.VENDA TO role_gestor_loja;
GRANT UPDATE (estado, data_hora_resolucao, id_utilizador_resolucao) ON dbo.ALERTA TO role_gestor_loja;
GRANT UPDATE (notificacoes_ativas) ON dbo.UTILIZADOR TO role_gestor_loja;

-- Registo de recepções/vendas como eventos selados via Stored Procedure
GRANT EXECUTE ON dbo.sp_RegistarEventoComBloco TO role_gestor_loja;
GRANT EXECUTE ON dbo.fn_ClassificarAlerta TO role_gestor_loja;

-- Bloqueios explícitos
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_gestor_loja;
DENY INSERT, UPDATE, DELETE ON dbo.EVENTO TO role_gestor_loja;
DENY UPDATE, DELETE ON dbo.VENDA TO role_gestor_loja;
DENY INSERT, UPDATE, DELETE ON dbo.PRODUTO TO role_gestor_loja;
DENY INSERT, UPDATE, DELETE ON dbo.EMPRESA TO role_gestor_loja;
GO

/* =========================================================================
   5. PERFIL: CONSUMIDOR (role_consumidor)
   Pode: Consultar a rastreabilidade de um lote e verificar a sua cadeia.
   Não pode: Escrever em qualquer tabela.
   ========================================================================= */
-- Consultas públicas de rastreabilidade (Aplicação C - modo Consumidor)
GRANT SELECT ON dbo.PRODUTO TO role_consumidor;
GRANT SELECT ON dbo.LOTE TO role_consumidor;
GRANT SELECT ON dbo.EMPRESA TO role_consumidor;
GRANT SELECT ON dbo.CERTIFICACAO TO role_consumidor;
GRANT SELECT ON dbo.LOJA TO role_consumidor;
GRANT SELECT ON dbo.EVENTO TO role_consumidor;
GRANT SELECT ON dbo.DOCUMENTO TO role_consumidor;
GRANT SELECT ON dbo.BLOCOLEDGER TO role_consumidor;
GRANT SELECT ON dbo.vw_RastreabilidadeLote TO role_consumidor;
GRANT SELECT ON dbo.vw_Ultimos5Lotes TO role_consumidor;

-- Permitir apenas verificação da cadeia
GRANT EXECUTE ON dbo.fn_CalcularHashBloco TO role_consumidor;
GRANT EXECUTE ON dbo.sp_ValidarCadeiaLote TO role_consumidor;

-- Bloqueio total de escrita em todas as tabelas
DENY INSERT, UPDATE, DELETE ON SCHEMA::dbo TO role_consumidor;
GO