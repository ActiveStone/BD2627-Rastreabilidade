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
   - Valida pertença à empresa/loja (operador e gestor_loja)
   - Valida correção apenas sobre eventos da própria empresa
   - Impede data do evento anterior à data de produção do lote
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

    -- Validar permissões por entidade do utilizador
    DECLARE @u_perfil VARCHAR(20), @u_emp INT, @u_loja INT;
    SELECT @u_perfil = perfil, @u_emp = id_empresa, @u_loja = id_loja
    FROM dbo.UTILIZADOR
    WHERE id_utilizador = @id_utilizador;

    IF @u_perfil = 'operador' AND (@id_empresa IS NULL OR @id_empresa <> @u_emp OR @id_loja IS NOT NULL)
        THROW 50001, 'Operador so pode registar eventos em nome da sua propria empresa.', 1;

    IF @u_perfil = 'operador' AND @tipo_evento = 'Correcao'
       AND NOT EXISTS (SELECT 1 FROM dbo.EVENTO WHERE id_evento = @id_evento_corrigido AND id_empresa = @u_emp)
        THROW 50002, 'Operador so pode corrigir eventos da sua propria empresa.', 1;

    IF @u_perfil = 'gestor_loja' AND (@id_loja IS NULL OR @id_loja <> @u_loja OR @id_empresa IS NOT NULL)
        THROW 50003, 'Gestor de loja so pode registar eventos em nome da sua propria loja.', 1;

    IF EXISTS (SELECT 1 FROM dbo.LOTE WHERE id_lote = @id_lote AND CAST(@data_hora AS DATE) < data_producao)
        THROW 50004, 'A data do evento nao pode ser anterior a data de producao do lote.', 1;

    DECLARE @id_entidade INT = COALESCE(@id_empresa, @id_loja);
    DECLARE @hash_anterior CHAR(64);
    DECLARE @hash_actual CHAR(64);
    DECLARE @nonce BIGINT;
    DECLARE @iniciou_tran BIT = 0;

    BEGIN TRY
        IF @@TRANCOUNT = 0
        BEGIN
            BEGIN TRANSACTION;
            SET @iniciou_tran = 1;
        END;

        IF @ordem IS NULL
            SELECT @ordem = ISNULL(MAX(ordem), 0) + 1
            FROM dbo.EVENTO WITH (UPDLOCK, HOLDLOCK)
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

        -- Último bloco do lote (com bloqueio contra inserções simultâneas)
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

        IF @iniciou_tran = 1
            COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @iniciou_tran = 1 AND @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

/* =========================================================================
   4. SP: Registar Venda (valida recolha, validade, receção e stock via trigger,
      sela o evento 'Venda' no BookLedger e marca o lote como 'esgotado' se = 0)
   ========================================================================= */
CREATE OR ALTER PROCEDURE dbo.sp_RegistarVenda
    @id_loja INT,
    @id_lote INT,
    @id_utilizador INT,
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

    DECLARE @local_loja NVARCHAR(150);
    SELECT @local_loja = codigo_interno + ' - ' + cidade
    FROM dbo.LOJA
    WHERE id_loja = @id_loja;

    DECLARE @ev_id INT, @bl_id INT;
    DECLARE @obs NVARCHAR(255) = CONCAT(
        'Venda de ', CAST(@quantidade AS VARCHAR(20)),
        ' a ', CAST(@preco_unitario AS VARCHAR(20)), ' EUR'
    );

    BEGIN TRY
        BEGIN TRANSACTION;

        -- O trigger trg_Venda_BloquearRecolhido valida recolha, validade, receção e stock
        INSERT INTO dbo.VENDA (id_loja, id_lote, data_hora, quantidade, preco_unitario)
        VALUES (@id_loja, @id_lote, @data_hora, @quantidade, @preco_unitario);

        SET @novo_id_venda = SCOPE_IDENTITY();

        -- Selar o evento de Venda no BookLedger na mesma transação
        EXEC dbo.sp_RegistarEventoComBloco
            @id_lote = @id_lote,
            @id_loja = @id_loja,
            @id_utilizador = @id_utilizador,
            @tipo_evento = 'Venda',
            @data_hora = @data_hora,
            @localizacao = @local_loja,
            @observacoes = @obs,
            @novo_id_evento = @ev_id OUTPUT,
            @novo_id_bloco = @bl_id OUTPUT;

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
   - Deteta adulteração de dados (incluindo mudança de lote do evento)
   - Deteta encadeamento quebrado e eventos sem bloco correspondente (ex.: último bloco apagado)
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
    DECLARE @id_bloco INT, @id_evento INT, @ev_id_lote INT, @tipo_evento VARCHAR(30);
    DECLARE @id_entidade INT, @localizacao NVARCHAR(150), @data_hora DATETIME2;
    DECLARE @temperatura DECIMAL(5,2), @hash_anterior CHAR(64), @hash_actual CHAR(64);
    DECLARE @nonce BIGINT, @hash_recalculado CHAR(64);

    SET @resultado = 'valida';
    SET @id_bloco_falha = NULL;

    DECLARE cur_blocos CURSOR LOCAL FAST_FORWARD FOR
        SELECT
            b.id_bloco, b.id_evento, e.id_lote, e.tipo_evento,
            COALESCE(e.id_empresa, e.id_loja), e.localizacao,
            e.data_hora, e.temperatura, b.hash_anterior, b.hash_actual, b.valor_aleatorio
        FROM dbo.BLOCOLEDGER b
        INNER JOIN dbo.EVENTO e ON e.id_evento = b.id_evento
        WHERE b.id_lote = @id_lote
        ORDER BY b.id_bloco ASC;

    OPEN cur_blocos;
    FETCH NEXT FROM cur_blocos INTO
        @id_bloco, @id_evento, @ev_id_lote, @tipo_evento, @id_entidade,
        @localizacao, @data_hora, @temperatura, @hash_anterior, @hash_actual, @nonce;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        -- Verificar se o evento foi movido para outro lote
        IF @ev_id_lote <> @id_lote
        BEGIN
            SET @resultado = 'cadeia_comprometida';
            SET @id_bloco_falha = @id_bloco;
            BREAK;
        END;

        -- Verificar encadeamento de hashes
        IF @hash_anterior <> @hash_esperado
        BEGIN
            SET @resultado = 'encadeamento_quebrado';
            SET @id_bloco_falha = @id_bloco;
            BREAK;
        END;

        -- Recalcular hash usando o id_lote atual do evento
        SET @hash_recalculado = dbo.fn_CalcularHashBloco(
            @ev_id_lote, @id_evento, @tipo_evento, @id_entidade,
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
            @id_bloco, @id_evento, @ev_id_lote, @tipo_evento, @id_entidade,
            @localizacao, @data_hora, @temperatura, @hash_anterior, @hash_actual, @nonce;
    END;

    CLOSE cur_blocos;
    DEALLOCATE cur_blocos;

    -- Verificar se existem eventos deste lote sem bloco correspondente (ex.: último bloco apagado)
    IF @resultado = 'valida' AND EXISTS (
        SELECT 1
        FROM dbo.EVENTO e
        LEFT JOIN dbo.BLOCOLEDGER b ON b.id_evento = e.id_evento
        WHERE e.id_lote = @id_lote
          AND (b.id_bloco IS NULL OR b.id_lote <> e.id_lote)
    )
    BEGIN
        SET @resultado = 'encadeamento_quebrado';
    END;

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
