USE RastreabilidadeBD;
GO

/* =========================================================================
   1. TRIGGERS DE IMUTABILIDADE (BookLedger e Eventos)
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_BlocoLedger_Imutavel
ON dbo.BLOCOLEDGER
INSTEAD OF UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    RAISERROR('Operacao nao permitida: BLOCOLEDGER e imutavel.', 16, 1);
    ROLLBACK TRANSACTION;
END;
GO

CREATE OR ALTER TRIGGER dbo.trg_Evento_Imutavel
ON dbo.EVENTO
INSTEAD OF UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    RAISERROR('Operacao nao permitida: EVENTO e imutavel. Registe um evento de Correcao.', 16, 1);
    ROLLBACK TRANSACTION;
END;
GO

/* =========================================================================
   2. TRIGGER: Validação de vendas (RF06)
      1) Recusar lote recolhido
      2) Recusar lote fora de validade
      3) Recusar se a loja não registou receção desse lote
      4) Recusar quantidade superior ao stock disponível
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_Venda_BloquearRecolhido
ON dbo.VENDA
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    -- 1. Recusar lote recolhido
    IF EXISTS (
        SELECT 1
        FROM inserted i
        INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
        WHERE l.estado = 'recolhido'
    )
    BEGIN
        RAISERROR('Venda bloqueada: nao e possivel vender um lote recolhido.', 16, 1);
        ROLLBACK TRANSACTION;
        RETURN;
    END;

    -- 2. Recusar lote fora do prazo de validade
    IF EXISTS (
        SELECT 1
        FROM inserted i
        INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
        WHERE CAST(i.data_hora AS DATE) > l.data_validade
    )
    BEGIN
        RAISERROR('Venda bloqueada: lote fora do prazo de validade.', 16, 1);
        ROLLBACK TRANSACTION;
        RETURN;
    END;

    -- 3. Recusar venda em loja que não recebeu o lote
    IF EXISTS (
        SELECT 1
        FROM inserted i
        WHERE NOT EXISTS (
            SELECT 1
            FROM dbo.EVENTO e
            WHERE e.id_lote = i.id_lote
              AND e.id_loja = i.id_loja
              AND e.tipo_evento = 'Recepcao'
        )
    )
    BEGIN
        RAISERROR('Venda bloqueada: a loja nao registou a rececao deste lote.', 16, 1);
        ROLLBACK TRANSACTION;
        RETURN;
    END;

    -- 4. Recusar venda superior ao stock disponível
    IF EXISTS (
        SELECT 1
        FROM inserted i
        INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
        WHERE (SELECT ISNULL(SUM(v.quantidade), 0) FROM dbo.VENDA v WHERE v.id_lote = l.id_lote)
              > l.quantidade_inicial
    )
    BEGIN
        RAISERROR('Venda bloqueada: quantidade superior ao stock disponivel do lote.', 16, 1);
        ROLLBACK TRANSACTION;
    END;
END;
GO

/* =========================================================================
   3. TRIGGER: Alertas automáticos ao inserir eventos
      - Recolha: marca lote 'recolhido' e cria alerta crítico (nível 4)
      - Quebra de frio: mais de 30 minutos consecutivos fora de [temp_min, temp_max]
      - Atraso > 24h entre eventos de produto perecível
   ========================================================================= */
