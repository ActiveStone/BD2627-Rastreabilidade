import csv
import os
from datetime import datetime
from db_config import get_connection, hash_password, hash_bytes

PASTA_DADOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dados")


def ler_csv(nome_ficheiro):
    caminho = os.path.join(PASTA_DADOS, nome_ficheiro)
    with open(caminho, mode="r", encoding="utf-8-sig", newline="") as f:
        amostra = f.read(1024)
        f.seek(0)
        delim = ";" if amostra.count(";") > amostra.count(",") else ","
        leitor = csv.DictReader(f, delimiter=delim)
        leitor.fieldnames = [c.strip() for c in leitor.fieldnames]
        return list(leitor)


def limpar(v):
    if v is None:
        return None
    s = str(v).strip()
    return s if s != "" else None


def to_int(v):
    s = limpar(v)
    return int(float(s.replace(",", "."))) if s is not None else None


def to_float(v):
    s = limpar(v)
    return float(s.replace(",", ".")) if s is not None else None


def carregar_mapas(cur):
    mapas = {
        "produto_ean": {},
        "empresa_gln": {},
        "loja_gln": {},
        "loja_codigo": {},
        "lote_codigo": {},
    }

    cur.execute("SELECT ean, id_produto FROM dbo.PRODUTO")
    for ean, pid in cur.fetchall():
        mapas["produto_ean"][str(ean).strip()] = pid

    cur.execute("SELECT gln, id_empresa FROM dbo.EMPRESA")
    for gln, eid in cur.fetchall():
        mapas["empresa_gln"][str(gln).strip()] = eid

    cur.execute("SELECT gln, codigo_interno, id_loja FROM dbo.LOJA")
    for gln, cod, lid in cur.fetchall():
        mapas["loja_gln"][str(gln).strip()] = lid
        mapas["loja_codigo"][str(cod).strip()] = lid

    cur.execute("SELECT codigo_lote, id_lote FROM dbo.LOTE")
    for cod, lid in cur.fetchall():
        mapas["lote_codigo"][str(cod).strip()] = lid

    return mapas


def povoar_utilizadores_iniciais(cur):
    """Cria >= 10 utilizadores iniciais (RNF06) com passwords SHA-256 (password: '1234')."""
    pw_hash = hash_password("1234")

    cur.execute("SELECT TOP 5 id_empresa FROM dbo.EMPRESA ORDER BY id_empresa")
    empresas_ids = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT id_loja, codigo_interno FROM dbo.LOJA ORDER BY id_loja")
    lojas = cur.fetchall()

    utilizadores = [
        ("admin", pw_hash, "administrador", 1, None, None),
        ("auditor", pw_hash, "administrador", 1, None, None),
        ("consumidor", pw_hash, "consumidor", 1, None, None),
        ("maria_c", pw_hash, "consumidor", 0, None, None),
    ]

    for idx, emp_id in enumerate(empresas_ids, start=1):
        utilizadores.append((f"operador{idx}", pw_hash, "operador", 1, emp_id, None))

    for lj_id, cod in lojas:
        slug = cod.lower().replace("-", "_")
        utilizadores.append((f"gestor_{slug}", pw_hash, "gestor_loja", 1, None, lj_id))

    ins = 0
    for u in utilizadores:
        cur.execute("SELECT 1 FROM dbo.UTILIZADOR WHERE username = ?", (u[0],))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO dbo.UTILIZADOR
                    (username, password_hash, perfil, notificacoes_ativas, id_empresa, id_loja)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                u,
            )
            ins += 1
    return ins


