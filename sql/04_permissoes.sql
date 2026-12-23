/* =========================================================================
   Controlo de Acessos (Secção 9 & RNF03)
   Pré-requisito no SSMS (uma única vez):
   Botão direito no servidor -> Properties -> Security ->
   "SQL Server and Windows Authentication mode" -> reiniciar o serviço SQL Server.
   ========================================================================= */

USE master;
GO

IF SUSER_ID('login_admin')      IS NULL CREATE LOGIN login_admin      WITH PASSWORD = 'Admin#2026',  CHECK_POLICY = OFF;
IF SUSER_ID('login_operador')   IS NULL CREATE LOGIN login_operador   WITH PASSWORD = 'Oper#2026',   CHECK_POLICY = OFF;
IF SUSER_ID('login_gestor')     IS NULL CREATE LOGIN login_gestor     WITH PASSWORD = 'Gestor#2026', CHECK_POLICY = OFF;
IF SUSER_ID('login_consumidor') IS NULL CREATE LOGIN login_consumidor WITH PASSWORD = 'Cons#2026',   CHECK_POLICY = OFF;
IF SUSER_ID('login_auth')       IS NULL CREATE LOGIN login_auth       WITH PASSWORD = 'Auth#2026',   CHECK_POLICY = OFF;
GO

USE RastreabilidadeBD;
GO

-- 1. Roles da base de dados
IF DATABASE_PRINCIPAL_ID('role_administrador') IS NULL CREATE ROLE role_administrador;
IF DATABASE_PRINCIPAL_ID('role_operador')      IS NULL CREATE ROLE role_operador;
IF DATABASE_PRINCIPAL_ID('role_gestor_loja')   IS NULL CREATE ROLE role_gestor_loja;
IF DATABASE_PRINCIPAL_ID('role_consumidor')    IS NULL CREATE ROLE role_consumidor;

-- 2. Utilizadores ligados diretamente aos logins SQL (sem impersonação/REVERT)
IF DATABASE_PRINCIPAL_ID('usr_admin')       IS NULL CREATE USER usr_admin       FOR LOGIN login_admin;
IF DATABASE_PRINCIPAL_ID('usr_operador')    IS NULL CREATE USER usr_operador    FOR LOGIN login_operador;
IF DATABASE_PRINCIPAL_ID('usr_gestor_loja') IS NULL CREATE USER usr_gestor_loja FOR LOGIN login_gestor;
IF DATABASE_PRINCIPAL_ID('usr_consumidor')  IS NULL CREATE USER usr_consumidor  FOR LOGIN login_consumidor;
IF DATABASE_PRINCIPAL_ID('usr_auth')        IS NULL CREATE USER usr_auth        FOR LOGIN login_auth;

ALTER ROLE role_administrador ADD MEMBER usr_admin;
ALTER ROLE role_operador      ADD MEMBER usr_operador;
ALTER ROLE role_gestor_loja   ADD MEMBER usr_gestor_loja;
ALTER ROLE role_consumidor    ADD MEMBER usr_consumidor;
GO

-- 3. LOGIN AUTH: apenas lê UTILIZADOR/EMPRESA/LOJA no ecrã de autenticação
GRANT SELECT ON dbo.UTILIZADOR TO usr_auth;
GRANT SELECT ON dbo.EMPRESA TO usr_auth;
GRANT SELECT ON dbo.LOJA TO usr_auth;
DENY INSERT, UPDATE, DELETE ON SCHEMA::dbo TO usr_auth;
GO

-- 4. ADMINISTRADOR: lê tudo, gere utilizadores e valida cadeias (não altera blocos)
GRANT SELECT ON SCHEMA::dbo TO role_administrador;
GRANT INSERT, UPDATE, DELETE ON dbo.UTILIZADOR TO role_administrador;
GRANT EXECUTE ON dbo.sp_ValidarCadeiaLote TO role_administrador;
GRANT EXECUTE ON dbo.sp_ValidarTodasCadeias TO role_administrador;
GRANT EXECUTE ON dbo.sp_GerarAlertas TO role_administrador;
DENY INSERT, UPDATE, DELETE ON dbo.BLOCOLEDGER TO role_administrador;
DENY UPDATE, DELETE ON dbo.EVENTO TO role_administrador;
GO

-- 5. OPERADOR: cria lotes/documentos, regista eventos via SP, resolve alertas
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

-- 6. GESTOR DE LOJA: regista receções/vendas via SP e gere alertas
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

-- 7. CONSUMIDOR: apenas consulta rastreabilidade e valida cadeia (zero escrita direta)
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
