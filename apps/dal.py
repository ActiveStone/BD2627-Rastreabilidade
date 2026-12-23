"""
Camada de acesso a dados e lógica de negócio (RNF07).
Separa SQL e validações da interface gráfica Tkinter.
"""
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox
from db_config import get_connection, hash_password

TIPOS_EVENTO_VALIDOS = (
    "Producao", "Captura", "Transformacao", "Transporte",
    "Recepcao", "Armazenamento", "Embalamento", "Expedicao",
    "Venda", "Recolha", "Correcao",
)

TIPOS_EVENTO_PRODUTOR = (
    "Producao", "Captura", "Transformacao", "Transporte",
    "Recepcao", "Armazenamento", "Embalamento", "Expedicao",
    "Recolha",
)

TIPOS_EVENTO_LOJA = (
    "Recepcao", "Armazenamento", "Venda", "Recolha",
)

TIPOS_DOCUMENTO = (
    ("GR", "GR - Guia de Remessa / Transporte"),
    ("FT", "FT - Fatura"),
    ("CERT", "CERT - Certificado"),
    ("ANL", "ANL - Análise Laboratorial"),
    ("GCA", "GCA - Guia de Circulação/Aduaneira"),
    ("CS", "CS - Certificado Sanitário"),
    ("CMR", "CMR - Carta de Porte Internacional"),
    ("CC", "CC - Certificado de Captura"),
    ("BL", "BL - Bill of Lading"),
    ("DAU", "DAU - Declaração Aduaneira"),
    ("DSCE", "DSCE - Doc. Sanitário Comum de Entrada"),
    ("NF", "NF - Nota Fiscal"),
    ("RASFF", "RASFF - Notificação de Alerta Alimentar"),
    ("CF", "CF - Certificado Fitossanitário"),
    ("AWB", "AWB - Air Waybill"),
)


def autenticar_utilizador(username: str, password: str, perfis_permitidos=None):
    """Autentica um utilizador usando o login SQL dedicado `auth` (só leitura)."""
    pw_hash = hash_password(password)
    with get_connection(perfil="auth") as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                u.id_utilizador, u.username, u.perfil, u.notificacoes_ativas,
                u.id_empresa, u.id_loja,
                COALESCE(e.nome, lj.codigo_interno + ' - ' + lj.cidade, N'Sistema')
            FROM dbo.UTILIZADOR u
            LEFT JOIN dbo.EMPRESA e ON e.id_empresa = u.id_empresa
            LEFT JOIN dbo.LOJA lj ON lj.id_loja = u.id_loja
            WHERE u.username = ? AND UPPER(u.password_hash) = UPPER(?)
            """,
            (username.strip(), pw_hash),
        )
        row = cur.fetchone()
    if not row:
        return None
    user = {
        "id_utilizador": row[0],
        "username": row[1],
        "perfil": row[2],
        "notificacoes_ativas": bool(row[3]),
        "id_empresa": row[4],
        "id_loja": row[5],
        "nome_entidade": row[6],
    }
    if perfis_permitidos and user["perfil"] not in perfis_permitidos:
        raise PermissionError(
            f"O perfil '{user['perfil']}' não tem acesso a esta aplicação. "
            f"Perfis permitidos: {', '.join(perfis_permitidos)}."
        )
    return user


def atualizar_notificacoes(perfil: str, id_utilizador: int, ativas: bool):
    with get_connection(perfil=perfil) as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE dbo.UTILIZADOR SET notificacoes_ativas = ? WHERE id_utilizador = ?",
            (1 if ativas else 0, id_utilizador),
        )
        conn.commit()


def registar_evento_bloco(
    perfil: str,
    id_lote: int,
    id_utilizador: int,
    tipo_evento: str,
    localizacao: str,
    id_empresa: int = None,
    id_loja: int = None,
    id_evento_corrigido: int = None,
    data_hora: str = None,
    temperatura: float = None,
    observacoes: str = None,
    origem: str = None,
    destino: str = None,
    latitude: float = None,
    longitude: float = None,
    ordem: int = None,
):
    if tipo_evento not in TIPOS_EVENTO_VALIDOS:
        raise ValueError(f"Tipo de evento inválido: '{tipo_evento}'.")
    if not localizacao or not localizacao.strip():
        raise ValueError("A localização é obrigatória.")
    if data_hora is None:
        data_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(perfil=perfil) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            DECLARE @out_ev INT, @out_bl INT;
            EXEC dbo.sp_RegistarEventoComBloco
                @id_lote = ?, @ordem = ?, @id_empresa = ?, @id_loja = ?,
                @id_utilizador = ?, @id_evento_corrigido = ?, @tipo_evento = ?,
                @data_hora = ?, @localizacao = ?, @latitude = ?, @longitude = ?,
                @temperatura = ?, @observacoes = ?, @origem = ?, @destino = ?,
                @novo_id_evento = @out_ev OUTPUT, @novo_id_bloco = @out_bl OUTPUT;
            SELECT @out_ev, @out_bl;
            """,
            (
                id_lote, ordem, id_empresa, id_loja, id_utilizador,
                id_evento_corrigido, tipo_evento, data_hora,
                localizacao.strip(), latitude, longitude,
                temperatura, observacoes, origem, destino,
            ),
        )
        res = cur.fetchone()
        conn.commit()
        return res[0], res[1]


