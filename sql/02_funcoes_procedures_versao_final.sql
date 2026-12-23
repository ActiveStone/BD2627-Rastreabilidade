USE RastreabilidadeBD;
GO

/* =========================================================================
   1. FUNÇÃO: Calcular o hash SHA-256 de um bloco (BookLedger)
   ========================================================================= */
CREATE OR ALTER FUNCTION dbo.fn_CalcularHashBloco
(
    @id_lote INT,
    @id_evento INT,
    @tipo_evento VARCHAR(30),
    @id_entidade INT,
    @localizacao NVARCHAR(150),
    @data_hora DATETIME2,
    @temperatura DECIMAL(5,2),
    @hash_anterior CHAR(64),
    @valor_aleatorio BIGINT
)
RETURNS CHAR(64)
AS
BEGIN
    DECLARE @data_str VARCHAR(30) = CONVERT(VARCHAR(30), @data_hora, 126);
    DECLARE @temp_str VARCHAR(20) = ISNULL(CONVERT(VARCHAR(20), @temperatura), 'NULL');
    DECLARE @payload VARCHAR(MAX);

    SET @payload =
        CAST(@id_lote AS VARCHAR(20)) + '|' +
        CAST(@id_evento AS VARCHAR(20)) + '|' +
        @tipo_evento + '|' +
        CAST(@id_entidade AS VARCHAR(20)) + '|' +
        CAST(@localizacao AS VARCHAR(150)) + '|' +
        @data_str + '|' +
        @temp_str + '|' +
        @hash_anterior + '|' +
        CAST(@valor_aleatorio AS VARCHAR(30));

    RETURN CONVERT(CHAR(64), HASHBYTES('SHA2_256', @payload), 2);
END;
GO

/* =========================================================================
   2. FUNÇÃO: Classificar o nível de gravidade de um alerta (1 a 4)
   1=Conforme, 2=Atenção, 3=Grave, 4=Crítico
   ========================================================================= */
CREATE OR ALTER FUNCTION dbo.fn_ClassificarAlerta
(
    @prioridade VARCHAR(10),
    @tipo_anomalia VARCHAR(50)
)
RETURNS INT
AS
BEGIN
    IF @tipo_anomalia IN ('recolha', 'cadeia_comprometida', 'quebra_frio_grave')
        RETURN 4;
    IF @prioridade = 'alta' OR @tipo_anomalia IN ('quebra_frio_moderada', 'atraso_24h')
        RETURN 3;
    IF @prioridade = 'media' OR @tipo_anomalia IN ('validade_7_dias', 'validade_30_dias', 'excesso_alertas')
        RETURN 2;

    RETURN 1;
END;
GO

