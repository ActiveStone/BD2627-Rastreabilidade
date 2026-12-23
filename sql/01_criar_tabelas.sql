USE master;
GO

-- Recriar a base de dados de raiz de forma segura (RNF06 - Reprodutibilidade)
IF DB_ID('RastreabilidadeBD') IS NOT NULL
BEGIN
    ALTER DATABASE RastreabilidadeBD SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE RastreabilidadeBD;
END;
GO

CREATE DATABASE RastreabilidadeBD;
GO

USE RastreabilidadeBD;
GO

CREATE TABLE PRODUTO
(
    id_produto INT IDENTITY(1,1) NOT NULL,
    ean VARCHAR(13) NOT NULL,
    nome NVARCHAR(100) NOT NULL,
    categoria NVARCHAR(50) NOT NULL,
    descricao NVARCHAR(255) NULL,
    unidade VARCHAR(20) NOT NULL,
    prazo_validade_dias INT NOT NULL,
    condicoes_conserva NVARCHAR(255) NOT NULL,
    temp_min DECIMAL(5,2) NOT NULL,
    temp_max DECIMAL(5,2) NOT NULL,

    CONSTRAINT PK_PRODUTO PRIMARY KEY (id_produto),
    CONSTRAINT UQ_PRODUTO_EAN UNIQUE (ean),
    CONSTRAINT CK_PRODUTO_UNIDADE CHECK (unidade IN ('kg', 'un', 'emb')),
    CONSTRAINT CK_PRODUTO_PRAZO CHECK (prazo_validade_dias > 0),
    CONSTRAINT CK_PRODUTO_TEMP CHECK (temp_min <= temp_max)
);

CREATE TABLE EMPRESA
(
    id_empresa INT IDENTITY(1,1) NOT NULL,
    gln VARCHAR(13) NOT NULL,
    nome NVARCHAR(100) NOT NULL,
    nif VARCHAR(20) NOT NULL,
    tipo_empresa VARCHAR(30) NOT NULL,
    pais NVARCHAR(50) NOT NULL,
    morada NVARCHAR(200) NOT NULL,
    cidade NVARCHAR(50) NULL,

    CONSTRAINT PK_EMPRESA PRIMARY KEY (id_empresa),
    CONSTRAINT UQ_EMPRESA_GLN UNIQUE (gln),
    CONSTRAINT UQ_EMPRESA_NIF UNIQUE (nif),
    CONSTRAINT CK_EMPRESA_TIPO CHECK (
        tipo_empresa IN ('Produtor', 'Transformador', 'Transportadora', 'Distribuidor', 'Loja')
    )
);

CREATE TABLE CERTIFICACAO
(
    id_certificacao INT IDENTITY(1,1) NOT NULL,
    id_empresa INT NOT NULL,
    tipo VARCHAR(50) NOT NULL,
    organismo_emissor NVARCHAR(100) NOT NULL,
    numero_certificado VARCHAR(50) NOT NULL,
    data_validade DATE NOT NULL,

    CONSTRAINT PK_CERTIFICACAO PRIMARY KEY (id_certificacao),
    CONSTRAINT UQ_CERTIFICACAO_NUMERO UNIQUE (numero_certificado),
    CONSTRAINT FK_CERTIFICACAO_EMPRESA FOREIGN KEY (id_empresa) REFERENCES EMPRESA(id_empresa)
);

CREATE TABLE LOJA
(
    id_loja INT IDENTITY(1,1) NOT NULL,
    codigo_interno VARCHAR(20) NOT NULL,
    gln VARCHAR(13) NOT NULL,
    cidade NVARCHAR(50) NOT NULL,
    nome_responsavel NVARCHAR(100) NOT NULL,

    CONSTRAINT PK_LOJA PRIMARY KEY (id_loja),
    CONSTRAINT UQ_LOJA_CODIGO UNIQUE (codigo_interno),
    CONSTRAINT UQ_LOJA_GLN UNIQUE (gln)
);

CREATE TABLE UTILIZADOR
(
    id_utilizador INT IDENTITY(1,1) NOT NULL,
    username VARCHAR(50) NOT NULL,
    password_hash CHAR(64) NOT NULL,
    perfil VARCHAR(20) NOT NULL,
    notificacoes_ativas BIT NOT NULL DEFAULT 1,
    id_empresa INT NULL,
    id_loja INT NULL,

    CONSTRAINT PK_UTILIZADOR PRIMARY KEY (id_utilizador),
    CONSTRAINT UQ_UTILIZADOR_USERNAME UNIQUE (username),
    CONSTRAINT FK_UTILIZADOR_EMPRESA FOREIGN KEY (id_empresa) REFERENCES EMPRESA(id_empresa),
    CONSTRAINT FK_UTILIZADOR_LOJA FOREIGN KEY (id_loja) REFERENCES LOJA(id_loja),
    CONSTRAINT CK_UTILIZADOR_PERFIL CHECK (
        perfil IN ('administrador', 'operador', 'gestor_loja', 'consumidor')
    ),
    CONSTRAINT CK_UTILIZADOR_ASSOC CHECK (
        (perfil = 'operador' AND id_empresa IS NOT NULL AND id_loja IS NULL) OR
        (perfil = 'gestor_loja' AND id_loja IS NOT NULL AND id_empresa IS NULL) OR
        (perfil IN ('administrador', 'consumidor') AND id_empresa IS NULL AND id_loja IS NULL)
    )
);