def validar_cadeia_lote(perfil: str, id_lote: int, id_utilizador: int):
    with get_connection(perfil=perfil) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            DECLARE @res VARCHAR(30), @bl INT;
            EXEC dbo.sp_ValidarCadeiaLote
                @id_lote = ?, @id_utilizador = ?,
                @resultado = @res OUTPUT, @id_bloco_falha = @bl OUTPUT;
            SELECT @res, @bl;
            """,
            (id_lote, id_utilizador),
        )
        res = cur.fetchone()
        conn.commit()
        return res[0], res[1]


def resolver_alerta(perfil: str, id_alerta: int, id_utilizador: int):
    with get_connection(perfil=perfil) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE dbo.ALERTA
            SET estado = 'resolvido',
                data_hora_resolucao = SYSDATETIME(),
                id_utilizador_resolucao = ?
            WHERE id_alerta = ? AND estado = 'activo'
            """,
            (id_utilizador, id_alerta),
        )
        if cur.rowcount == 0:
            raise ValueError("Alerta não encontrado ou já resolvido.")
        conn.commit()


def pedir_login(titulo: str, perfis_permitidos, dica_credenciais: str):
    """Abre uma janela modal de login e devolve o dicionário do utilizador autenticado ou None."""
    resultado = {"user": None}

    root = tk.Tk()
    root.title(f"Autenticação - {titulo}")
    root.geometry("430x270")
    root.resizable(False, False)

    frm = ttk.Frame(root, padding=20)
    frm.pack(fill="both", expand=True)

    ttk.Label(frm, text=titulo, font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 10))

    grid = ttk.Frame(frm)
    grid.pack(fill="x", pady=4)

    ttk.Label(grid, text="Utilizador:").grid(row=0, column=0, sticky="w", pady=6, padx=(0, 8))
    ent_user = ttk.Entry(grid, width=28)
    ent_user.grid(row=0, column=1, sticky="ew", pady=6)
    ent_user.focus_set()

    ttk.Label(grid, text="Palavra-passe:").grid(row=1, column=0, sticky="w", pady=6, padx=(0, 8))
    ent_pass = ttk.Entry(grid, width=28, show="*")
    ent_pass.grid(row=1, column=1, sticky="ew", pady=6)
    grid.columnconfigure(1, weight=1)

    ttk.Label(
        frm,
        text=f"Contas de teste (password: 1234): {dica_credenciais}",
        foreground="#4b5563",
        font=("Segoe UI", 8),
        wraplength=380,
    ).pack(anchor="w", pady=(6, 12))

    def tentar_entrar(_event=None):
        u = ent_user.get().strip()
        p = ent_pass.get()
        if not u or not p:
            messagebox.showwarning("Campos em falta", "Introduz utilizador e palavra-passe.", parent=root)
            return
        try:
            user = autenticar_utilizador(u, p, perfis_permitidos=perfis_permitidos)
            if not user:
                messagebox.showerror("Login inválido", "Utilizador ou palavra-passe incorretos.", parent=root)
                return
            resultado["user"] = user
            root.destroy()
        except PermissionError as pe:
            messagebox.showerror("Sem permissão", str(pe), parent=root)
        except Exception as e:
            messagebox.showerror("Erro de Ligação", f"Não foi possível autenticar:\n{e}", parent=root)

    btns = ttk.Frame(frm)
    btns.pack(fill="x")
    ttk.Button(btns, text="Entrar", command=tentar_entrar).pack(side="right")
    ttk.Button(btns, text="Cancelar", command=root.destroy).pack(side="right", padx=(0, 8))

    ent_user.bind("<Return>", tentar_entrar)
    ent_pass.bind("<Return>", tentar_entrar)

    root.mainloop()
    return resultado["user"]