CREATE OR ALTER TRIGGER dbo.trg_Evento_AlertasAutomaticos
ON dbo.EVENTO
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    -- A) Recolha de lote
    UPDATE l
    SET l.estado = 'recolhido'
    FROM dbo.LOTE l
    INNER JOIN inserted i ON i.id_lote = l.id_lote
    WHERE i.tipo_evento = 'Recolha';

    INSERT INTO dbo.ALERTA (id_lote, id_evento, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        i.id_lote, i.id_evento, 'alta',
        dbo.fn_ClassificarAlerta('alta', 'recolha'),
        CONCAT('Lote recolhido: ', COALESCE(i.observacoes, 'recolha registada')),
        'activo'
    FROM inserted i
    WHERE i.tipo_evento = 'Recolha';

    -- B) Quebra da cadeia de frio (> 30 minutos fora de [temp_min, temp_max])
    INSERT INTO dbo.ALERTA (id_lote, id_evento, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        i.id_lote,
        i.id_evento,
        'alta',
        CASE
            WHEN (i.temperatura > p.temp_max + 3 OR i.temperatura < p.temp_min - 3)
            THEN dbo.fn_ClassificarAlerta('alta', 'quebra_frio_grave')
            ELSE dbo.fn_ClassificarAlerta('alta', 'quebra_frio_moderada')
        END,
        CONCAT('Quebra de frio (>30 min): ', CAST(i.temperatura AS VARCHAR(10)), ' C (esperado: ',
               CAST(p.temp_min AS VARCHAR(10)), ' a ', CAST(p.temp_max AS VARCHAR(10)), ' C)'),
        'activo'
    FROM inserted i
    INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
    INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
    WHERE i.temperatura IS NOT NULL
      AND (i.temperatura < p.temp_min OR i.temperatura > p.temp_max)
      AND EXISTS (
          SELECT 1
          FROM dbo.EVENTO ant
          WHERE ant.id_lote = i.id_lote
            AND ant.data_hora < i.data_hora
            AND ant.temperatura IS NOT NULL
            AND (ant.temperatura < p.temp_min OR ant.temperatura > p.temp_max)
            AND DATEDIFF(MINUTE, ant.data_hora, i.data_hora) > 30
            AND NOT EXISTS (
                SELECT 1
                FROM dbo.EVENTO meio
                WHERE meio.id_lote = i.id_lote
                  AND meio.data_hora > ant.data_hora
                  AND meio.data_hora < i.data_hora
                  AND meio.temperatura BETWEEN p.temp_min AND p.temp_max
            )
      );

    -- C) Atraso > 24h em produto perecível (prazo <= 30 dias)
    INSERT INTO dbo.ALERTA (id_lote, id_evento, prioridade, nivel_gravidade, motivo, estado)
    SELECT
        i.id_lote,
        i.id_evento,
        'media',
        dbo.fn_ClassificarAlerta('media', 'atraso_24h'),
        'Atraso superior a 24h entre eventos de produto perecivel',
        'activo'
    FROM inserted i
    INNER JOIN dbo.LOTE l ON l.id_lote = i.id_lote
    INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
    WHERE p.prazo_validade_dias <= 30
      AND DATEDIFF(HOUR,
            (SELECT MAX(e.data_hora) FROM dbo.EVENTO e
             WHERE e.id_lote = i.id_lote AND e.id_evento <> i.id_evento AND e.data_hora <= i.data_hora),
            i.data_hora) > 24;
END;
GO

/* =========================================================================
   4. VISTAS (VIEWS) - Secção 8 do enunciado
   ========================================================================= */

-- 4.1 Cinco últimos lotes registados
CREATE OR ALTER VIEW dbo.vw_Ultimos5Lotes AS
SELECT TOP 5
    l.id_lote, l.codigo_lote, p.ean, p.nome AS produto,
    e.nome AS fornecedor_origem, l.data_producao, l.data_validade,
    l.quantidade_inicial, l.estado
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
INNER JOIN dbo.EMPRESA e ON e.id_empresa = l.id_empresa_origem
ORDER BY l.id_lote DESC;
GO

-- 4.2 Produtos por loja
CREATE OR ALTER VIEW dbo.vw_ProdutosPorLoja AS
SELECT
    lj.id_loja, lj.codigo_interno AS codigo_loja, lj.cidade AS loja_cidade,
    p.ean, p.nome AS produto, p.categoria,
    l.codigo_lote, l.data_validade, l.estado AS estado_lote,
    COUNT(v.id_venda) AS num_vendas,
    SUM(v.quantidade) AS quantidade_vendida,
    SUM(v.quantidade * v.preco_unitario) AS receita_total
FROM dbo.LOJA lj
INNER JOIN dbo.VENDA v ON v.id_loja = lj.id_loja
INNER JOIN dbo.LOTE l ON l.id_lote = v.id_lote
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
GROUP BY
    lj.id_loja, lj.codigo_interno, lj.cidade,
    p.ean, p.nome, p.categoria, l.codigo_lote, l.data_validade, l.estado;
GO

-- 4.3 Alertas ativos
CREATE OR ALTER VIEW dbo.vw_AlertasAtivos AS
SELECT
    a.id_alerta, a.id_lote, l.codigo_lote, l.id_empresa_origem,
    p.nome AS produto, a.prioridade, a.nivel_gravidade,
    a.motivo, a.data_hora_geracao
FROM dbo.ALERTA a
INNER JOIN dbo.LOTE l ON l.id_lote = a.id_lote
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
WHERE a.estado = 'activo';
GO