CREATE TABLE LOTE
(
    id_lote INT IDENTITY(1,1) NOT NULL,
    codigo_lote VARCHAR(30) NOT NULL,
    id_produto INT NOT NULL,
    id_empresa_origem INT NOT NULL,
    data_producao DATE NOT NULL,
    data_validade DATE NOT NULL,
    quantidade_inicial DECIMAL(10,3) NOT NULL,
    pais_origem NVARCHAR(50) NOT NULL,
    estado VARCHAR(20) NOT NULL DEFAULT 'disponivel',

    CONSTRAINT PK_LOTE PRIMARY KEY (id_lote),
    CONSTRAINT UQ_LOTE_CODIGO UNIQUE (codigo_lote),
    CONSTRAINT FK_LOTE_PRODUTO FOREIGN KEY (id_produto) REFERENCES PRODUTO(id_produto),
    CONSTRAINT FK_LOTE_EMPRESA FOREIGN KEY (id_empresa_origem) REFERENCES EMPRESA(id_empresa),
    CONSTRAINT CK_LOTE_DATAS CHECK (data_validade >= data_producao),
    CONSTRAINT CK_LOTE_QTD CHECK (quantidade_inicial > 0),
    CONSTRAINT CK_LOTE_ESTADO CHECK (estado IN ('disponivel', 'esgotado', 'recolhido'))
);

CREATE TABLE EVENTO
(
    id_evento INT IDENTITY(1,1) NOT NULL,
    id_lote INT NOT NULL,
    ordem INT NULL,
    id_empresa INT NULL,
    id_loja INT NULL,
    id_utilizador INT NOT NULL,
    id_evento_corrigido INT NULL,
    tipo_evento VARCHAR(30) NOT NULL,
    data_hora DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    localizacao NVARCHAR(150) NOT NULL,
    origem NVARCHAR(150) NULL,
    destino NVARCHAR(150) NULL,
    latitude DECIMAL(9,6) NULL,
    longitude DECIMAL(9,6) NULL,
    temperatura DECIMAL(5,2) NULL,
    observacoes NVARCHAR(255) NULL,

    CONSTRAINT PK_EVENTO PRIMARY KEY (id_evento),
    CONSTRAINT FK_EVENTO_LOTE FOREIGN KEY (id_lote) REFERENCES LOTE(id_lote),
    CONSTRAINT FK_EVENTO_EMPRESA FOREIGN KEY (id_empresa) REFERENCES EMPRESA(id_empresa),
    CONSTRAINT FK_EVENTO_LOJA FOREIGN KEY (id_loja) REFERENCES LOJA(id_loja),
    CONSTRAINT FK_EVENTO_UTILIZADOR FOREIGN KEY (id_utilizador) REFERENCES UTILIZADOR(id_utilizador),
    CONSTRAINT FK_EVENTO_CORRIGIDO FOREIGN KEY (id_evento_corrigido) REFERENCES EVENTO(id_evento),
    CONSTRAINT CK_EVENTO_TIPO CHECK (
        tipo_evento IN (
            'Producao', 'Captura', 'Transformacao', 'Transporte',
            'Recepcao', 'Armazenamento', 'Embalamento', 'Expedicao',
            'Venda', 'Recolha', 'Correcao'
        )
    ),
    CONSTRAINT CK_EVENTO_RESPONSAVEL CHECK (
        (id_empresa IS NOT NULL AND id_loja IS NULL) OR
        (id_empresa IS NULL AND id_loja IS NOT NULL)
    ),
    CONSTRAINT CK_EVENTO_CORRECAO CHECK (
        (tipo_evento = 'Correcao' AND id_evento_corrigido IS NOT NULL) OR
        (tipo_evento <> 'Correcao' AND id_evento_corrigido IS NULL)
    ),
    CONSTRAINT CK_EVENTO_LAT CHECK (latitude IS NULL OR (latitude BETWEEN -90 AND 90)),
    CONSTRAINT CK_EVENTO_LON CHECK (longitude IS NULL OR (longitude BETWEEN -180 AND 180))
);

CREATE TABLE DOCUMENTO
(
    id_documento INT IDENTITY(1,1) NOT NULL,
    id_evento INT NOT NULL,
    tipo_documento VARCHAR(50) NOT NULL,
    referencia VARCHAR(50) NOT NULL,
    data_emissao DATE NULL,
    entidade_emissora NVARCHAR(100) NULL,
    hash_ficheiro CHAR(64) NULL,

    CONSTRAINT PK_DOCUMENTO PRIMARY KEY (id_documento),
    CONSTRAINT FK_DOCUMENTO_EVENTO FOREIGN KEY (id_evento) REFERENCES EVENTO(id_evento),
    CONSTRAINT CK_DOCUMENTO_TIPO CHECK (
        tipo_documento IN (
            'GR', 'FT', 'CERT', 'ANL', 'GCA', 'CS', 'CMR', 'CC',
            'BL', 'DAU', 'DSCE', 'NF', 'RASFF', 'CF', 'AWB'
        )
    )
);