def povoar_documentos_iniciais(cur):
    """Cria >= 12 documentos associados a eventos reais (RNF06)."""
    cur.execute("SELECT COUNT(*) FROM dbo.DOCUMENTO")
    if cur.fetchone()[0] >= 12:
        return 0

    cur.execute("""
        SELECT TOP 15 e.id_evento, e.tipo_evento, CAST(e.data_hora AS DATE),
               COALESCE(em.nome, lj.cidade, N'Entidade Certificadora')
        FROM dbo.EVENTO e
        LEFT JOIN dbo.EMPRESA em ON em.id_empresa = e.id_empresa
        LEFT JOIN dbo.LOJA lj ON lj.id_loja = e.id_loja
        ORDER BY e.id_evento ASC
    """)
    eventos = cur.fetchall()

    mapa_tipo_doc = {
        "Captura": "CC",
        "Producao": "CERT",
        "Transformacao": "ANL",
        "Transporte": "CMR",
        "Expedicao": "GR",
        "Recepcao": "DSCE",
        "Embalamento": "CS",
        "Armazenamento": "CF",
        "Recolha": "RASFF",
    }

    ins = 0
    for idx, (id_ev, tipo_ev, data_ev, entidade) in enumerate(eventos[:12], start=1):
        tipo_doc = mapa_tipo_doc.get(tipo_ev, "GR")
        ref = f"{tipo_doc}-2026-{idx:04d}"
        h = hash_bytes(f"{ref}|{id_ev}|{entidade}".encode("utf-8"))
        cur.execute(
            """
            INSERT INTO dbo.DOCUMENTO
                (id_evento, tipo_documento, referencia, data_emissao, entidade_emissora, hash_ficheiro)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (id_ev, tipo_doc, ref, data_ev, entidade, h),
        )
        ins += 1
    return ins


def importar_tudo():
    print(f"A ler CSVs da pasta: {PASTA_DADOS}\n")

    with get_connection() as conn:
        cur = conn.cursor()

        # 1. PRODUTO
        ins, err = 0, 0
        for i, p in enumerate(ler_csv("produtos.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.PRODUTO
                        (ean, nome, categoria, descricao, unidade, prazo_validade_dias, condicoes_conserva, temp_min, temp_max)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    limpar(p.get("codigo_ean")), limpar(p.get("nome")), limpar(p.get("categoria")),
                    limpar(p.get("descricao")), limpar(p.get("unidade")), to_int(p.get("validade_dias")),
                    limpar(p.get("conservacao")), to_float(p.get("temp_min")), to_float(p.get("temp_max")),
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] produtos.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] PRODUTO: {ins} inseridos, {err} erros.")

        # 2. EMPRESA
        ins, err = 0, 0
        for i, f in enumerate(ler_csv("fornecedores.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.EMPRESA (gln, nome, nif, tipo_empresa, pais, morada, cidade)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    limpar(f.get("gln")), limpar(f.get("nome")), limpar(f.get("id_fiscal")),
                    limpar(f.get("tipo")), limpar(f.get("pais")), limpar(f.get("morada")), limpar(f.get("cidade")),
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] fornecedores.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] EMPRESA: {ins} inseridos, {err} erros.")

        # 3. LOJA
        ins, err = 0, 0
        for i, lj in enumerate(ler_csv("lojas.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.LOJA (codigo_interno, gln, cidade, nome_responsavel)
                    VALUES (?, ?, ?, ?)
                """, (
                    limpar(lj.get("codigo_loja")), limpar(lj.get("gln")),
                    limpar(lj.get("cidade")), limpar(lj.get("responsavel")),
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] lojas.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] LOJA: {ins} inseridos, {err} erros.")

        # 4. UTILIZADORES INICIAIS (>= 10 registos, RNF06)
        ins_users = povoar_utilizadores_iniciais(cur)
        conn.commit()
        print(f"[OK] UTILIZADOR: {ins_users} inseridos (password padrão: 1234).")

        mapas = carregar_mapas(cur)

        # 5. CERTIFICACAO
        ins, err = 0, 0
        for i, c in enumerate(ler_csv("certificacoes.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.CERTIFICACAO (id_empresa, tipo, organismo_emissor, numero_certificado, data_validade)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    mapas["empresa_gln"].get(limpar(c.get("gln"))),
                    limpar(c.get("certificacao")), limpar(c.get("organismo")),
                    limpar(c.get("numero")), limpar(c.get("validade")),
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] certificacoes.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] CERTIFICACAO: {ins} inseridos, {err} erros.")

        # 6. LOTE (usa to_float para preservar casas decimais de DECIMAL(10,3))
        ins, err = 0, 0
        for i, lt in enumerate(ler_csv("lotes.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.LOTE
                        (codigo_lote, id_produto, id_empresa_origem, data_producao, data_validade, quantidade_inicial, pais_origem, estado)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    limpar(lt.get("codigo_lote")),
                    mapas["produto_ean"].get(limpar(lt.get("codigo_ean"))),
                    mapas["empresa_gln"].get(limpar(lt.get("gln_produtor"))),
                    limpar(lt.get("data_producao")),
                    limpar(lt.get("data_validade")),
                    to_float(lt.get("quantidade")),
                    limpar(lt.get("pais_origem")),
                    "disponivel",
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] lotes.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] LOTE: {ins} inseridos, {err} erros.")

        mapas = carregar_mapas(cur)

        cur.execute("SELECT TOP 1 id_utilizador FROM dbo.UTILIZADOR WHERE perfil = 'administrador' ORDER BY id_utilizador")
        id_utilizador = cur.fetchone()[0]

        # 7. EVENTO / BLOCOLEDGER via sp_RegistarEventoComBloco
        eventos = ler_csv("eventos.csv")
        eventos.sort(key=lambda e: (limpar(e.get("codigo_lote")) or "", to_int(e.get("ordem")) or 0))
        ev_map = {}

        ins, err = 0, 0
        for i, ev in enumerate(eventos, start=2):
            id_lote = mapas["lote_codigo"].get(limpar(ev.get("codigo_lote")))
            ordem = to_int(ev.get("ordem"))
            gln_ent = limpar(ev.get("gln_entidade"))

            id_loja = mapas["loja_gln"].get(gln_ent)
            id_emp = None if id_loja is not None else mapas["empresa_gln"].get(gln_ent)

            ordem_corr = to_int(ev.get("ordem_corrigida"))
            id_ev_corr = ev_map.get((id_lote, ordem_corr)) if ordem_corr is not None else None

            try:
                cur.execute("""
                    DECLARE @out_ev INT, @out_bl INT;
                    EXEC dbo.sp_RegistarEventoComBloco
                        @id_lote = ?, @ordem = ?, @id_empresa = ?, @id_loja = ?,
                        @id_utilizador = ?, @id_evento_corrigido = ?, @tipo_evento = ?,
                        @data_hora = ?, @localizacao = ?, @latitude = ?, @longitude = ?,
                        @temperatura = ?, @observacoes = ?, @origem = ?, @destino = ?,
                        @novo_id_evento = @out_ev OUTPUT, @novo_id_bloco = @out_bl OUTPUT;
                    SELECT @out_ev, @out_bl;
                """, (
                    id_lote, ordem, id_emp, id_loja, id_utilizador, id_ev_corr,
                    limpar(ev.get("tipo_evento")), limpar(ev.get("data_hora")),
                    limpar(ev.get("localizacao")), to_float(ev.get("latitude")),
                    to_float(ev.get("longitude")), to_float(ev.get("temperatura")),
                    limpar(ev.get("observacoes")),
                    limpar(ev.get("origem")), limpar(ev.get("destino")),
                ))
                res = cur.fetchone()
                if res and res[0] is not None:
                    ev_map[(id_lote, ordem)] = res[0]
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] eventos.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] EVENTO/BLOCOLEDGER: {ins} inseridos, {err} erros.")

        # 8. DOCUMENTOS INICIAIS (>= 12 registos, RNF06)
        ins_docs = povoar_documentos_iniciais(cur)
        conn.commit()
        print(f"[OK] DOCUMENTO: {ins_docs} inseridos.")

        # 9. VENDA (usa to_float para preservar decimais)
        ins, err = 0, 0
        for i, v in enumerate(ler_csv("vendas.csv"), start=2):
            try:
                cur.execute("""
                    INSERT INTO dbo.VENDA (id_loja, id_lote, data_hora, quantidade, preco_unitario)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    mapas["loja_codigo"].get(limpar(v.get("codigo_loja"))),
                    mapas["lote_codigo"].get(limpar(v.get("codigo_lote"))),
                    limpar(v.get("data_hora")),
                    to_float(v.get("quantidade")),
                    to_float(v.get("preco_unitario")),
                ))
                ins += 1
            except Exception as e:
                err += 1
                if err <= 3:
                    print(f"  [FALHA] vendas.csv linha {i}: {e}")
        conn.commit()
        print(f"[OK] VENDA: {ins} inseridos, {err} erros.")

        # 10. Alertas periódicos + Validação inicial de todas as cadeias (povoa AUDITORIAVALIDACAO >= 14)
        cur.execute("EXEC dbo.sp_GerarAlertas")
        conn.commit()
        cur.execute("EXEC dbo.sp_ValidarTodasCadeias ?", (id_utilizador,))
        validacoes = cur.fetchall()
        conn.commit()
        validas = sum(1 for r in validacoes if r[3] == "valida")
        print(f"[OK] AUDITORIAVALIDACAO: {len(validacoes)} cadeias validadas ({validas} válidas).")

        print("\nContas de teste criadas (password: 1234):")
        cur.execute("SELECT username, perfil FROM dbo.UTILIZADOR ORDER BY perfil, username")
        for uname, perf in cur.fetchall():
            print(f"  - {uname:18s} ({perf})")

    print("\nTudo importado com sucesso!")


if __name__ == "__main__":
    importar_tudo()