/* =========================================================================
   3. SP: Registar Evento e Selar Bloco no BookLedger (transação única)
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_RegistarEventoComBloco
    @id_lote INT,
    @ordem INT = NULL,
    @id_empresa INT = NULL,
    @id_loja INT = NULL,
    @id_utilizador INT,
    @id_evento_corrigido INT = NULL,
    @tipo_evento VARCHAR(30),
    @data_hora DATETIME2 = NULL,
    @localizacao NVARCHAR(150),
    @latitude DECIMAL(9,6) = NULL,
    @longitude DECIMAL(9,6) = NULL,
    @temperatura DECIMAL(5,2) = NULL,
    @observacoes NVARCHAR(255) = NULL,
    @origem NVARCHAR(150) = NULL,
    @destino NVARCHAR(150) = NULL,
    @novo_id_evento INT OUTPUT,
    @novo_id_bloco INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @data_hora IS NULL
        SET @data_hora = SYSDATETIME();

    DECLARE @id_entidade INT = COALESCE(@id_empresa, @id_loja);
    DECLARE @hash_anterior CHAR(64);
    DECLARE @hash_actual CHAR(64);
    DECLARE @nonce BIGINT;

    BEGIN TRY
        BEGIN TRANSACTION;

        IF @ordem IS NULL
            SELECT @ordem = ISNULL(MAX(ordem), 0) + 1
            FROM dbo.EVENTO
            WHERE id_lote = @id_lote;

        INSERT INTO dbo.EVENTO (
            id_lote, ordem, id_empresa, id_loja, id_utilizador,
            id_evento_corrigido, tipo_evento, data_hora,
            localizacao, origem, destino, latitude, longitude, temperatura, observacoes
        )
        VALUES (
            @id_lote, @ordem, @id_empresa, @id_loja, @id_utilizador,
            @id_evento_corrigido, @tipo_evento, @data_hora,
            @localizacao, @origem, @destino, @latitude, @longitude, @temperatura, @observacoes
        );

        SET @novo_id_evento = SCOPE_IDENTITY();

        -- Último bloco do lote (com bloqueio para evitar dois eventos no mesmo hash)
        SELECT TOP 1 @hash_anterior = hash_actual
        FROM dbo.BLOCOLEDGER WITH (UPDLOCK, HOLDLOCK)
        WHERE id_lote = @id_lote
        ORDER BY id_bloco DESC;

        IF @hash_anterior IS NULL
            SET @hash_anterior = REPLICATE('0', 64);

        SET @nonce = ABS(CHECKSUM(NEWID()));
        SET @hash_actual = dbo.fn_CalcularHashBloco(
            @id_lote, @novo_id_evento, @tipo_evento, @id_entidade,
            @localizacao, @data_hora, @temperatura, @hash_anterior, @nonce
        );

        INSERT INTO dbo.BLOCOLEDGER (id_evento, id_lote, hash_anterior, hash_actual, valor_aleatorio)
        VALUES (@novo_id_evento, @id_lote, @hash_anterior, @hash_actual, @nonce);

        SET @novo_id_bloco = SCOPE_IDENTITY();

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

/* =========================================================================
   4. SP: Registar Venda (o trigger bloqueia recolha e excesso de stock;
      esta SP regista a venda e marca o lote como 'esgotado' se chegar a 0)
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_RegistarVenda
    @id_loja INT,
    @id_lote INT,
    @quantidade DECIMAL(10,3),
    @preco_unitario DECIMAL(10,2),
    @data_hora DATETIME2 = NULL,
    @novo_id_venda INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @data_hora IS NULL
        SET @data_hora = SYSDATETIME();

    BEGIN TRY
        BEGIN TRANSACTION;

        INSERT INTO dbo.VENDA (id_loja, id_lote, data_hora, quantidade, preco_unitario)
        VALUES (@id_loja, @id_lote, @data_hora, @quantidade, @preco_unitario);

        SET @novo_id_venda = SCOPE_IDENTITY();

        -- Se já foi vendida toda a quantidade inicial, marca o lote como esgotado
        UPDATE dbo.LOTE
        SET estado = 'esgotado'
        WHERE id_lote = @id_lote
          AND estado = 'disponivel'
          AND (SELECT ISNULL(SUM(quantidade), 0) FROM dbo.VENDA WHERE id_lote = @id_lote) >= quantidade_inicial;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

/* =========================================================================
   5. SP: Validar a cadeia de um lote específico
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_ValidarCadeiaLote
    @id_lote INT,
    @id_utilizador INT,
    @resultado VARCHAR(30) OUTPUT,
    @id_bloco_falha INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @hash_esperado CHAR(64) = REPLICATE('0', 64);
    DECLARE @id_bloco INT, @id_evento INT, @tipo_evento VARCHAR(30);
    DECLARE @id_entidade INT, @localizacao NVARCHAR(150), @data_hora DATETIME2;
    DECLARE @temperatura DECIMAL(5,2), @hash_anterior CHAR(64), @hash_actual CHAR(64);
    DECLARE @nonce BIGINT, @hash_recalculado CHAR(64);

    SET @resultado = 'valida';
    SET @id_bloco_falha = NULL;

    DECLARE cur_blocos CURSOR LOCAL FAST_FORWARD FOR
        SELECT
            b.id_bloco, b.id_evento, e.tipo_evento,
            COALESCE(e.id_empresa, e.id_loja), e.localizacao,
            e.data_hora, e.temperatura, b.hash_anterior, b.hash_actual, b.valor_aleatorio
        FROM dbo.BLOCOLEDGER b
        INNER JOIN dbo.EVENTO e ON e.id_evento = b.id_evento
        WHERE b.id_lote = @id_lote
        ORDER BY b.id_bloco ASC;

    OPEN cur_blocos;
    FETCH NEXT FROM cur_blocos INTO
        @id_bloco, @id_evento, @tipo_evento, @id_entidade,
        @localizacao, @data_hora, @temperatura, @hash_anterior, @hash_actual, @nonce;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        IF @hash_anterior <> @hash_esperado
        BEGIN
            SET @resultado = 'encadeamento_quebrado';
            SET @id_bloco_falha = @id_bloco;
            BREAK;
        END;

        SET @hash_recalculado = dbo.fn_CalcularHashBloco(
            @id_lote, @id_evento, @tipo_evento, @id_entidade,
            @localizacao, @data_hora, @temperatura, @hash_anterior, @nonce
        );

        IF @hash_recalculado <> @hash_actual
        BEGIN
            SET @resultado = 'cadeia_comprometida';
            SET @id_bloco_falha = @id_bloco;
            BREAK;
        END;

        SET @hash_esperado = @hash_actual;

        FETCH NEXT FROM cur_blocos INTO
            @id_bloco, @id_evento, @tipo_evento, @id_entidade,
            @localizacao, @data_hora, @temperatura, @hash_anterior, @hash_actual, @nonce;
    END;

    CLOSE cur_blocos;
    DEALLOCATE cur_blocos;

    INSERT INTO dbo.AUDITORIAVALIDACAO (id_utilizador, id_lote, resultado, id_bloco_falha)
    VALUES (@id_utilizador, @id_lote, @resultado, @id_bloco_falha);
END;
GO

/* =========================================================================
   6. SP: Validar TODAS as cadeias (chama sp_ValidarCadeiaLote por lote)
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_ValidarTodasCadeias
    @id_utilizador INT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @resultados TABLE (
        id_lote INT,
        codigo_lote VARCHAR(30),
        produto NVARCHAR(100),
        resultado VARCHAR(30),
        id_bloco_falha INT
    );

    DECLARE @id_lote INT, @codigo_lote VARCHAR(30), @produto NVARCHAR(100);
    DECLARE @res VARCHAR(30), @bloco_falha INT;

    DECLARE cur_lotes CURSOR LOCAL FAST_FORWARD FOR
        SELECT l.id_lote, l.codigo_lote, p.nome
        FROM dbo.LOTE l
        INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
        ORDER BY l.id_lote;

    OPEN cur_lotes;
    FETCH NEXT FROM cur_lotes INTO @id_lote, @codigo_lote, @produto;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        EXEC dbo.sp_ValidarCadeiaLote @id_lote, @id_utilizador, @res OUTPUT, @bloco_falha OUTPUT;
        INSERT INTO @resultados VALUES (@id_lote, @codigo_lote, @produto, @res, @bloco_falha);
        FETCH NEXT FROM cur_lotes INTO @id_lote, @codigo_lote, @produto;
    END;

    CLOSE cur_lotes;
    DEALLOCATE cur_lotes;

    SELECT * FROM @resultados ORDER BY id_lote;
END;
GO

/* =========================================================================
   7. SP: Gerar alertas periódicos (validade e excesso de alertas/fornecedor)
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_GerarAlertas
AS
BEGIN
    SET NOCOUNT ON;

    -- A) Validade inferior a 7 dias (prioridade média)
    INSERT INTO dbo.ALERTA (id_lote, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        l.id_lote,
        'media',
        dbo.fn_ClassificarAlerta('media', 'validade_7_dias'),
        CONCAT('Validade inferior a 7 dias (expira em ', CONVERT(VARCHAR(10), l.data_validade, 120), ')'),
        'activo'
    FROM dbo.LOTE l
    WHERE l.estado = 'disponivel'
      AND DATEDIFF(DAY, CAST(GETDATE() AS DATE), l.data_validade) < 7
      AND NOT EXISTS (
          SELECT 1 FROM dbo.ALERTA a
          WHERE a.id_lote = l.id_lote AND a.estado = 'activo' AND a.motivo LIKE 'Validade inferior a 7%'
      );

    -- B) Validade entre 7 e 30 dias (prioridade baixa / atenção)
    INSERT INTO dbo.ALERTA (id_lote, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        l.id_lote,
        'baixa',
        dbo.fn_ClassificarAlerta('baixa', 'validade_30_dias'),
        CONCAT('Validade inferior a 30 dias (expira em ', CONVERT(VARCHAR(10), l.data_validade, 120), ')'),
        'activo'
    FROM dbo.LOTE l
    WHERE l.estado = 'disponivel'
      AND DATEDIFF(DAY, CAST(GETDATE() AS DATE), l.data_validade) BETWEEN 7 AND 30
      AND NOT EXISTS (
          SELECT 1 FROM dbo.ALERTA a
          WHERE a.id_lote = l.id_lote AND a.estado = 'activo' AND a.motivo LIKE 'Validade inferior a 30%'
      );

    -- C) Mais de 5 alertas do mesmo fornecedor no mês atual (prioridade baixa)
    INSERT INTO dbo.ALERTA (id_lote, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        MAX(l.id_lote),
        'baixa',
        dbo.fn_ClassificarAlerta('baixa', 'excesso_alertas'),
        CONCAT('Fornecedor com ', COUNT(*), ' alertas neste mes'),
        'activo'
    FROM dbo.ALERTA a
    INNER JOIN dbo.LOTE l ON l.id_lote = a.id_lote
    WHERE MONTH(a.data_hora_geracao) = MONTH(GETDATE())
      AND YEAR(a.data_hora_geracao) = YEAR(GETDATE())
    GROUP BY l.id_empresa_origem
    HAVING COUNT(*) > 5
       AND NOT EXISTS (
           SELECT 1 FROM dbo.ALERTA a2
           INNER JOIN dbo.LOTE l2 ON l2.id_lote = a2.id_lote
           WHERE l2.id_empresa_origem = l.id_empresa_origem
             AND a2.motivo LIKE 'Fornecedor com % alertas neste mes'
       );
END;
GO
