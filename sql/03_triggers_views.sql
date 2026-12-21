USE RastreabilidadeBD;
GO

/* =========================================================================
   1. TRIGGERS DE IMUTABILIDADE (BookLedger e Eventos)
   Impedem qualquer UPDATE ou DELETE para garantir o histórico inalterável.
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_BlocoLedger_Imutavel
ON dbo.BLOCOLEDGER
INSTEAD OF UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    RAISERROR('Operacao nao permitida: a tabela BLOCOLEDGER e imutavel (nao pode alterar nem apagar blocos).', 16, 1);
    ROLLBACK TRANSACTION;
END;
GO

CREATE OR ALTER TRIGGER dbo.trg_Evento_Imutavel
ON dbo.EVENTO
INSTEAD OF UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    RAISERROR('Operacao nao permitida: a tabela EVENTO e imutavel. Para corrigir um erro, registe um novo evento do tipo Correcao.', 16, 1);
    ROLLBACK TRANSACTION;
END;
GO

/* =========================================================================
   2. TRIGGER: Bloquear venda de lotes com estado 'recolhido'
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_Venda_BloquearRecolhido
ON dbo.VENDA
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    IF EXISTS (
        SELECT 1
        FROM inserted i
        INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
        WHERE l.estado = 'recolhido'
    )
    BEGIN
        RAISERROR('Venda bloqueada: nao e possivel vender produtos de um lote com estado recolhido.', 16, 1);
        ROLLBACK TRANSACTION;
    END;
END;
GO

/* =========================================================================
   3. TRIGGER: Gerar alertas automáticos ao inserir eventos
   - Quebra da cadeia de frio (temperatura fora de [temp_min, temp_max])
   - Recolha de lote (atualiza estado do lote para 'recolhido' e cria alerta crítico)
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_Evento_AlertasAutomaticos
ON dbo.EVENTO
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    -- A) Se for um evento de Recolha: marca o lote como 'recolhido' e cria alerta crítico (nível 4)
    UPDATE l
    SET l.estado = 'recolhido'
    FROM dbo.LOTE l
    INNER JOIN inserted i ON i.id_lote = l.id_lote
    WHERE i.tipo_evento = 'Recolha';

    INSERT INTO dbo.ALERTA (id_lote, id_evento, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        i.id_lote,
        i.id_evento,
        'alta',
        dbo.fn_ClassificarAlerta('alta', 'recolha'),
        CONCAT('Lote recolhido: ', COALESCE(i.observacoes, 'evento de recolha registado')),
        'activo'
    FROM inserted i
    WHERE i.tipo_evento = 'Recolha';

    -- B) Quebra da cadeia de frio (temperatura fora do intervalo do produto)
    INSERT INTO dbo.ALERTA (id_lote, id_evento, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        i.id_lote,
        i.id_evento,
        CASE
            WHEN ABS(
                CASE
                    WHEN i.temperatura > p.temp_max THEN i.temperatura - p.temp_max
                    ELSE p.temp_min - i.temperatura
                END
            ) > 3.0 THEN 'alta'
            ELSE 'media'
        END,
        CASE
            WHEN ABS(
                CASE
                    WHEN i.temperatura > p.temp_max THEN i.temperatura - p.temp_max
                    ELSE p.temp_min - i.temperatura
                END
            ) > 3.0 THEN dbo.fn_ClassificarAlerta('alta', 'quebra_frio_grave')
            ELSE dbo.fn_ClassificarAlerta('media', 'quebra_frio_moderada')
        END,
        CONCAT(
            'Quebra de frio: ', CAST(i.temperatura AS VARCHAR(10)), ' C (esperado: ',
            CAST(p.temp_min AS VARCHAR(10)), ' a ', CAST(p.temp_max AS VARCHAR(10)), ' C)'
        ),
        'activo'
    FROM inserted i
    INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
    INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
    WHERE i.temperatura IS NOT NULL
      AND (i.temperatura < p.temp_min OR i.temperatura > p.temp_max);
END;
GO

/* =========================================================================
   4. VISTAS (VIEWS) PRINCIPAIS
   ========================================================================= */

-- Últimos 5 lotes registados
CREATE OR ALTER VIEW dbo.vw_Ultimos5Lotes AS
SELECT TOP 5
    l.id_lote,
    l.codigo_lote,
    p.nome AS produto,
    e.nome AS fornecedor_origem,
    l.data_producao,
    l.data_validade,
    l.quantidade_inicial,
    l.estado
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
INNER JOIN dbo.EMPRESA e ON e.id_empresa = l.id_empresa_origem
ORDER BY l.id_lote DESC;
GO

-- Alertas ativos (ordenados por gravidade e data)
CREATE OR ALTER VIEW dbo.vw_AlertasAtivos AS
SELECT
    a.id_alerta,
    l.codigo_lote,
    p.nome AS produto,
    a.prioridade,
    a.nivel_gravidade,
    a.motivo,
    a.data_hora_geracao
FROM dbo.ALERTA a
INNER JOIN dbo.LOTE l ON l.id_lote = a.id_lote
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
WHERE a.estado = 'activo';
GO

-- Stock estimado por lote (quantidade inicial menos total vendido)
CREATE OR ALTER VIEW dbo.vw_StockPorLote AS
SELECT
    l.id_lote,
    l.codigo_lote,
    p.nome AS produto,
    l.quantidade_inicial,
    ISNULL(SUM(v.quantidade), 0) AS total_vendido,
    l.quantidade_inicial - ISNULL(SUM(v.quantidade), 0) AS stock_disponivel,
    l.estado
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
LEFT JOIN dbo.VENDA v ON v.id_lote = l.id_lote
GROUP BY l.id_lote, l.codigo_lote, p.nome, l.quantidade_inicial, l.estado;
GO

-- Rastreabilidade completa de cada lote
CREATE OR ALTER VIEW dbo.vw_RastreabilidadeLote AS
SELECT
    l.codigo_lote,
    p.nome AS produto,
    ev.id_evento,
    ev.ordem,
    ev.tipo_evento,
    ev.data_hora,
    COALESCE(em.nome, lj.cidade) AS entidade_responsavel,
    ev.localizacao,
    ev.temperatura,
    ev.observacoes,
    bl.id_bloco,
    bl.hash_anterior,
    bl.hash_actual
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
INNER JOIN dbo.EVENTO ev ON ev.id_lote = l.id_lote
LEFT JOIN dbo.EMPRESA em ON em.id_empresa = ev.id_empresa
LEFT JOIN dbo.LOJA lj ON lj.id_loja = ev.id_loja
LEFT JOIN dbo.BLOCOLEDGER bl ON bl.id_evento = ev.id_evento;
GO

/* =========================================================================
   5. ÍNDICES (desempenho nas pesquisas mais frequentes)
   ========================================================================= */
CREATE INDEX IX_EVENTO_Lote_Data ON dbo.EVENTO (id_lote, data_hora);
CREATE INDEX IX_BLOCOLEDGER_Lote ON dbo.BLOCOLEDGER (id_lote, id_bloco);
CREATE INDEX IX_ALERTA_Estado_Nivel ON dbo.ALERTA (estado, nivel_gravidade DESC);
CREATE INDEX IX_VENDA_Lote ON dbo.VENDA (id_lote);
CREATE INDEX IX_VENDA_Loja ON dbo.VENDA (id_loja);
GO