-- 4.4 Stock disponível por lote
CREATE OR ALTER VIEW dbo.vw_StockPorLote AS
SELECT
    l.id_lote, l.codigo_lote, p.nome AS produto, l.data_validade,
    DATEDIFF(DAY, CAST(GETDATE() AS DATE), l.data_validade) AS dias_ate_validade,
    l.quantidade_inicial,
    ISNULL(SUM(v.quantidade), 0) AS total_vendido,
    l.quantidade_inicial - ISNULL(SUM(v.quantidade), 0) AS stock_disponivel,
    l.estado
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
LEFT JOIN dbo.VENDA v ON v.id_lote = l.id_lote
GROUP BY l.id_lote, l.codigo_lote, p.nome, l.data_validade, l.quantidade_inicial, l.estado;
GO

-- 4.5 Classificação dos fornecedores
CREATE OR ALTER VIEW dbo.vw_ClassificacaoFornecedores AS
SELECT
    e.id_empresa, e.nome AS empresa, e.pais,
    COUNT(DISTINCT l.id_lote) AS total_lotes,
    COUNT(DISTINCT c.id_certificacao) AS certificacoes_validas,
    COUNT(DISTINCT a.id_alerta) AS total_alertas,
    COUNT(DISTINCT CASE WHEN a.nivel_gravidade >= 3 THEN a.id_alerta END) AS alertas_graves_criticos,
    CASE
        WHEN COUNT(DISTINCT CASE WHEN a.nivel_gravidade = 4 THEN a.id_alerta END) >= 2 THEN 'Critico'
        WHEN COUNT(DISTINCT CASE WHEN a.nivel_gravidade >= 3 THEN a.id_alerta END) >= 1 THEN 'Atencao'
        ELSE 'Conforme'
    END AS classificacao
FROM dbo.EMPRESA e
LEFT JOIN dbo.LOTE l ON l.id_empresa_origem = e.id_empresa
LEFT JOIN dbo.CERTIFICACAO c ON c.id_empresa = e.id_empresa AND c.data_validade >= CAST(GETDATE() AS DATE)
LEFT JOIN dbo.ALERTA a ON a.id_lote = l.id_lote
GROUP BY e.id_empresa, e.nome, e.pais;
GO

-- 4.6 Rastreabilidade de cada lote
CREATE OR ALTER VIEW dbo.vw_RastreabilidadeLote AS
SELECT
    l.id_lote, l.codigo_lote, p.ean, p.nome AS produto,
    ev.id_evento, ev.ordem, ev.tipo_evento, ev.data_hora,
    COALESCE(em.nome, lj.codigo_interno + ' - ' + lj.cidade) AS entidade_responsavel,
    ev.localizacao, ev.temperatura, ev.observacoes,
    bl.id_bloco, bl.hash_anterior, bl.hash_actual
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
INNER JOIN dbo.EVENTO ev ON ev.id_lote = l.id_lote
LEFT JOIN dbo.EMPRESA em ON em.id_empresa = ev.id_empresa
LEFT JOIN dbo.LOJA lj ON lj.id_loja = ev.id_loja
LEFT JOIN dbo.BLOCOLEDGER bl ON bl.id_evento = ev.id_evento;
GO

-- 4.7 Estado das cadeias (última validação de cada lote)
CREATE OR ALTER VIEW dbo.vw_EstadoCadeias AS
SELECT
    l.id_lote, l.codigo_lote, p.nome AS produto, l.estado AS estado_lote,
    (SELECT COUNT(*) FROM dbo.BLOCOLEDGER b WHERE b.id_lote = l.id_lote) AS total_blocos,
    av.data_hora AS ultima_validacao,
    ISNULL(av.resultado, 'nao_validada') AS estado_cadeia,
    av.id_bloco_falha
FROM dbo.LOTE l
INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
LEFT JOIN dbo.AUDITORIAVALIDACAO av
    ON av.id_validacao = (
        SELECT MAX(a2.id_validacao) FROM dbo.AUDITORIAVALIDACAO a2 WHERE a2.id_lote = l.id_lote
    );
GO

/* =========================================================================
   5. ÍNDICES (os 6 essenciais para as consultas mais frequentes)
   ========================================================================= */
CREATE INDEX IX_EVENTO_Lote_Data ON dbo.EVENTO (id_lote, data_hora);
CREATE INDEX IX_BLOCOLEDGER_Lote ON dbo.BLOCOLEDGER (id_lote, id_bloco);
CREATE INDEX IX_ALERTA_Estado_Nivel ON dbo.ALERTA (estado, nivel_gravidade DESC);
CREATE INDEX IX_VENDA_Lote ON dbo.VENDA (id_lote);
CREATE INDEX IX_VENDA_Loja ON dbo.VENDA (id_loja);
CREATE INDEX IX_LOTE_Produto ON dbo.LOTE (id_produto);
GO
