import tkinter as tk
from tkinter import ttk, messagebox
from db_config import get_connection, hash_password
from dal import pedir_login, validar_cadeia_lote

try:
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


class AppC(tk.Tk):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.perfil = user["perfil"]
        self.id_utilizador = user["id_utilizador"]
        self.is_admin = (self.perfil == "administrador")

        modo = "Administrador & Auditoria" if self.is_admin else "Consumidor"
        self.title(f"App C - Rastreabilidade e Auditoria ({user['username']} | {modo})")
        self.geometry("1160x740")
        self.minsize(960, 600)

        # Estado para reposição na demonstração de fraude
        self.fraude_backup = None  # (id_evento, temp_original, codigo_lote)
        self.empresas_map = {}
        self.lojas_map = {}

        self._criar_interface()
        self._carregar_ultimos_lotes()
        if self.is_admin:
            self._carregar_dados_admin()

    def _criar_interface(self):
        topo = ttk.Frame(self, padding=8)
        topo.pack(fill="x")
        ttk.Label(
            topo,
            text=f"App C - Rastreabilidade  |  Utilizador: {self.user['username']} ({self.perfil})",
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.tab_rastreio = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.tab_rastreio, text="1. Rastreabilidade e Verificação")
        self._construir_tab_rastreio()

        if self.is_admin:
            self.tab_auditoria = ttk.Frame(self.notebook, padding=10)
            self.tab_stats = ttk.Frame(self.notebook, padding=10)
            self.tab_fraude = ttk.Frame(self.notebook, padding=12)
            self.tab_users = ttk.Frame(self.notebook, padding=10)

            self.notebook.add(self.tab_auditoria, text="2. Auditoria Global")
            self.notebook.add(self.tab_stats, text="3. Estatísticas Globais")
            self.notebook.add(self.tab_fraude, text="4. Demonstração de Fraude")
            self.notebook.add(self.tab_users, text="5. Gestão de Utilizadores")

            self._construir_tab_auditoria()
            self._construir_tab_stats()
            self._construir_tab_fraude()
            self._construir_tab_users()

    # ------------------------------------------------------------------ TAB 1 (CONSUMIDOR)
    def _construir_tab_rastreio(self):
        frame_topo = ttk.LabelFrame(self.tab_rastreio, text="Pesquisar Lote por Código ou EAN (RF09)", padding=8)
        frame_topo.pack(fill="x", pady=(0, 6))

        ttk.Label(frame_topo, text="Código do Lote ou EAN:").pack(side="left", padx=(0, 6))
        self.entry_codigo = ttk.Entry(frame_topo, width=28)
        self.entry_codigo.pack(side="left", padx=(0, 8))
        self.entry_codigo.bind("<Return>", lambda _e: self.pesquisar_lote())

        ttk.Button(frame_topo, text="Consultar Histórico", command=self.pesquisar_lote).pack(side="left", padx=(0, 6))
        ttk.Button(frame_topo, text="Validar Integridade (BookLedger)", command=self.validar_cadeia).pack(side="left")

        self.lbl_status = ttk.Label(
            self.tab_rastreio,
            text="Introduz um código de lote (ex: BAC-NOR-2026-001) ou EAN, ou faz duplo clique num lote abaixo.",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_status.pack(anchor="w", pady=4)

        self.lbl_info_lote = ttk.Label(self.tab_rastreio, text="", foreground="#374151")
        self.lbl_info_lote.pack(anchor="w", pady=(0, 4))

        # Histórico cronológico
        frame_hist = ttk.LabelFrame(self.tab_rastreio, text="Linha Cronológica da Cadeia (vw_RastreabilidadeLote)", padding=6)
        frame_hist.pack(fill="both", expand=True, pady=(0, 6))

        colunas_hist = ("ordem", "tipo_evento", "data_hora", "entidade", "localizacao", "temperatura", "id_bloco", "hash_actual")
        self.tree_hist = ttk.Treeview(frame_hist, columns=colunas_hist, show="headings", height=9)
        for col, texto, largura in [
            ("ordem", "Ordem", 55),
            ("tipo_evento", "Evento", 115),
            ("data_hora", "Data/Hora", 140),
            ("entidade", "Entidade", 170),
            ("localizacao", "Localização", 150),
            ("temperatura", "Temp (°C)", 70),
            ("id_bloco", "Bloco", 55),
            ("hash_actual", "Hash SHA-256", 240),
        ]:
            self.tree_hist.heading(col, text=texto)
            self.tree_hist.column(col, width=largura, anchor="w")

        sy = ttk.Scrollbar(frame_hist, orient="vertical", command=self.tree_hist.yview)
        self.tree_hist.configure(yscrollcommand=sy.set)
        self.tree_hist.pack(side="left", fill="both", expand=True)
        sy.pack(side="right", fill="y")

        # Painel inferior dividido: Empresas & Certificações + Últimos 5 lotes
        pan_inf = ttk.Frame(self.tab_rastreio)
        pan_inf.pack(fill="x")

        frm_certs = ttk.LabelFrame(pan_inf, text="Empresas e Certificações da Cadeia", padding=6)
        frm_certs.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.tree_certs_lote = ttk.Treeview(frm_certs, columns=("empresa", "tipo", "pais", "cert", "validade"), show="headings", height=5)
        for c, t, w in [("empresa", "Empresa", 160), ("tipo", "Tipo", 95), ("pais", "País", 75), ("cert", "Certificação", 110), ("validade", "Validade", 85)]:
            self.tree_certs_lote.heading(c, text=t)
            self.tree_certs_lote.column(c, width=w, anchor="w")
        self.tree_certs_lote.pack(fill="both", expand=True)

        frm_ult = ttk.LabelFrame(pan_inf, text="Últimos 5 Lotes (duplo clique)", padding=6)
        frm_ult.pack(side="right", fill="both", expand=True)
        self.tree_lotes = ttk.Treeview(frm_ult, columns=("codigo_lote", "ean", "produto", "estado"), show="headings", height=5)
        for c, t, w in [("codigo_lote", "Código Lote", 130), ("ean", "EAN", 105), ("produto", "Produto", 165), ("estado", "Estado", 80)]:
            self.tree_lotes.heading(c, text=t)
            self.tree_lotes.column(c, width=w, anchor="w")
        self.tree_lotes.pack(fill="both", expand=True)
        self.tree_lotes.bind("<Double-1>", self._selecionar_lote_lista)

    def _carregar_ultimos_lotes(self):
        for item in self.tree_lotes.get_children():
            self.tree_lotes.delete(item)
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("SELECT codigo_lote, ean, produto, estado FROM dbo.vw_Ultimos5Lotes")
                for row in cur.fetchall():
                    self.tree_lotes.insert("", "end", values=tuple("" if v is None else str(v) for v in row))
        except Exception as e:
            messagebox.showerror("Erro de Ligação", f"Não foi possível carregar últimos lotes:\n{e}")

    def _selecionar_lote_lista(self, _event):
        sel = self.tree_lotes.selection()
        if not sel:
            return
        codigo = self.tree_lotes.item(sel[0], "values")[0]
        self.entry_codigo.delete(0, tk.END)
        self.entry_codigo.insert(0, codigo)
        self.pesquisar_lote()

    def _resolver_codigo_lote(self, termo: str):
        """Aceita código de lote OU código EAN; devolve (id_lote, codigo_lote)."""
        with get_connection(perfil=self.perfil) as conn:
            cur = conn.cursor()
            cur.execute("SELECT id_lote, codigo_lote FROM dbo.LOTE WHERE codigo_lote = ?", (termo,))
            row = cur.fetchone()
            if row:
                return row[0], row[1]

            cur.execute("""
                SELECT TOP 1 l.id_lote, l.codigo_lote
                FROM dbo.LOTE l
                INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                WHERE p.ean = ?
                ORDER BY l.id_lote DESC
            """, (termo,))
            row = cur.fetchone()
            return (row[0], row[1]) if row else (None, None)

    def pesquisar_lote(self):
        termo = self.entry_codigo.get().strip()
        if not termo:
            messagebox.showwarning("Aviso", "Introduz um código de lote ou EAN.")
            return

        for item in self.tree_hist.get_children():
            self.tree_hist.delete(item)
        for item in self.tree_certs_lote.get_children():
            self.tree_certs_lote.delete(item)

        try:
            id_lote, codigo = self._resolver_codigo_lote(termo)
            if not id_lote:
                self.lbl_status.config(text=f"Nenhum lote encontrado para '{termo}'.", foreground="#b45309")
                self.lbl_info_lote.config(text="")
                return

            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT l.codigo_lote, p.ean, p.nome, p.categoria, l.pais_origem,
                           l.data_producao, l.data_validade, l.estado, e.nome
                    FROM dbo.LOTE l
                    INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                    INNER JOIN dbo.EMPRESA e ON e.id_empresa = l.id_empresa_origem
                    WHERE l.id_lote = ?
                """, (id_lote,))
                info = cur.fetchone()
                if info:
                    self.lbl_info_lote.config(
                        text=(
                            f"Produto: {info[2]} (EAN: {info[1]}, {info[3]})  |  Origem: {info[4]} ({info[8]})  |  "
                            f"Prod: {info[5]}  |  Val: {info[6]}  |  Estado: {info[7]}"
                        )
                    )

                cur.execute("""
                    SELECT ordem, tipo_evento, data_hora, entidade_responsavel,
                           localizacao, temperatura, id_bloco, hash_actual
                    FROM dbo.vw_RastreabilidadeLote
                    WHERE id_lote = ?
                    ORDER BY id_bloco ASC, data_hora ASC
                """, (id_lote,))
                rows = cur.fetchall()

                cur.execute("""
                    SELECT DISTINCT em.nome, em.tipo_empresa, em.pais,
                           COALESCE(c.tipo + ' (' + c.numero_certificado + ')', 'Sem certificação') AS cert,
                           c.data_validade
                    FROM dbo.EVENTO ev
                    INNER JOIN dbo.EMPRESA em ON em.id_empresa = ev.id_empresa
                    LEFT JOIN dbo.CERTIFICACAO c ON c.id_empresa = em.id_empresa
                    WHERE ev.id_lote = ?
                    ORDER BY em.nome
                """, (id_lote,))
                certs = cur.fetchall()

            for row in rows:
                self.tree_hist.insert("", "end", values=tuple("" if v is None else str(v) for v in row))
            for row in certs:
                self.tree_certs_lote.insert("", "end", values=tuple("" if v is None else str(v) for v in row))

            self.lbl_status.config(
                text=f"Lote '{codigo}': {len(rows)} evento(s) selado(s) no BookLedger.",
                foreground="#1f2937",
            )
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao consultar lote:\n{e}")

    def validar_cadeia(self):
        termo = self.entry_codigo.get().strip()
        if not termo:
            messagebox.showwarning("Aviso", "Introduz primeiro um código de lote ou EAN.")
            return
        try:
            id_lote, codigo = self._resolver_codigo_lote(termo)
            if not id_lote:
                messagebox.showwarning("Não encontrado", f"Nenhum lote encontrado para '{termo}'.")
                return

            res, bloco_falha = validar_cadeia_lote(self.perfil, id_lote, self.id_utilizador)
            if res == "valida":
                self.lbl_status.config(text=f"Cadeia de '{codigo}': VÁLIDA (sem adulterações).", foreground="#15803d")
                messagebox.showinfo("BookLedger Válido", f"Lote '{codigo}'\nEstado: VÁLIDA\nTodos os hashes SHA-256 coincidem.")
            else:
                self.lbl_status.config(
                    text=f"ALERTA! Cadeia de '{codigo}': {res.upper()} (Bloco #{bloco_falha})!",
                    foreground="#b91c1c",
                )
                messagebox.showerror(
                    "Cadeia Comprometida!",
                    f"Lote '{codigo}'\nResultado: {res}\nPonto de falha: Bloco #{bloco_falha}",
                )
            if self.is_admin:
                self._atualizar_auditoria()
        except Exception as e:
            messagebox.showerror("Erro na Validação", str(e))

    # ------------------------------------------------------------------ TAB 2 (ADMIN: AUDITORIA)
    def _construir_tab_auditoria(self):
        bar = ttk.Frame(self.tab_auditoria)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="Validar TODAS as Cadeias (sp_ValidarTodasCadeias)", command=self._validar_todas_cadeias).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Atualizar", command=self._atualizar_auditoria).pack(side="left")

        frm_est = ttk.LabelFrame(self.tab_auditoria, text="Estado das Cadeias por Lote (vw_EstadoCadeias)", padding=6)
        frm_est.pack(fill="both", expand=True, pady=(0, 8))
        self.tree_estado_cad = ttk.Treeview(frm_est, show="headings", height=9)
        sy1 = ttk.Scrollbar(frm_est, orient="vertical", command=self.tree_estado_cad.yview)
        self.tree_estado_cad.configure(yscrollcommand=sy1.set)
        sy1.pack(side="right", fill="y")
        self.tree_estado_cad.pack(fill="both", expand=True)

        frm_log = ttk.LabelFrame(self.tab_auditoria, text="Registo de Auditoria de Validações (AUDITORIAVALIDACAO)", padding=6)
        frm_log.pack(fill="both", expand=True)
        self.tree_auditoria = ttk.Treeview(frm_log, show="headings", height=8)
        sy2 = ttk.Scrollbar(frm_log, orient="vertical", command=self.tree_auditoria.yview)
        self.tree_auditoria.configure(yscrollcommand=sy2.set)
        sy2.pack(side="right", fill="y")
        self.tree_auditoria.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 3 (ADMIN: ESTATÍSTICAS)
    def _construir_tab_stats(self):
        top = ttk.Frame(self.tab_stats)
        top.pack(fill="x", pady=(0, 6))
        ttk.Button(top, text="Atualizar Estatísticas e Gráfico", command=self._atualizar_stats_globais).pack(side="right")
        self.lbl_stats_glob = ttk.Label(top, text="", font=("Segoe UI", 9, "bold"), justify="left")
        self.lbl_stats_glob.pack(side="left", anchor="w")

        meio = ttk.Frame(self.tab_stats)
        meio.pack(fill="both", expand=True)

        self.frm_grafico = ttk.LabelFrame(meio, text="Evolução das Quebras da Cadeia de Frio (matplotlib)", padding=6)
        self.frm_grafico.pack(side="left", fill="both", expand=True, padx=(0, 8))

        frm_forn = ttk.LabelFrame(meio, text="Classificação dos Fornecedores (vw_ClassificacaoFornecedores)", padding=6)
        frm_forn.pack(side="right", fill="both", expand=True)
        self.tree_forn = ttk.Treeview(frm_forn, show="headings")
        sy = ttk.Scrollbar(frm_forn, orient="vertical", command=self.tree_forn.yview)
        self.tree_forn.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_forn.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 4 (ADMIN: FRAUDE)
    def _construir_tab_fraude(self):
        ttk.Label(
            self.tab_fraude,
            text=(
                "Demonstração de Fraude (Secção 10 / Teste 4):\n"
                "Simula uma alteração direta na base de dados por um DBA (desativando temporariamente o trigger de imutabilidade), "
                "provando que a validação do BookLedger deteta imediatamente a adulteração pelo hash SHA-256."
            ),
            wraplength=980,
            foreground="#374151",
        ).pack(anchor="w", pady=(0, 12))

        frm = ttk.LabelFrame(self.tab_fraude, text="Executar Cenário de Fraude", padding=12)
        frm.pack(fill="x")

        ttk.Label(frm, text="Lote Alvo:").grid(row=0, column=0, sticky="w", pady=6, padx=6)
        self.cb_fr_lote = ttk.Combobox(frm, state="readonly", width=45)
        self.cb_fr_lote.grid(row=0, column=1, sticky="w", pady=6, padx=6)

        ttk.Label(frm, text="Nova Temperatura Fraudulenta (°C):").grid(row=1, column=0, sticky="w", pady=6, padx=6)
        self.ent_fr_temp = ttk.Entry(frm, width=18)
        self.ent_fr_temp.insert(0, "45.00")
        self.ent_fr_temp.grid(row=1, column=1, sticky="w", pady=6, padx=6)

        btns = ttk.Frame(frm)
        btns.grid(row=2, column=0, columnspan=2, sticky="w", pady=12, padx=6)
        ttk.Button(btns, text="1. Adulterar Evento Diretamente na BD", command=self._simular_fraude).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="2. Validar Cadeia (Detetar Fraude)", command=self._validar_fraude).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="3. Repor Dado Original", command=self._repor_fraude).pack(side="left")

        self.txt_fr_log = tk.Text(self.tab_fraude, height=14, wrap="word", padx=10, pady=10)
        self.txt_fr_log.pack(fill="both", expand=True, pady=(12, 0))

    # ------------------------------------------------------------------ TAB 5 (ADMIN: UTILIZADORES)
    def _construir_tab_users(self):
        frm = ttk.LabelFrame(self.tab_users, text="Criar Novo Utilizador (RF12)", padding=10)
        frm.pack(fill="x", pady=(0, 10))

        ttk.Label(frm, text="Username:").grid(row=0, column=0, sticky="w", pady=4, padx=6)
        self.ent_u_name = ttk.Entry(frm, width=22)
        self.ent_u_name.grid(row=0, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Password:").grid(row=0, column=2, sticky="w", pady=4, padx=6)
        self.ent_u_pass = ttk.Entry(frm, width=22, show="*")
        self.ent_u_pass.grid(row=0, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Perfil:").grid(row=1, column=0, sticky="w", pady=4, padx=6)
        self.cb_u_perf = ttk.Combobox(
            frm, values=("administrador", "operador", "gestor_loja", "consumidor"), state="readonly", width=18
        )
        self.cb_u_perf.current(3)
        self.cb_u_perf.grid(row=1, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Empresa (se operador):").grid(row=1, column=2, sticky="w", pady=4, padx=6)
        self.cb_u_emp = ttk.Combobox(frm, state="readonly", width=32)
        self.cb_u_emp.grid(row=1, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Loja (se gestor_loja):").grid(row=2, column=2, sticky="w", pady=4, padx=6)
        self.cb_u_loja = ttk.Combobox(frm, state="readonly", width=32)
        self.cb_u_loja.grid(row=2, column=3, sticky="w", pady=4, padx=6)

        btns = ttk.Frame(frm)
        btns.grid(row=2, column=0, columnspan=2, sticky="w", pady=6, padx=6)
        ttk.Button(btns, text="Criar Utilizador", command=self._criar_utilizador).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Apagar Selecionado", command=self._apagar_utilizador).pack(side="left")

        self.tree_users = ttk.Treeview(self.tab_users, show="headings")
        sy = ttk.Scrollbar(self.tab_users, orient="vertical", command=self.tree_users.yview)
        self.tree_users.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_users.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ ADMIN DATA LOADERS
    def _preencher_treeview(self, tree, cursor):
        for item in tree.get_children():
            tree.delete(item)
        colunas = [desc[0] for desc in cursor.description]
        tree["columns"] = colunas
        for col in colunas:
            tree.heading(col, text=col)
            tree.column(col, width=120, anchor="w")
        for row in cursor.fetchall():
            tree.insert("", "end", values=["" if v is None else str(v) for v in row])

    def _carregar_dados_admin(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("SELECT id_lote, codigo_lote FROM dbo.LOTE ORDER BY id_lote")
                self.fr_lotes = {cod: lid for lid, cod in cur.fetchall()}
                self.cb_fr_lote["values"] = list(self.fr_lotes.keys())
                if "BAC-NOR-2026-001" in self.fr_lotes:
                    self.cb_fr_lote.set("BAC-NOR-2026-001")
                elif self.fr_lotes:
                    self.cb_fr_lote.current(0)

                cur.execute("SELECT id_empresa, nome FROM dbo.EMPRESA ORDER BY nome")
                self.empresas_map = {nome: eid for eid, nome in cur.fetchall()}
                self.cb_u_emp["values"] = [""] + list(self.empresas_map.keys())
                self.cb_u_emp.current(0)

                cur.execute("SELECT id_loja, codigo_interno + ' - ' + cidade FROM dbo.LOJA ORDER BY id_loja")
                self.lojas_map = {desc: lid for lid, desc in cur.fetchall()}
                self.cb_u_loja["values"] = [""] + list(self.lojas_map.keys())
                self.cb_u_loja.current(0)
        except Exception as e:
            messagebox.showerror("Erro Admin", str(e))

        self._atualizar_auditoria()
        self._atualizar_stats_globais()
        self._atualizar_utilizadores()

    def _atualizar_auditoria(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("SELECT * FROM dbo.vw_EstadoCadeias ORDER BY id_lote")
                self._preencher_treeview(self.tree_estado_cad, cur)

                cur.execute("""
                    SELECT av.id_validacao, av.data_hora, u.username,
                           ISNULL(l.codigo_lote, 'Todos') AS lote, av.resultado, av.id_bloco_falha
                    FROM dbo.AUDITORIAVALIDACAO av
                    INNER JOIN dbo.UTILIZADOR u ON u.id_utilizador = av.id_utilizador
                    LEFT JOIN dbo.LOTE l ON l.id_lote = av.id_lote
                    ORDER BY av.id_validacao DESC
                """)
                self._preencher_treeview(self.tree_auditoria, cur)
        except Exception as e:
            messagebox.showerror("Erro Auditoria", str(e))

    def _validar_todas_cadeias(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("EXEC dbo.sp_ValidarTodasCadeias ?", (self.id_utilizador,))
                rows = cur.fetchall()
                conn.commit()
            validas = sum(1 for r in rows if r[3] == "valida")
            comp = len(rows) - validas
            messagebox.showinfo(
                "Validação Global Concluída",
                f"Total de cadeias validadas: {len(rows)}\nVálidas: {validas}\nComprometidas/Quebradas: {comp}",
            )
            self._atualizar_auditoria()
            self._atualizar_stats_globais()
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _atualizar_stats_globais(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM dbo.ALERTA WHERE nivel_gravidade IN (3, 4)")
                al_34 = cur.fetchone()[0]

                cur.execute("SELECT COUNT(*) FROM dbo.LOTE")
                tot_lotes = cur.fetchone()[0]

                cur.execute("SELECT COUNT(*) FROM dbo.LOTE WHERE estado = 'disponivel' AND DATEDIFF(DAY, CAST(GETDATE() AS DATE), data_validade) < 7")
                val_7 = cur.fetchone()[0]

                cur.execute("""
                    SELECT COUNT(*) FROM (
                        SELECT id_lote
                        FROM dbo.EVENTO
                        GROUP BY id_lote
                        HAVING MAX(CASE WHEN tipo_evento = 'Transporte' THEN 1 ELSE 0 END) = 1
                           AND DATEDIFF(HOUR, MIN(data_hora), MAX(data_hora)) > 48
                    ) t
                """)
                transp_48 = cur.fetchone()[0]

                cur.execute("SELECT COUNT(*) FROM dbo.LOTE WHERE data_producao >= DATEADD(DAY, -30, CAST(GETDATE() AS DATE))")
                novos_mes = cur.fetchone()[0]

                cur.execute("""
                    SELECT
                        SUM(CASE WHEN estado_cadeia = 'valida' THEN 1 ELSE 0 END),
                        SUM(CASE WHEN estado_cadeia IN ('cadeia_comprometida', 'encadeamento_quebrado') THEN 1 ELSE 0 END)
                    FROM dbo.vw_EstadoCadeias
                """)
                cad_ok, cad_bad = cur.fetchone()
                cad_ok, cad_bad = cad_ok or 0, cad_bad or 0

                self.lbl_stats_glob.config(
                    text=(
                        f"Alertas nível 3/4: {al_34}   |   Total lotes: {tot_lotes}   |   Validade < 7d: {val_7}   |   "
                        f"Transporte > 48h: {transp_48}\n"
                        f"Novos lotes (30d): {novos_mes}   |   Cadeias válidas: {cad_ok}   |   Cadeias comprometidas: {cad_bad}"
                    )
                )

                cur.execute("SELECT empresa, pais, total_lotes, certificacoes_validas, total_alertas, alertas_graves_criticos, classificacao FROM dbo.vw_ClassificacaoFornecedores ORDER BY alertas_graves_criticos DESC, empresa")
                self._preencher_treeview(self.tree_forn, cur)

                # Dados para o gráfico de quebras da cadeia de frio ao longo do tempo
                cur.execute("""
                    SELECT CONVERT(VARCHAR(10), COALESCE(ev.data_hora, a.data_hora_geracao), 120) AS dia,
                           COUNT(*) AS total
                    FROM dbo.ALERTA a
                    LEFT JOIN dbo.EVENTO ev ON ev.id_evento = a.id_evento
                    WHERE a.motivo LIKE 'Quebra de frio%'
                    GROUP BY CONVERT(VARCHAR(10), COALESCE(ev.data_hora, a.data_hora_geracao), 120)
                    ORDER BY dia
                """)
                serie_frio = cur.fetchall()

            for w in self.frm_grafico.winfo_children():
                w.destroy()

            if not HAS_MATPLOTLIB:
                ttk.Label(self.frm_grafico, text="Instala matplotlib (pip install matplotlib) para ver o gráfico.").pack(pady=20)
                return

            fig = Figure(figsize=(5.2, 3.8), dpi=95)
            ax = fig.add_subplot(111)
            if serie_frio:
                dias = [r[0] for r in serie_frio]
                totais = [r[1] for r in serie_frio]
                ax.plot(dias, totais, marker="o", linewidth=2, color="#dc2626")
                ax.set_title("Quebras da Cadeia de Frio ao Longo do Tempo")
                ax.set_ylabel("N.º de Quebras")
                ax.tick_params(axis="x", rotation=35, labelsize=8)
                ax.grid(True, linestyle="--", alpha=0.4)
            else:
                ax.text(0.5, 0.5, "Sem quebras de frio registadas", ha="center", va="center")
            fig.tight_layout()
            canvas = FigureCanvasTkAgg(fig, master=self.frm_grafico)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)
        except Exception as e:
            messagebox.showerror("Erro Estatísticas Globais", str(e))

    # ------------------------------------------------------------------ ADMIN: FRAUDE
    def _log_fraude(self, msg: str):
        self.txt_fr_log.insert(tk.END, msg + "\n")
        self.txt_fr_log.see(tk.END)

    def _simular_fraude(self):
        cod = self.cb_fr_lote.get()
        if not cod:
            return
        try:
            nova_temp = float(self.ent_fr_temp.get().strip().replace(",", "."))
            id_lote = self.fr_lotes[cod]
            # Simulação DBA (ligação dbo sem impersonação para demonstrar Secção 9)
            with get_connection(perfil=None) as conn:
                cur = conn.cursor()
                cur.execute("SELECT TOP 1 id_evento, temperatura FROM dbo.EVENTO WHERE id_lote = ? ORDER BY id_evento", (id_lote,))
                ev = cur.fetchone()
                if not ev:
                    raise ValueError("Lote sem eventos.")
                id_ev, temp_orig = ev[0], ev[1]

                if self.fraude_backup is None:
                    self.fraude_backup = (id_ev, temp_orig, cod)

                cur.execute("DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO")
                cur.execute("UPDATE dbo.EVENTO SET temperatura = ? WHERE id_evento = ?", (nova_temp, id_ev))
                cur.execute("ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO")
                conn.commit()

            self._log_fraude(
                f"[FRAUDE SIMULADA] Lote {cod} | Evento #{id_ev}: temperatura alterada de {temp_orig}°C para {nova_temp}°C diretamente na BD."
            )
        except Exception as e:
            messagebox.showerror("Erro na Simulação", str(e))

    def _validar_fraude(self):
        cod = self.cb_fr_lote.get()
        if not cod:
            return
        try:
            id_lote = self.fr_lotes[cod]
            res, bl = validar_cadeia_lote(self.perfil, id_lote, self.id_utilizador)
            self._log_fraude(f"[VALIDAÇÃO] Lote {cod} -> resultado = '{res}', bloco_falha = {bl}")
            self._atualizar_auditoria()
            if res != "valida":
                messagebox.showerror("Fraude Detetada!", f"A validação detetou '{res}' no Bloco #{bl}!")
            else:
                messagebox.showinfo("Cadeia Válida", f"Lote '{cod}' está íntegro (valida).")
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _repor_fraude(self):
        if not self.fraude_backup:
            messagebox.showinfo("Info", "Não existe nenhuma simulação de fraude pendente de reposição.")
            return
        id_ev, temp_orig, cod = self.fraude_backup
        try:
            with get_connection(perfil=None) as conn:
                cur = conn.cursor()
                cur.execute("DISABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO")
                cur.execute("UPDATE dbo.EVENTO SET temperatura = ? WHERE id_evento = ?", (temp_orig, id_ev))
                cur.execute("ENABLE TRIGGER dbo.trg_Evento_Imutavel ON dbo.EVENTO")
                conn.commit()
            self.fraude_backup = None
            self._log_fraude(f"[REPOSTO] Lote {cod} | Evento #{id_ev}: temperatura reposta para {temp_orig}°C.")
        except Exception as e:
            messagebox.showerror("Erro ao Repor", str(e))

    # ------------------------------------------------------------------ ADMIN: UTILIZADORES
    def _atualizar_utilizadores(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT u.id_utilizador, u.username, u.perfil, u.notificacoes_ativas,
                           COALESCE(e.nome, lj.codigo_interno + ' - ' + lj.cidade, '-') AS entidade
                    FROM dbo.UTILIZADOR u
                    LEFT JOIN dbo.EMPRESA e ON e.id_empresa = u.id_empresa
                    LEFT JOIN dbo.LOJA lj ON lj.id_loja = u.id_loja
                    ORDER BY u.id_utilizador
                """)
                self._preencher_treeview(self.tree_users, cur)
        except Exception as e:
            messagebox.showerror("Erro Utilizadores", str(e))

    def _criar_utilizador(self):
        try:
            uname = self.ent_u_name.get().strip()
            pw = self.ent_u_pass.get()
            perf = self.cb_u_perf.get()
            if not uname or not pw:
                raise ValueError("Preenche username e password.")

            id_emp = self.empresas_map.get(self.cb_u_emp.get()) if perf == "operador" else None
            id_loja = self.lojas_map.get(self.cb_u_loja.get()) if perf == "gestor_loja" else None

            if perf == "operador" and not id_emp:
                raise ValueError("Um operador tem de estar associado a uma empresa.")
            if perf == "gestor_loja" and not id_loja:
                raise ValueError("Um gestor de loja tem de estar associado a uma loja.")

            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO dbo.UTILIZADOR
                        (username, password_hash, perfil, notificacoes_ativas, id_empresa, id_loja)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (uname, hash_password(pw), perf, id_emp, id_loja),
                )
                conn.commit()
            self.ent_u_name.delete(0, tk.END)
            self.ent_u_pass.delete(0, tk.END)
            messagebox.showinfo("Sucesso", f"Utilizador '{uname}' ({perf}) criado com sucesso!")
            self._atualizar_utilizadores()
        except Exception as e:
            messagebox.showerror("Erro ao Criar Utilizador", str(e))

    def _apagar_utilizador(self):
        sel = self.tree_users.selection()
        if not sel:
            return
        vals = self.tree_users.item(sel[0], "values")
        uid, uname = int(vals[0]), vals[1]
        if uid == self.id_utilizador:
            messagebox.showwarning("Aviso", "Não podes apagar o próprio utilizador autenticado.")
            return
        if not messagebox.askyesno("Confirmar", f"Apagar o utilizador '{uname}'?"):
            return
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("DELETE FROM dbo.UTILIZADOR WHERE id_utilizador = ?", (uid,))
                conn.commit()
            self._atualizar_utilizadores()
        except Exception as e:
            messagebox.showerror("Erro ao Apagar", f"Não foi possível apagar (pode ter registos associados):\n{e}")


if __name__ == "__main__":
    user = pedir_login(
        "App C - Consumidor e Auditoria",
        perfis_permitidos=("consumidor", "administrador"),
        dica_credenciais="consumidor, maria_c, admin, auditor",
    )
    if user:
        app = AppC(user)
        app.mainloop()
