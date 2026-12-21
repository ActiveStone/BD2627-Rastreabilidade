USE RastreabilidadeBD;
GO

/* =========================================================================
   1. FUNÇÃO: Calcular o hash SHA-256 de um bloco
   Concatena os dados num formato fixo (separados por '|') e usa VARCHAR
   para garantir que a codificação em bytes é sempre idêntica ao selar e validar.
   ========================================================================= */
CREATE OR ALTER FUNCTION dbo.fn_CalcularHashBloco
(
    @id_lote INT,
    @id_evento INT,
    @tipo_evento VARCHAR(30),
    @id_entidade INT,               -- id_empresa ou id_loja responsável
    @localizacao NVARCHAR(150),
    @data_hora DATETIME2,
    @temperatura DECIMAL(5,2),
    @hash_anterior CHAR(64),
    @valor_aleatorio BIGINT
)
RETURNS CHAR(64)
AS
BEGIN
    DECLARE @payload VARCHAR(MAX);
    DECLARE @temp_str VARCHAR(20);
    DECLARE @data_str VARCHAR(30);

    -- Formato fixo: ISO 8601 com milissegundos
    SET @data_str = CONVERT(VARCHAR(30), @data_hora, 126);
    -- Se a temperatura for NULL, usa string fixa 'NULL'
    SET @temp_str = ISNULL(CONVERT(VARCHAR(20), CAST(@temperatura AS DECIMAL(5,2))), 'NULL');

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
   2. FUNÇÃO: Classificar o nível de gravidade de um alerta 
   ========================================================================= */
CREATE OR ALTER FUNCTION dbo.fn_ClassificarAlerta
(
    @prioridade VARCHAR(10),
    @tipo_anomalia VARCHAR(50)
)
RETURNS INT
AS
BEGIN
    -- 1=Conforme, 2=Atenção, 3=Grave, 4=Crítico
    IF @tipo_anomalia IN ('recolha', 'cadeia_comprometida', 'quebra_frio_grave')
        RETURN 4;
    IF @prioridade = 'alta' OR @tipo_anomalia IN ('quebra_frio_moderada', 'atraso_24h')
        RETURN 3;
    IF @prioridade = 'media' OR @tipo_anomalia IN ('validade_30_dias', 'atraso_moderado')
        RETURN 2;

    RETURN 1;
END;
GO

/* =========================================================================
   3. STORED PROCEDURE: Registar Evento e Selar Bloco no BookLedger
   Garante atomicidade (transação única) e concorrência (UPDLOCK, HOLDLOCK)
   para que dois eventos simultâneos do mesmo lote não apontem para o mesmo hash.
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

        -- 1. Inserir o evento
        INSERT INTO EVENTO (
            id_lote, ordem, id_empresa, id_loja, id_utilizador,
            id_evento_corrigido, tipo_evento, data_hora,
            localizacao, latitude, longitude, temperatura, observacoes
        )
        VALUES (
            @id_lote, @ordem, @id_empresa, @id_loja, @id_utilizador,
            @id_evento_corrigido, @tipo_evento, @data_hora,
            @localizacao, @latitude, @longitude, @temperatura, @observacoes
        );

        SET @novo_id_evento = SCOPE_IDENTITY();

        -- 2. Obter o hash do último bloco deste lote (com bloqueio para evitar corridas)
        SELECT TOP 1 @hash_anterior = hash_actual
        FROM BLOCOLEDGER WITH (UPDLOCK, HOLDLOCK)
        WHERE id_lote = @id_lote
        ORDER BY id_bloco DESC;

        -- Se for o primeiro bloco do lote (bloco génese), usa 64 zeros
        IF @hash_anterior IS NULL
            SET @hash_anterior = REPLICATE('0', 64);

        -- 3. Gerar nonce aleatório
        SET @nonce = ABS(CHECKSUM(NEWID()));

        -- 4. Calcular hash SHA-256
        SET @hash_actual = dbo.fn_CalcularHashBloco(
            @id_lote, @novo_id_evento, @tipo_evento, @id_entidade,
            @localizacao, @data_hora, @temperatura, @hash_anterior, @nonce
        );

        -- 5. Inserir bloco no BookLedger
        INSERT INTO BLOCOLEDGER (
            id_evento, id_lote, hash_anterior, hash_actual, valor_aleatorio
        )
        VALUES (
            @novo_id_evento, @id_lote, @hash_anterior, @hash_actual, @nonce
        );

        SET @novo_id_bloco = SCOPE_IDENTITY();

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

/* =========================================================================
   4. STORED PROCEDURE: Validar a cadeia de um lote específico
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
        FROM BLOCOLEDGER b
        INNER JOIN EVENTO e ON e.id_evento = b.id_evento
        WHERE b.id_lote = @id_lote
        ORDER BY b.id_bloco ASC;

    OPEN cur_blocos;
    FETCH NEXT FROM cur_blocos INTO
        @id_bloco, @id_evento, @tipo_evento, @id_entidade,
        @localizacao, @data_hora, @temperatura, @hash_anterior, @hash_actual, @nonce;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        -- Verificar encadeamento
        IF @hash_anterior <> @hash_esperado
        BEGIN
            SET @resultado = 'encadeamento_quebrado';
            SET @id_bloco_falha = @id_bloco;
            BREAK;
        END;

        -- Recalcular hash com os dados atuais do evento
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

    -- Registar auditoria da validação
    INSERT INTO AUDITORIAVALIDACAO (id_utilizador, id_lote, resultado, id_bloco_falha)
    VALUES (@id_utilizador, @id_lote, @resultado, @id_bloco_falha);
END;
GO