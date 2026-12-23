USE RastreabilidadeBD;
GO

PRINT '=== 1. VERIFICAR CONTAGENS (>= 10 REGISTOS NAS TABELAS SEM CSV) ===';
SELECT 'PRODUTO' AS tabela, COUNT(*) AS total FROM dbo.PRODUTO
UNION ALL SELECT 'EMPRESA', COUNT(*) FROM dbo.EMPRESA
UNION ALL SELECT 'CERTIFICACAO', COUNT(*) FROM dbo.CERTIFICACAO
UNION ALL SELECT 'LOJA', COUNT(*) FROM dbo.LOJA
UNION ALL SELECT 'UTILIZADOR', COUNT(*) FROM dbo.UTILIZADOR
UNION ALL SELECT 'LOTE', COUNT(*) FROM dbo.LOTE
UNION ALL SELECT 'EVENTO', COUNT(*) FROM dbo.EVENTO
UNION ALL SELECT 'BLOCOLEDGER', COUNT(*) FROM dbo.BLOCOLEDGER
UNION ALL SELECT 'DOCUMENTO', COUNT(*) FROM dbo.DOCUMENTO
UNION ALL SELECT 'VENDA', COUNT(*) FROM dbo.VENDA
UNION ALL SELECT 'ALERTA', COUNT(*) FROM dbo.ALERTA
UNION ALL SELECT 'AUDITORIAVALIDACAO', COUNT(*) FROM dbo.AUDITORIAVALIDACAO;

SELECT COUNT(*) AS eventos_bacalhau
FROM dbo.vw_RastreabilidadeLote
WHERE codigo_lote = 'BAC-NOR-2026-001';

DECLARE @id_admin INT = (SELECT TOP 1 id_utilizador FROM dbo.UTILIZADOR WHERE perfil = 'administrador' ORDER BY id_utilizador);
DECLARE @id_op1   INT = (SELECT id_utilizador FROM dbo.UTILIZADOR WHERE username = 'operador1');
DECLARE @id_bac   INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'BAC-NOR-2026-001');
DECLARE @id_sal   INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'SAL-NOR-2026-014');
DECLARE @id_alf   INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'ALF-AND-2026-031');
DECLARE @id_pre   INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'PRE-BEJ-2026-021');
DECLARE @id_lis   INT = (SELECT id_loja FROM dbo.LOJA WHERE codigo_interno = 'LIS01');
DECLARE @id_cov   INT = (SELECT id_loja FROM dbo.LOJA WHERE codigo_interno = 'COV01');
DECLARE @res VARCHAR(30), @bloco_falha INT;

PRINT '=== 2. TESTE 3: VALIDAR CADEIA VALIDA (BAC-NOR-2026-001) ===';
EXEC dbo.sp_ValidarCadeiaLote @id_bac, @id_admin, @res OUTPUT, @bloco_falha OUTPUT;
SELECT 'Teste 3 (esperado: valida)' AS teste, @res AS resultado, @bloco_falha AS bloco_falha;

PRINT '=== 3. IMUTABILIDADE DO BOOKLEDGER ===';
BEGIN TRY
    UPDATE dbo.BLOCOLEDGER SET valor_aleatorio = 999 WHERE id_bloco = (SELECT TOP 1 id_bloco FROM dbo.BLOCOLEDGER);
    PRINT '[FALHA] Permitido UPDATE em BLOCOLEDGER!';
END TRY
BEGIN CATCH
    PRINT '[OK] Trigger bloqueou UPDATE: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 4. TESTE 4A: FRAUDE EM TEMPERATURA + DETECAO (COM REPOSICAO) ===';
DECLARE @ev_alvo INT = (SELECT TOP 1 id_evento FROM dbo.EVENTO WHERE id_lote = @id_bac ORDER BY id_evento);
DECLARE @temp_orig DECIMAL(5,2) = (SELECT temperatura FROM dbo.EVENTO WHERE id_evento = @ev_alvo);

DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET temperatura = 45.00 WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

EXEC dbo.sp_ValidarCadeiaLote @id_bac, @id_admin, @res OUTPUT, @bloco_falha OUTPUT;
SELECT 'Teste 4A temp (esperado: cadeia_comprometida)' AS teste, @res AS resultado, @bloco_falha AS bloco_falha;

DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET temperatura = @temp_orig WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

PRINT '=== 5. TESTE 4B: FRAUDE MUDANDO LOTE DE UM EVENTO (COM REPOSICAO) ===';
DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET id_lote = @id_sal WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

EXEC dbo.sp_ValidarCadeiaLote @id_bac, @id_admin, @res OUTPUT, @bloco_falha OUTPUT;
SELECT 'Teste 4B mudou lote (esperado: cadeia_comprometida)' AS teste, @res AS resultado, @bloco_falha AS bloco_falha;

DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET id_lote = @id_bac WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

PRINT '=== 6. TESTE 2: ALERTAS DO LOTE SAL-NOR-2026-014 (REGRA >30 MIN) ===';
SELECT id_alerta, prioridade, nivel_gravidade, motivo, estado
FROM dbo.ALERTA
WHERE id_lote = @id_sal;

PRINT '=== 7. TESTE 6: RECUSA DE VENDA DE LOTE RECOLHIDO (ALF-AND-2026-031) ===';
BEGIN TRY
    DECLARE @id_v INT;
    EXEC dbo.sp_RegistarVenda @id_lis, @id_alf, @id_admin, 1.0, 5.00, NULL, @id_v OUTPUT;
    PRINT '[FALHA] Permitiu vender lote recolhido!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda recolhida recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 8. RECUSA DE VENDA FORA DE VALIDADE (SAL-NOR-2026-014) ===';
BEGIN TRY
    DECLARE @id_v2 INT;
    EXEC dbo.sp_RegistarVenda @id_lis, @id_sal, @id_admin, 1.0, 10.00, NULL, @id_v2 OUTPUT;
    PRINT '[FALHA] Permitiu vender lote fora de validade!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda expirada recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 9. RECUSA DE VENDA SEM RECECAO NA LOJA (PRE-BEJ-2026-021 na COV01) ===';
BEGIN TRY
    DECLARE @id_v3 INT;
    EXEC dbo.sp_RegistarVenda @id_cov, @id_pre, @id_admin, 1.0, 10.00, NULL, @id_v3 OUTPUT;
    PRINT '[FALHA] Permitiu vender sem rececao na loja!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda sem rececao recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 10. RECUSA DE VENDA ACIMA DO STOCK DISPONIVEL (BAC-NOR-2026-001) ===';
BEGIN TRY
    DECLARE @id_v4 INT;
    EXEC dbo.sp_RegistarVenda @id_lis, @id_bac, @id_admin, 999999.0, 10.00, NULL, @id_v4 OUTPUT;
    PRINT '[FALHA] Permitiu vender acima do stock!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda acima do stock recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 11. OPERADOR NAO PODE REGISTAR EVENTO POR OUTRA EMPRESA ===';
BEGIN TRY
    DECLARE @ev_tmp INT, @bl_tmp INT;
    EXEC dbo.sp_RegistarEventoComBloco
        @id_lote = @id_bac, @id_empresa = 2, @id_utilizador = @id_op1,
        @tipo_evento = 'Armazenamento', @localizacao = N'Teste',
        @novo_id_evento = @ev_tmp OUTPUT, @novo_id_bloco = @bl_tmp OUTPUT;
    PRINT '[FALHA] operador1 conseguiu registar pela empresa 2!';
END TRY
BEGIN CATCH
    PRINT '[OK] Operador bloqueado noutra empresa: ' + ERROR_MESSAGE();
END CATCH;
GO