CREATE TABLE BLOCOLEDGER
(
    id_bloco INT IDENTITY(1,1) NOT NULL,
    id_evento INT NOT NULL,
    id_lote INT NOT NULL,
    hash_anterior CHAR(64) NOT NULL,
    hash_actual CHAR(64) NOT NULL,
    valor_aleatorio BIGINT NOT NULL,
    data_hora_registo DATETIME2 NOT NULL DEFAULT SYSDATETIME(),

    CONSTRAINT PK_BLOCOLEDGER PRIMARY KEY (id_bloco),
    CONSTRAINT UQ_BLOCOLEDGER_EVENTO UNIQUE (id_evento),
    CONSTRAINT FK_BLOCOLEDGER_EVENTO FOREIGN KEY (id_evento) REFERENCES EVENTO(id_evento),
    CONSTRAINT FK_BLOCOLEDGER_LOTE FOREIGN KEY (id_lote) REFERENCES LOTE(id_lote)
);

CREATE TABLE VENDA
(
    id_venda INT IDENTITY(1,1) NOT NULL,
    id_loja INT NOT NULL,
    id_lote INT NOT NULL,
    data_hora DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    quantidade DECIMAL(10,3) NOT NULL,
    preco_unitario DECIMAL(10,2) NOT NULL,

    CONSTRAINT PK_VENDA PRIMARY KEY (id_venda),
    CONSTRAINT FK_VENDA_LOJA FOREIGN KEY (id_loja) REFERENCES LOJA(id_loja),
    CONSTRAINT FK_VENDA_LOTE FOREIGN KEY (id_lote) REFERENCES LOTE(id_lote),
    CONSTRAINT CK_VENDA_QTD CHECK (quantidade > 0),
    CONSTRAINT CK_VENDA_PRECO CHECK (preco_unitario >= 0)
);

CREATE TABLE ALERTA
(
    id_alerta INT IDENTITY(1,1) NOT NULL,
    id_lote INT NOT NULL,
    id_evento INT NULL,
    data_hora_geracao DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    prioridade VARCHAR(10) NOT NULL,
    nivel_gravidade INT NOT NULL,
    motivo NVARCHAR(255) NOT NULL,
    estado VARCHAR(20) NOT NULL DEFAULT 'activo',
    data_hora_resolucao DATETIME2 NULL,
    id_utilizador_resolucao INT NULL,

    CONSTRAINT PK_ALERTA PRIMARY KEY (id_alerta),
    CONSTRAINT FK_ALERTA_LOTE FOREIGN KEY (id_lote) REFERENCES LOTE(id_lote),
    CONSTRAINT FK_ALERTA_EVENTO FOREIGN KEY (id_evento) REFERENCES EVENTO(id_evento),
    CONSTRAINT FK_ALERTA_UTILIZADOR FOREIGN KEY (id_utilizador_resolucao) REFERENCES UTILIZADOR(id_utilizador),
    CONSTRAINT CK_ALERTA_PRIORIDADE CHECK (prioridade IN ('alta', 'media', 'baixa')),
    CONSTRAINT CK_ALERTA_NIVEL CHECK (nivel_gravidade BETWEEN 1 AND 4),
    CONSTRAINT CK_ALERTA_ESTADO CHECK (estado IN ('activo', 'resolvido')),
    CONSTRAINT CK_ALERTA_RESOLUCAO CHECK (
        (estado = 'resolvido' AND data_hora_resolucao IS NOT NULL AND id_utilizador_resolucao IS NOT NULL) OR
        (estado = 'activo' AND data_hora_resolucao IS NULL AND id_utilizador_resolucao IS NULL)
    )
);

CREATE TABLE AUDITORIAVALIDACAO
(
    id_validacao INT IDENTITY(1,1) NOT NULL,
    id_utilizador INT NOT NULL,
    id_lote INT NULL,
    data_hora DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    resultado VARCHAR(30) NOT NULL,
    id_bloco_falha INT NULL,

    CONSTRAINT PK_AUDITORIAVALIDACAO PRIMARY KEY (id_validacao),
    CONSTRAINT FK_AUDITORIA_UTILIZADOR FOREIGN KEY (id_utilizador) REFERENCES UTILIZADOR(id_utilizador),
    CONSTRAINT FK_AUDITORIA_LOTE FOREIGN KEY (id_lote) REFERENCES LOTE(id_lote),
    CONSTRAINT FK_AUDITORIA_BLOCO FOREIGN KEY (id_bloco_falha) REFERENCES BLOCOLEDGER(id_bloco),
    CONSTRAINT CK_AUDITORIA_RESULTADO CHECK (
        resultado IN ('valida', 'encadeamento_quebrado', 'cadeia_comprometida')
    )
);
GO
