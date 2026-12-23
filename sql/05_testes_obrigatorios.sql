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

DECLARE @id_user INT = (SELECT TOP 1 id_utilizador FROM dbo.UTILIZADOR ORDER BY id_utilizador);
DECLARE @id_bac  INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'BAC-NOR-2026-001');
DECLARE @id_sal  INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'SAL-NOR-2026-014');
DECLARE @id_alf  INT = (SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = 'ALF-AND-2026-031');
DECLARE @id_loja INT = (SELECT TOP 1 id_loja FROM dbo.LOJA ORDER BY id_loja);
DECLARE @res VARCHAR(30), @bloco_falha INT;

PRINT '=== 2. TESTE 3: VALIDAR CADEIA VALIDA (BAC-NOR-2026-001) ===';
EXEC dbo.sp_ValidarCadeiaLote @id_bac, @id_user, @res OUTPUT, @bloco_falha OUTPUT;
SELECT 'Teste 3 (esperado: valida)' AS teste, @res AS resultado, @bloco_falha AS bloco_falha;

PRINT '=== 3. IMUTABILIDADE DO BOOKLEDGER ===';
BEGIN TRY
    UPDATE dbo.BLOCOLEDGER SET valor_aleatorio = 999 WHERE id_bloco = (SELECT TOP 1 id_bloco FROM dbo.BLOCOLEDGER);
    PRINT '[FALHA] Permitido UPDATE em BLOCOLEDGER!';
END TRY
BEGIN CATCH
    PRINT '[OK] Trigger bloqueou UPDATE: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 4. TESTE 4: FRAUDE + DETECAO (COM REPOSICAO) ===';
DECLARE @ev_alvo INT = (SELECT TOP 1 id_evento FROM dbo.EVENTO WHERE id_lote = @id_bac ORDER BY id_evento);
DECLARE @temp_orig DECIMAL(5,2) = (SELECT temperatura FROM dbo.EVENTO WHERE id_evento = @ev_alvo);

DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET temperatura = 45.00 WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

EXEC dbo.sp_ValidarCadeiaLote @id_bac, @id_user, @res OUTPUT, @bloco_falha OUTPUT;
SELECT 'Teste 4 (esperado: cadeia_comprometida)' AS teste, @res AS resultado, @bloco_falha AS bloco_falha;

DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;
UPDATE dbo.EVENTO SET temperatura = @temp_orig WHERE id_evento = @ev_alvo;
ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO;

PRINT '=== 5. TESTE 2: ALERTAS DO LOTE SAL-NOR-2026-014 ===';
SELECT id_alerta, prioridade, nivel_gravidade, motivo, estado
FROM dbo.ALERTA
WHERE id_lote = @id_sal;

PRINT '=== 6. TESTE 6: RECUSA DE VENDA DE LOTE RECOLHIDO (ALF-AND-2026-031) ===';
BEGIN TRY
    DECLARE @id_v INT;
    EXEC dbo.sp_RegistarVenda @id_loja, @id_alf, 1.0, 5.00, NULL, @id_v OUTPUT;
    PRINT '[FALHA] Permitiu vender lote recolhido!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda recolhida recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 7. RECUSA DE VENDA ACIMA DO STOCK DISPONIVEL ===';
BEGIN TRY
    DECLARE @id_v2 INT;
    EXEC dbo.sp_RegistarVenda @id_loja, @id_bac, 999999.0, 10.00, NULL, @id_v2 OUTPUT;
    PRINT '[FALHA] Permitiu vender acima do stock!';
END TRY
BEGIN CATCH
    PRINT '[OK] Venda acima do stock recusada: ' + ERROR_MESSAGE();
END CATCH;

PRINT '=== 8. TESTE DE PERMISSOES (CONSUMIDOR NAO PODE ESCREVER) ===';
EXECUTE AS USER = 'usr_consumidor';
BEGIN TRY
    INSERT INTO dbo.LOJA (codigo_interno, gln, cidade, nome_responsavel)
    VALUES ('TEST', '9999999999999', 'Teste', 'Teste');
    PRINT '[FALHA] Consumidor conseguiu inserir em LOJA!';
END TRY
BEGIN CATCH
    PRINT '[OK] Consumidor bloqueado corretamente: ' + ERROR_MESSAGE();
END CATCH;
REVERT;
GO
