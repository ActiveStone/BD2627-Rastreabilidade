USE RastreabilidadeBD;
GO

/* =========================================================================
   Controlo de Acessos (Secção 9)
   4 Roles + 4 Utilizadores de BD (sem login, usados via EXECUTE AS USER)
   ========================================================================= */

IF DATABASE_PRINCIPAL_ID('role_administrador') IS NULL CREATE ROLE role_administrador;
IF DATABASE_PRINCIPAL_ID('role_operador') IS NULL CREATE ROLE role_operador;
IF DATABASE_PRINCIPAL_ID('role_gestor_loja') IS NULL CREATE ROLE role_gestor_loja;
IF DATABASE_PRINCIPAL_ID('role_consumidor') IS NULL CREATE ROLE role_consumidor;

IF DATABASE_PRINCIPAL_ID('usr_admin') IS NULL CREATE USER usr_admin WITHOUT LOGIN;
IF DATABASE_PRINCIPAL_ID('usr_operador') IS NULL CREATE USER usr_operador WITHOUT LOGIN;
IF DATABASE_PRINCIPAL_ID('usr_gestor_loja') IS NULL CREATE USER usr_gestor_loja WITHOUT LOGIN;
IF DATABASE_PRINCIPAL_ID('usr_consumidor') IS NULL CREATE USER usr_consumidor WITHOUT LOGIN;

ALTER ROLE role_administrador ADD MEMBER usr_admin;
ALTER ROLE role_operador ADD MEMBER usr_operador;
ALTER ROLE role_gestor_loja ADD MEMBER usr_gestor_loja;
ALTER ROLE role_consumidor ADD MEMBER usr_consumidor;
GO

-- 1. ADMINISTRADOR: lê tudo, gere utilizadores e valida cadeias (não altera blocos)
GRANT SELECT ON SCHEMA::dbo TO role_administrador;
GRANT INSERT, UPDATE, DELETE ON dbo.UTILIZADOR TO role_administrador;
GRANT EXECUTE ON dbo.sp_ValidarCadeiaLote TO role_administrador;
GRANT EXECUTE ON dbo.sp_ValidarTodasCadeias TO role_administrador;
GRANT EXECUTE ON dbo.sp_GerarAlertas TO role_administrador;
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_administrador;
DENY UPDATE, DELETE ON dbo.EVENTO TO role_administrador;
GO

-- 2. OPERADOR: cria lotes/documentos, regista eventos via SP, resolve alertas
GRANT SELECT ON SCHEMA::dbo TO role_operador;
DENY SELECT (password_hash) ON dbo.UTILIZADOR TO role_operador;
GRANT INSERT ON dbo.LOTE TO role_operador;
GRANT INSERT ON dbo.DOCUMENTO TO role_operador;
GRANT UPDATE (estado, data_hora_resolucao, id_utilizador_resolucao) ON dbo.ALERTA TO role_operador;
GRANT UPDATE (notificacoes_ativas) ON dbo.UTILIZADOR TO role_operador;
GRANT EXECUTE ON dbo.sp_RegistarEventoComBloco TO role_operador;
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_operador;
DENY INSERT, UPDATE, DELETE ON dbo.EVENTO TO role_operador;
DENY INSERT, UPDATE, DELETE ON dbo.VENDA TO role_operador;
GO

-- 3. GESTOR DE LOJA: regista receções via SP, regista vendas e gere alertas
GRANT SELECT ON SCHEMA::dbo TO role_gestor_loja;
DENY SELECT (password_hash) ON dbo.UTILIZADOR TO role_gestor_loja;
GRANT INSERT ON dbo.VENDA TO role_gestor_loja;
GRANT UPDATE (estado, data_hora_resolucao, id_utilizador_resolucao) ON dbo.ALERTA TO role_gestor_loja;
GRANT UPDATE (notificacoes_ativas) ON dbo.UTILIZADOR TO role_gestor_loja;
GRANT EXECUTE ON dbo.sp_RegistarEventoComBloco TO role_gestor_loja;
GRANT EXECUTE ON dbo.sp_RegistarVenda TO role_gestor_loja;
GRANT EXECUTE ON dbo.sp_GerarAlertas TO role_gestor_loja;
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_gestor_loja;
DENY INSERT, UPDATE, DELETE ON dbo.EVENTO TO role_gestor_loja;
DENY UPDATE, DELETE ON dbo.VENDA TO role_gestor_loja;
GO

-- 4. CONSUMIDOR: apenas consulta rastreabilidade e valida cadeia (zero escrita direta)
GRANT SELECT ON dbo.PRODUTO TO role_consumidor;
GRANT SELECT ON dbo.LOTE TO role_consumidor;
GRANT SELECT ON dbo.EMPRESA TO role_consumidor;
GRANT SELECT ON dbo.CERTIFICACAO TO role_consumidor;
GRANT SELECT ON dbo.LOJA TO role_consumidor;
GRANT SELECT ON dbo.EVENTO TO role_consumidor;
GRANT SELECT ON dbo.DOCUMENTO TO role_consumidor;
GRANT SELECT ON dbo.BLOCOLEDGER TO role_consumidor;
GRANT SELECT ON dbo.vw_Ultimos5Lotes TO role_consumidor;
GRANT SELECT ON dbo.vw_RastreabilidadeLote TO role_consumidor;
GRANT SELECT ON dbo.vw_EstadoCadeias TO role_consumidor;
GRANT EXECUTE ON dbo.sp_ValidarCadeiaLote TO role_consumidor;
DENY INSERT, UPDATE, DELETE ON SCHEMA::dbo TO role_consumidor;
GO
