import csv
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta
from db_config import get_connection, hash_bytes
from dal import (
    TIPOS_EVENTO_PRODUTOR,
    TIPOS_EVENTO_VALIDOS,
    TIPOS_DOCUMENTO,
    pedir_login,
    registar_evento_bloco,
    resolver_alerta,
    atualizar_notificacoes,
)


class AppA(tk.Tk):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.perfil = user["perfil"]
        self.id_utilizador = user["id_utilizador"]
        self.id_empresa_user = user["id_empresa"]

        self.title(f"App A - Produtores e Intermediários ({user['username']} | {user['nome_entidade']})")
        self.geometry("1120x720")
        self.minsize(960, 600)

        self.produtos = {}
        self.empresas = {}
        self.empresas_por_gln = {}
        self.lojas_por_gln = {}
        self.lotes = {}
        self.lotes_por_codigo = {}
        self.lote_data_prod = {}
        self.eventos_lote_atual = {}
        self.csv_linhas_validas = []
        self.csv_erros = []

        self._carregar_dados_base()
        self._construir_ui()
        self._recarregar_tudo()
        self._notificar_alertas_alta()

    def _carregar_dados_base(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()

                cur.execute("SELECT id_produto, ean, nome FROM dbo.PRODUTO ORDER BY nome")
                self.produtos = {f"{ean} | {nome}": pid for pid, ean, nome in cur.fetchall()}

                cur.execute("SELECT id_empresa, gln, nome FROM dbo.EMPRESA ORDER BY nome")
                rows_emp = cur.fetchall()
                self.empresas = {f"{gln} | {nome}": eid for eid, gln, nome in rows_emp}
                self.empresas_por_gln = {str(gln).strip(): eid for eid, gln, _ in rows_emp}

                cur.execute("SELECT id_loja, gln FROM dbo.LOJA")
                self.lojas_por_gln = {str(gln).strip(): lid for lid, gln in cur.fetchall()}

                cur.execute("""
                    SELECT l.id_lote, l.codigo_lote, p.nome, l.estado, l.data_producao
                    FROM dbo.LOTE l
                    JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                    ORDER BY l.id_lote DESC
                """)
                rows_lt = cur.fetchall()
                self.lotes = {f"{cod} | {nome} [{est}]": lid for lid, cod, nome, est, _ in rows_lt}
                self.lotes_por_codigo = {str(cod).strip(): lid for lid, cod, _, _, _ in rows_lt}
                self.lote_data_prod = {lid: d_prod for lid, _, _, _, d_prod in rows_lt}
        except Exception as e:
            messagebox.showerror("Erro de Ligação", f"Não foi possível carregar dados da BD:\n{e}")

    def _notificar_alertas_alta(self):
        if not self.user.get("notificacoes_ativas"):
            return
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM dbo.vw_AlertasAtivos WHERE prioridade = 'alta' AND id_empresa_origem = ?",
                    (self.id_empresa_user,),
                )
                n = cur.fetchone()[0]
            if n > 0:
                messagebox.showwarning(
                    "Alertas de Prioridade Alta",
                    f"Existem {n} alerta(s) ativo(s) de prioridade ALTA em lotes da sua empresa.",
                )
        except Exception:
            pass

    def _construir_ui(self):
        topo = ttk.Frame(self, padding=10)
        topo.pack(fill="x")

        ttk.Label(
            topo,
            text=f"App A - Produtores e Intermediários  |  Empresa: {self.user['nome_entidade']}",
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left")

        self.var_notif = tk.BooleanVar(value=self.user["notificacoes_ativas"])
        ttk.Checkbutton(
            topo,
            text="Notificações Alta Prioridade",
            variable=self.var_notif,
            command=self._toggle_notificacoes,
        ).pack(side="right", padx=(10, 0))
        ttk.Button(topo, text="Atualizar Dados", command=self._recarregar_tudo).pack(side="right")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.tab_lote = ttk.Frame(notebook, padding=12)
        self.tab_evento = ttk.Frame(notebook, padding=12)
        self.tab_corr_doc = ttk.Frame(notebook, padding=12)
        self.tab_csv = ttk.Frame(notebook, padding=12)
        self.tab_alertas = ttk.Frame(notebook, padding=10)

        notebook.add(self.tab_lote, text="1. Criar / Consultar Lotes")
        notebook.add(self.tab_evento, text="2. Registar Evento / Recolha")
        notebook.add(self.tab_corr_doc, text="3. Correções e Documentos")
        notebook.add(self.tab_csv, text="4. Importar Eventos CSV")
        notebook.add(self.tab_alertas, text="5. Alertas e Certificações")

        self._construir_tab_lote()
        self._construir_tab_evento()
        self._construir_tab_corr_doc()
        self._construir_tab_csv()
        self._construir_tab_alertas()

    # ------------------------------------------------------------------ TAB 1
    def _construir_tab_lote(self):
        frm = ttk.LabelFrame(self.tab_lote, text="Novo Lote (RF02)", padding=12)
        frm.pack(fill="x", pady=(0, 10))

        ttk.Label(frm, text="Código do Lote:").grid(row=0, column=0, sticky="w", pady=4, padx=6)
        self.ent_lt_cod = ttk.Entry(frm, width=28)
        self.ent_lt_cod.insert(0, f"LOTE-{datetime.now().strftime('%Y%m%d-%H%M')}")
        self.ent_lt_cod.grid(row=0, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Produto:").grid(row=0, column=2, sticky="w", pady=4, padx=6)
        self.cb_lt_prod = ttk.Combobox(frm, state="readonly", width=40)
        self.cb_lt_prod.grid(row=0, column=3, sticky="w", pady=4, padx=6)

        hoje = datetime.now().strftime("%Y-%m-%d")
        val = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")

        ttk.Label(frm, text="Data Produção (YYYY-MM-DD):").grid(row=1, column=0, sticky="w", pady=4, padx=6)
        self.ent_lt_prod = ttk.Entry(frm, width=20)
        self.ent_lt_prod.insert(0, hoje)
        self.ent_lt_prod.grid(row=1, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Data Validade (YYYY-MM-DD):").grid(row=1, column=2, sticky="w", pady=4, padx=6)
        self.ent_lt_val = ttk.Entry(frm, width=20)
        self.ent_lt_val.insert(0, val)
        self.ent_lt_val.grid(row=1, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="Quantidade Inicial (ex: 100.5):").grid(row=2, column=0, sticky="w", pady=4, padx=6)
        self.ent_lt_qtd = ttk.Entry(frm, width=20)
        self.ent_lt_qtd.insert(0, "100.0")
        self.ent_lt_qtd.grid(row=2, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm, text="País de Origem:").grid(row=2, column=2, sticky="w", pady=4, padx=6)
        self.ent_lt_pais = ttk.Entry(frm, width=25)
        self.ent_lt_pais.insert(0, "Portugal")
        self.ent_lt_pais.grid(row=2, column=3, sticky="w", pady=4, padx=6)

        ttk.Button(frm, text="Criar Lote para a Minha Empresa", command=self._criar_lote).grid(
            row=3, column=1, sticky="w", pady=10, padx=6
        )

        frm_lista = ttk.LabelFrame(self.tab_lote, text="Lotes da Minha Empresa / Rede", padding=6)
        frm_lista.pack(fill="both", expand=True)

        self.var_so_meus = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frm_lista,
            text="Mostrar apenas lotes criados pela minha empresa",
            variable=self.var_so_meus,
            command=self._atualizar_tabelas,
        ).pack(anchor="w", pady=(0, 4))

        self.tree_lotes = ttk.Treeview(frm_lista, show="headings")
        sy = ttk.Scrollbar(frm_lista, orient="vertical", command=self.tree_lotes.yview)
        self.tree_lotes.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_lotes.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 2
    def _construir_tab_evento(self):
        frm = ttk.LabelFrame(self.tab_evento, text="Registar Evento Selado no BookLedger (RF03)", padding=14)
        frm.pack(fill="x", pady=(0, 12))

        ttk.Label(frm, text="Lote:").grid(row=0, column=0, sticky="w", pady=5, padx=6)
        self.cb_ev_lote = ttk.Combobox(frm, state="readonly", width=48)
        self.cb_ev_lote.grid(row=0, column=1, columnspan=3, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Tipo de Evento:").grid(row=1, column=0, sticky="w", pady=5, padx=6)
        self.cb_ev_tipo = ttk.Combobox(frm, values=TIPOS_EVENTO_PRODUTOR, state="readonly", width=22)
        self.cb_ev_tipo.current(0)
        self.cb_ev_tipo.grid(row=1, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Temperatura (°C):").grid(row=1, column=2, sticky="w", pady=5, padx=6)
        self.ent_ev_temp = ttk.Entry(frm, width=16)
        self.ent_ev_temp.insert(0, "2.0")
        self.ent_ev_temp.grid(row=1, column=3, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Localização:").grid(row=2, column=0, sticky="w", pady=5, padx=6)
        self.ent_ev_loc = ttk.Entry(frm, width=36)
        self.ent_ev_loc.insert(0, "Unidade de Produção")
        self.ent_ev_loc.grid(row=2, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Observações:").grid(row=2, column=2, sticky="w", pady=5, padx=6)
        self.ent_ev_obs = ttk.Entry(frm, width=36)
        self.ent_ev_obs.grid(row=2, column=3, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Origem (se Transporte):").grid(row=3, column=0, sticky="w", pady=5, padx=6)
        self.ent_ev_origem = ttk.Entry(frm, width=30)
        self.ent_ev_origem.grid(row=3, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Destino (se Transporte):").grid(row=3, column=2, sticky="w", pady=5, padx=6)
        self.ent_ev_destino = ttk.Entry(frm, width=30)
        self.ent_ev_destino.grid(row=3, column=3, sticky="w", pady=5, padx=6)

        ttk.Button(frm, text="Registar Evento no BookLedger", command=self._registar_evento).grid(
            row=4, column=1, sticky="w", pady=12, padx=6
        )

        frm_rec = ttk.LabelFrame(self.tab_evento, text="Recolha de Lote (Gera Bloco Recolha + Alerta Crítico)", padding=14)
        frm_rec.pack(fill="x")

        ttk.Label(frm_rec, text="Lote a Recolher:").grid(row=0, column=0, sticky="w", pady=5, padx=6)
        self.cb_rec_lote = ttk.Combobox(frm_rec, state="readonly", width=45)
        self.cb_rec_lote.grid(row=0, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm_rec, text="Motivo da Recolha:").grid(row=1, column=0, sticky="w", pady=5, padx=6)
        self.ent_rec_motivo = ttk.Entry(frm_rec, width=48)
        self.ent_rec_motivo.insert(0, "Alerta sanitário / Não conformidade detetada")
        self.ent_rec_motivo.grid(row=1, column=1, sticky="w", pady=5, padx=6)

        ttk.Button(frm_rec, text="Registar Evento de RECOLHA", command=self._recolher_lote).grid(
            row=2, column=1, sticky="w", pady=10, padx=6
        )

    # ------------------------------------------------------------------ TAB 3
    def _construir_tab_corr_doc(self):
        frm_c = ttk.LabelFrame(self.tab_corr_doc, text="Registar Correção por Novo Bloco (apenas eventos da minha empresa)", padding=10)
        frm_c.pack(fill="x", pady=(0, 12))

        ttk.Label(frm_c, text="Lote:").grid(row=0, column=0, sticky="w", pady=4, padx=6)
        self.cb_corr_lote = ttk.Combobox(frm_c, state="readonly", width=42)
        self.cb_corr_lote.grid(row=0, column=1, sticky="w", pady=4, padx=6)
        self.cb_corr_lote.bind("<<ComboboxSelected>>", lambda _e: self._carregar_eventos_do_lote())

        ttk.Label(frm_c, text="Evento Errado:").grid(row=1, column=0, sticky="w", pady=4, padx=6)
        self.cb_corr_ev = ttk.Combobox(frm_c, state="readonly", width=62)
        self.cb_corr_ev.grid(row=1, column=1, columnspan=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm_c, text="Nova Localização:").grid(row=2, column=0, sticky="w", pady=4, padx=6)
        self.ent_corr_loc = ttk.Entry(frm_c, width=30)
        self.ent_corr_loc.insert(0, "Localização Corrigida")
        self.ent_corr_loc.grid(row=2, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm_c, text="Nova Temp (°C):").grid(row=2, column=2, sticky="w", pady=4, padx=6)
        self.ent_corr_temp = ttk.Entry(frm_c, width=14)
        self.ent_corr_temp.insert(0, "1.5")
        self.ent_corr_temp.grid(row=2, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm_c, text="Motivo da Correção:").grid(row=3, column=0, sticky="w", pady=4, padx=6)
        self.ent_corr_motivo = ttk.Entry(frm_c, width=62)
        self.ent_corr_motivo.insert(0, "Correção de leitura incorreta do sensor de temperatura")
        self.ent_corr_motivo.grid(row=3, column=1, columnspan=3, sticky="w", pady=4, padx=6)

        ttk.Button(frm_c, text="Selar Evento de Correção", command=self._registar_correcao).grid(
            row=4, column=1, sticky="w", pady=8, padx=6
        )

        frm_d = ttk.LabelFrame(self.tab_corr_doc, text="Associar Documento a um Evento (RF04)", padding=10)
        frm_d.pack(fill="both", expand=True)

        ttk.Label(frm_d, text="Evento Alvo:").grid(row=0, column=0, sticky="w", pady=4, padx=6)
        self.cb_doc_ev = ttk.Combobox(frm_d, state="readonly", width=62)
        self.cb_doc_ev.grid(row=0, column=1, columnspan=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm_d, text="Tipo Documento:").grid(row=1, column=0, sticky="w", pady=4, padx=6)
        self.cb_doc_tipo = ttk.Combobox(
            frm_d,
            values=[desc for _, desc in TIPOS_DOCUMENTO],
            state="readonly",
            width=36,
        )
        self.cb_doc_tipo.current(0)
        self.cb_doc_tipo.grid(row=1, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm_d, text="Referência:").grid(row=1, column=2, sticky="w", pady=4, padx=6)
        self.ent_doc_ref = ttk.Entry(frm_d, width=22)
        self.ent_doc_ref.insert(0, f"DOC-{datetime.now().strftime('%Y%m%d%H%M')}")
        self.ent_doc_ref.grid(row=1, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm_d, text="Entidade Emissora:").grid(row=2, column=0, sticky="w", pady=4, padx=6)
        self.ent_doc_ent = ttk.Entry(frm_d, width=36)
        self.ent_doc_ent.insert(0, self.user["nome_entidade"])
        self.ent_doc_ent.grid(row=2, column=1, sticky="w", pady=4, padx=6)

        ttk.Label(frm_d, text="Data Emissão:").grid(row=2, column=2, sticky="w", pady=4, padx=6)
        self.ent_doc_data = ttk.Entry(frm_d, width=16)
        self.ent_doc_data.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_doc_data.grid(row=2, column=3, sticky="w", pady=4, padx=6)

        ttk.Label(frm_d, text="Ficheiro (opcional p/ SHA-256):").grid(row=3, column=0, sticky="w", pady=4, padx=6)
        self.ent_doc_fich = ttk.Entry(frm_d, width=42)
        self.ent_doc_fich.grid(row=3, column=1, columnspan=2, sticky="ew", pady=4, padx=6)
        ttk.Button(frm_d, text="Escolher Ficheiro...", command=self._escolher_ficheiro_doc).grid(
            row=3, column=3, sticky="w", pady=4, padx=6
        )

        ttk.Button(frm_d, text="Associar Documento", command=self._associar_documento).grid(
            row=4, column=1, sticky="w", pady=8, padx=6
        )

    # ------------------------------------------------------------------ TAB 4
    def _construir_tab_csv(self):
        bar = ttk.Frame(self.tab_csv)
        bar.pack(fill="x", pady=(0, 8))

        ttk.Button(bar, text="1. Selecionar e Pré-visualizar CSV", command=self._previsualizar_csv).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="2. Importar Linhas Válidas", command=self._importar_csv_validas).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Ver Relatório de Erros", command=self._mostrar_relatorio_erros).pack(side="left")

        self.lbl_csv_resumo = ttk.Label(
            self.tab_csv,
            text="Seleciona um ficheiro CSV (ex.: dados/eventos_com_erros.csv) para validar antes de importar.",
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_csv_resumo.pack(anchor="w", pady=(0, 6))

        cols = ("linha", "estado", "codigo_lote", "tipo_evento", "data_hora", "localizacao", "temperatura", "detalhe")
        self.tree_csv = ttk.Treeview(self.tab_csv, columns=cols, show="headings")
        for c, txt, w in [
            ("linha", "Linha", 55),
            ("estado", "Estado", 75),
            ("codigo_lote", "Lote", 130),
            ("tipo_evento", "Tipo", 105),
            ("data_hora", "Data/Hora", 135),
            ("localizacao", "Localização", 150),
            ("temperatura", "Temp", 60),
            ("detalhe", "Validação / Erro", 320),
        ]:
            self.tree_csv.heading(c, text=txt)
            self.tree_csv.column(c, width=w, anchor="w")

        self.tree_csv.tag_configure("ok", background="#dcfce7")
        self.tree_csv.tag_configure("erro", background="#fee2e2")

        sy = ttk.Scrollbar(self.tab_csv, orient="vertical", command=self.tree_csv.yview)
        self.tree_csv.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_csv.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 5
    def _construir_tab_alertas(self):
        filtros = ttk.Frame(self.tab_alertas)
        filtros.pack(fill="x", pady=(0, 6))

        ttk.Label(filtros, text="Prioridade:").pack(side="left", padx=(0, 4))
        self.cb_al_prio = ttk.Combobox(filtros, values=["Todas", "alta", "media", "baixa"], state="readonly", width=10)
        self.cb_al_prio.current(0)
        self.cb_al_prio.pack(side="left", padx=(0, 10))

        ttk.Label(filtros, text="Nível:").pack(side="left", padx=(0, 4))
        self.cb_al_niv = ttk.Combobox(filtros, values=["Todos", "1", "2", "3", "4"], state="readonly", width=8)
        self.cb_al_niv.current(0)
        self.cb_al_niv.pack(side="left", padx=(0, 10))

        ttk.Button(filtros, text="Filtrar", command=self._atualizar_tabelas).pack(side="left", padx=(0, 10))
        ttk.Button(filtros, text="Resolver Alerta Selecionado", command=self._resolver_alerta_sel).pack(side="left")

        frm_al = ttk.LabelFrame(self.tab_alertas, text="Alertas Ativos", padding=6)
        frm_al.pack(fill="both", expand=True, pady=(0, 8))
        self.tree_alertas = ttk.Treeview(frm_al, show="headings", height=9)
        sy1 = ttk.Scrollbar(frm_al, orient="vertical", command=self.tree_alertas.yview)
        self.tree_alertas.configure(yscrollcommand=sy1.set)
        sy1.pack(side="right", fill="y")
        self.tree_alertas.pack(fill="both", expand=True)

        frm_cert = ttk.LabelFrame(self.tab_alertas, text="Certificações de Empresas", padding=6)
        frm_cert.pack(fill="both", expand=True)
        self.tree_cert = ttk.Treeview(frm_cert, show="headings", height=7)
        sy2 = ttk.Scrollbar(frm_cert, orient="vertical", command=self.tree_cert.yview)
        self.tree_cert.configure(yscrollcommand=sy2.set)
        sy2.pack(side="right", fill="y")
        self.tree_cert.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ HELPERS
    def _preencher_treeview(self, tree, cursor):
        for item in tree.get_children():
            tree.delete(item)
        colunas = [desc[0] for desc in cursor.description]
        tree["columns"] = colunas
        for col in colunas:
            tree.heading(col, text=col)
            tree.column(col, width=125, anchor="w")
        for row in cursor.fetchall():
            tree.insert("", "end", values=["" if v is None else str(v) for v in row])

    def _recarregar_tudo(self):
        self._carregar_dados_base()
        prod_keys = list(self.produtos.keys())
        lote_keys = list(self.lotes.keys())

        self.cb_lt_prod["values"] = prod_keys
        if prod_keys and not self.cb_lt_prod.get():
            self.cb_lt_prod.current(0)

        for cb in (self.cb_ev_lote, self.cb_rec_lote, self.cb_corr_lote):
            cb["values"] = lote_keys
            if lote_keys and not cb.get():
                cb.current(0)

        self._carregar_eventos_do_lote()
        self._atualizar_tabelas()

    def _carregar_eventos_do_lote(self):
        sel = self.cb_corr_lote.get()
        if not sel or sel not in self.lotes:
            return
        id_lote = self.lotes[sel]
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                # Apenas eventos registados pela própria empresa do operador
                cur.execute("""
                    SELECT id_evento, ordem, tipo_evento, data_hora, localizacao, temperatura
                    FROM dbo.EVENTO
                    WHERE id_lote = ? AND id_empresa = ?
                    ORDER BY id_evento DESC
                """, (id_lote, self.id_empresa_user))
                rows = cur.fetchall()
            self.eventos_lote_atual = {
                f"#{eid} (ord {ord_}) | {tipo} | {str(dh)[:16]} | {loc} | {temp}C": eid
                for eid, ord_, tipo, dh, loc, temp in rows
            }
            keys = list(self.eventos_lote_atual.keys())
            self.cb_corr_ev["values"] = keys
            self.cb_doc_ev["values"] = keys
            if keys:
                self.cb_corr_ev.current(0)
                self.cb_doc_ev.current(0)
            else:
                self.cb_corr_ev.set("")
                self.cb_doc_ev.set("")
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao carregar eventos do lote:\n{e}")

    def _atualizar_tabelas(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                if self.var_so_meus.get() and self.id_empresa_user:
                    cur.execute("""
                        SELECT l.codigo_lote, p.nome AS produto, e.nome AS produtor,
                               l.data_producao, l.data_validade, l.quantidade_inicial, l.estado
                        FROM dbo.LOTE l
                        JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                        JOIN dbo.EMPRESA e ON e.id_empresa = l.id_empresa_origem
                        WHERE l.id_empresa_origem = ?
                        ORDER BY l.id_lote DESC
                    """, (self.id_empresa_user,))
                else:
                    cur.execute("""
                        SELECT l.codigo_lote, p.nome AS produto, e.nome AS produtor,
                               l.data_producao, l.data_validade, l.quantidade_inicial, l.estado
                        FROM dbo.LOTE l
                        JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                        JOIN dbo.EMPRESA e ON e.id_empresa = l.id_empresa_origem
                        ORDER BY l.id_lote DESC
                    """)
                self._preencher_treeview(self.tree_lotes, cur)

                sql_al = """
                    SELECT id_alerta, codigo_lote, produto, prioridade, nivel_gravidade, motivo, data_hora_geracao
                    FROM dbo.vw_AlertasAtivos
                    WHERE 1=1
                """
                params = []
                if self.cb_al_prio.get() != "Todas":
                    sql_al += " AND prioridade = ?"
                    params.append(self.cb_al_prio.get())
                if self.cb_al_niv.get() != "Todos":
                    sql_al += " AND nivel_gravidade = ?"
                    params.append(int(self.cb_al_niv.get()))
                sql_al += " ORDER BY nivel_gravidade DESC, data_hora_geracao DESC"
                cur.execute(sql_al, params)
                self._preencher_treeview(self.tree_alertas, cur)

                cur.execute("""
                    SELECT e.nome AS empresa, c.tipo, c.organismo_emissor,
                           c.numero_certificado, c.data_validade
                    FROM dbo.CERTIFICACAO c
                    JOIN dbo.EMPRESA e ON e.id_empresa = c.id_empresa
                    ORDER BY c.data_validade
                """)
                self._preencher_treeview(self.tree_cert, cur)
        except Exception as e:
            messagebox.showerror("Erro ao carregar tabelas", str(e))

    # ------------------------------------------------------------------ ACTIONS
    def _toggle_notificacoes(self):
        try:
            atualizar_notificacoes(self.perfil, self.id_utilizador, self.var_notif.get())
            self.user["notificacoes_ativas"] = self.var_notif.get()
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível atualizar notificações:\n{e}")

    def _criar_lote(self):
        try:
            cod = self.ent_lt_cod.get().strip()
            if not cod:
                raise ValueError("Indica um código de lote.")
            id_prod = self.produtos[self.cb_lt_prod.get()]
            d_prod = self.ent_lt_prod.get().strip()
            d_val = self.ent_lt_val.get().strip()
            qtd = float(self.ent_lt_qtd.get().strip().replace(",", "."))
            pais = self.ent_lt_pais.get().strip()

            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO dbo.LOTE
                        (codigo_lote, id_produto, id_empresa_origem, data_producao,
                         data_validade, quantidade_inicial, pais_origem, estado)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'disponivel')
                """, (cod, id_prod, self.id_empresa_user, d_prod, d_val, qtd, pais))
                conn.commit()

            messagebox.showinfo("Sucesso", f"Lote '{cod}' criado com sucesso!")
            self.ent_lt_cod.delete(0, tk.END)
            self.ent_lt_cod.insert(0, f"LOTE-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Erro ao Criar Lote", str(e))

    def _registar_evento(self):
        try:
            id_lote = self.lotes[self.cb_ev_lote.get()]
            tipo = self.cb_ev_tipo.get().strip()
            loc = self.ent_ev_loc.get().strip()
            temp_txt = self.ent_ev_temp.get().strip().replace(",", ".")
            temp = float(temp_txt) if temp_txt else None
            obs = self.ent_ev_obs.get().strip() or None
            orig = self.ent_ev_origem.get().strip() or None
            dest = self.ent_ev_destino.get().strip() or None

            id_ev, id_bl = registar_evento_bloco(
                perfil=self.perfil,
                id_lote=id_lote,
                id_empresa=self.id_empresa_user,
                id_utilizador=self.id_utilizador,
                tipo_evento=tipo,
                localizacao=loc,
                temperatura=temp,
                observacoes=obs,
                origem=orig,
                destino=dest,
            )
            messagebox.showinfo("Sucesso", f"Evento #{id_ev} selado com Bloco #{id_bl} no BookLedger!")
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Erro ao Registar Evento", str(e))

    def _recolher_lote(self):
        sel = self.cb_rec_lote.get()
        if not sel:
            return
        if not messagebox.askyesno("Confirmar Recolha", f"Registar evento de RECOLHA selado para o lote?\n\n{sel}"):
            return
        try:
            id_lote = self.lotes[sel]
            motivo = self.ent_rec_motivo.get().strip() or "Recolha de lote"
            id_ev, id_bl = registar_evento_bloco(
                perfil=self.perfil,
                id_lote=id_lote,
                id_empresa=self.id_empresa_user,
                id_utilizador=self.id_utilizador,
                tipo_evento="Recolha",
                localizacao=self.user["nome_entidade"],
                observacoes=motivo,
            )
            messagebox.showinfo(
                "Lote Recolhido",
                f"Evento de Recolha #{id_ev} selado (Bloco #{id_bl}).\n"
                "Estado atualizado para 'recolhido' e alerta crítico gerado automaticamente.",
            )
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Erro ao Recolher Lote", str(e))

    def _registar_correcao(self):
        try:
            if not self.cb_corr_ev.get():
                raise ValueError("Este lote não tem eventos da sua empresa para corrigir.")
            id_lote = self.lotes[self.cb_corr_lote.get()]
            id_ev_errado = self.eventos_lote_atual[self.cb_corr_ev.get()]
            loc = self.ent_corr_loc.get().strip()
            temp_txt = self.ent_corr_temp.get().strip().replace(",", ".")
            temp = float(temp_txt) if temp_txt else None
            motivo = self.ent_corr_motivo.get().strip()
            if not motivo:
                raise ValueError("Indica o motivo da correção.")

            id_ev, id_bl = registar_evento_bloco(
                perfil=self.perfil,
                id_lote=id_lote,
                id_empresa=self.id_empresa_user,
                id_utilizador=self.id_utilizador,
                id_evento_corrigido=id_ev_errado,
                tipo_evento="Correcao",
                localizacao=loc,
                temperatura=temp,
                observacoes=f"Correção ao evento #{id_ev_errado}: {motivo}",
            )
            messagebox.showinfo(
                "Correção Selada",
                f"Novo evento de Correção #{id_ev} selado com Bloco #{id_bl}.\n"
                f"O evento original #{id_ev_errado} permanece inalterado no histórico.",
            )
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Erro na Correção", str(e))

    def _escolher_ficheiro_doc(self):
        caminho = filedialog.askopenfilename(title="Selecionar ficheiro de documento")
        if caminho:
            self.ent_doc_fich.delete(0, tk.END)
            self.ent_doc_fich.insert(0, caminho)

    def _associar_documento(self):
        try:
            if not self.cb_doc_ev.get():
                raise ValueError("Este lote não tem eventos da sua empresa para associar documento.")
            id_ev = self.eventos_lote_atual[self.cb_doc_ev.get()]
            tipo_doc = self.cb_doc_tipo.get().split(" - ")[0].strip()
            ref = self.ent_doc_ref.get().strip()
            ent = self.ent_doc_ent.get().strip()
            dt = self.ent_doc_data.get().strip() or None
            fich = self.ent_doc_fich.get().strip()

            if not ref:
                raise ValueError("Indica a referência do documento.")

            if fich and os.path.isfile(fich):
                with open(fich, "rb") as f:
                    h = hash_bytes(f.read())
            else:
                h = hash_bytes(f"{id_ev}|{tipo_doc}|{ref}|{ent}|{dt}".encode("utf-8"))

            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO dbo.DOCUMENTO
                        (id_evento, tipo_documento, referencia, data_emissao, entidade_emissora, hash_ficheiro)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (id_ev, tipo_doc, ref, dt, ent, h),
                )
                conn.commit()
            messagebox.showinfo("Sucesso", f"Documento '{ref}' ({tipo_doc}) associado ao evento #{id_ev}.\nHash SHA-256: {h[:16]}...")
        except Exception as e:
            messagebox.showerror("Erro ao Associar Documento", str(e))

    def _previsualizar_csv(self):
        pasta_dados = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dados")
        caminho = filedialog.askopenfilename(
            title="Selecionar CSV de eventos",
            initialdir=pasta_dados if os.path.isdir(pasta_dados) else None,
            filetypes=[("Ficheiros CSV", "*.csv"), ("Todos os ficheiros", "*.*")],
        )
        if not caminho:
            return

        for item in self.tree_csv.get_children():
            self.tree_csv.delete(item)
        self.csv_linhas_validas = []
        self.csv_erros = []

        try:
            with open(caminho, "r", encoding="utf-8-sig", newline="") as f:
                amostra = f.read(1024)
                f.seek(0)
                delim = ";" if amostra.count(";") > amostra.count(",") else ","
                leitor = csv.DictReader(f, delimiter=delim)
                leitor.fieldnames = [c.strip() for c in leitor.fieldnames]
                linhas = list(leitor)
        except Exception as e:
            messagebox.showerror("Erro ao ler CSV", str(e))
            return

        for idx, row in enumerate(linhas, start=2):
            erros = []
            cod_lote = (row.get("codigo_lote") or "").strip()
            tipo_ev = (row.get("tipo_evento") or "").strip()
            data_h = (row.get("data_hora") or "").strip()
            loc = (row.get("localizacao") or "").strip()
            gln_ent = (row.get("gln_entidade") or "").strip()
            temp_s = (row.get("temperatura") or "").strip()
            lat_s = (row.get("latitude") or "").strip()
            lon_s = (row.get("longitude") or "").strip()
            obs = (row.get("observacoes") or "").strip() or None

            id_lote = self.lotes_por_codigo.get(cod_lote)
            if not id_lote:
                erros.append(f"Lote inexistente ('{cod_lote}')")

            if tipo_ev not in TIPOS_EVENTO_VALIDOS:
                erros.append(f"Tipo inválido ('{tipo_ev}')")
            elif tipo_ev == "Correcao":
                erros.append("Correções sem evento corrigido devem ser registadas na aba Correções")

            if not loc:
                erros.append("Localização em falta")

            if not data_h:
                erros.append("Data/hora em falta")
            else:
                try:
                    dt_ev = datetime.fromisoformat(data_h.replace(" ", "T"))
                    if id_lote and dt_ev.date() < self.lote_data_prod[id_lote]:
                        erros.append(f"Data anterior à produção do lote ({self.lote_data_prod[id_lote]})")
                except ValueError:
                    erros.append(f"Data/hora inválida ('{data_h}')")

            temp_val = None
            if temp_s != "":
                try:
                    temp_val = float(temp_s.replace(",", "."))
                    if temp_val < -80 or temp_val > 100:
                        erros.append(f"Temperatura fora de gama física ({temp_val}°C)")
                except ValueError:
                    erros.append(f"Temperatura não numérica ('{temp_s}')")

            lat_val, lon_val = None, None
            if lat_s != "":
                try:
                    lat_val = float(lat_s.replace(",", "."))
                    if not (-90 <= lat_val <= 90):
                        erros.append(f"Latitude fora de [-90, 90] ({lat_val})")
                except ValueError:
                    erros.append(f"Latitude inválida ('{lat_s}')")

            if lon_s != "":
                try:
                    lon_val = float(lon_s.replace(",", "."))
                    if not (-180 <= lon_val <= 180):
                        erros.append(f"Longitude fora de [-180, 180] ({lon_val})")
                except ValueError:
                    erros.append(f"Longitude inválida ('{lon_s}')")

            id_loja = self.lojas_por_gln.get(gln_ent) if gln_ent else None
            id_emp = self.empresas_por_gln.get(gln_ent) if (gln_ent and id_loja is None) else None
            if gln_ent and id_loja is None and id_emp is None:
                erros.append(f"GLN entidade desconhecido ('{gln_ent}')")
            elif gln_ent and (id_loja is not None or id_emp != self.id_empresa_user):
                erros.append("GLN pertence a outra empresa/loja")
            if not gln_ent:
                id_emp = self.id_empresa_user

            if erros:
                msg = "; ".join(erros)
                self.csv_erros.append((idx, cod_lote, msg))
                self.tree_csv.insert("", "end", values=(idx, "ERRO", cod_lote, tipo_ev, data_h, loc, temp_s, msg), tags=("erro",))
            else:
                self.csv_linhas_validas.append({
                    "linha": idx,
                    "id_lote": id_lote,
                    "id_empresa": id_emp,
                    "id_loja": None,
                    "tipo_evento": tipo_ev,
                    "data_hora": data_h,
                    "localizacao": loc,
                    "latitude": lat_val,
                    "longitude": lon_val,
                    "temperatura": temp_val,
                    "observacoes": obs,
                })
                self.tree_csv.insert("", "end", values=(idx, "OK", cod_lote, tipo_ev, data_h, loc, temp_s, "Válido para importação"), tags=("ok",))

        self.lbl_csv_resumo.config(
            text=f"Ficheiro: {os.path.basename(caminho)} | Total: {len(linhas)} | Válidas: {len(self.csv_linhas_validas)} | Inválidas: {len(self.csv_erros)}"
        )

    def _importar_csv_validas(self):
        if not self.csv_linhas_validas:
            messagebox.showinfo("Nada a importar", "Não há linhas válidas carregadas na pré-visualização.")
            return
        ins, falhas = 0, 0
        for item in self.csv_linhas_validas:
            try:
                registar_evento_bloco(
                    perfil=self.perfil,
                    id_lote=item["id_lote"],
                    id_empresa=item["id_empresa"],
                    id_loja=item["id_loja"],
                    id_utilizador=self.id_utilizador,
                    tipo_evento=item["tipo_evento"],
                    data_hora=item["data_hora"],
                    localizacao=item["localizacao"],
                    latitude=item["latitude"],
                    longitude=item["longitude"],
                    temperatura=item["temperatura"],
                    observacoes=item["observacoes"],
                )
                ins += 1
            except Exception as e:
                falhas += 1
                self.csv_erros.append((item["linha"], str(item["id_lote"]), f"Erro BD: {e}"))

        self.csv_linhas_validas = []
        messagebox.showinfo(
            "Importação Concluída",
            f"Importadas e seladas: {ins} linha(s).\nFalhas na BD: {falhas}.\nLinhas rejeitadas na validação: {len(self.csv_erros)}.",
        )
        self._recarregar_tudo()

    def _mostrar_relatorio_erros(self):
        if not self.csv_erros:
            messagebox.showinfo("Relatório de Erros", "Não existem erros registados no último CSV analisado.")
            return
        texto = "\n".join([f"Linha {ln} [Lote: {lt}]: {msg}" for ln, lt, msg in self.csv_erros])
        win = tk.Toplevel(self)
        win.title("Relatório de Erros de Importação CSV")
        win.geometry("700x400")
        txt = tk.Text(win, wrap="word", padx=10, pady=10)
        txt.insert("1.0", f"Total de linhas inválidas: {len(self.csv_erros)}\n{'=' * 60}\n\n{texto}")
        txt.config(state="disabled")
        txt.pack(fill="both", expand=True)

    def _resolver_alerta_sel(self):
        sel = self.tree_alertas.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Seleciona primeiro um alerta na tabela.")
            return
        id_alerta = int(self.tree_alertas.item(sel[0], "values")[0])
        try:
            resolver_alerta(self.perfil, id_alerta, self.id_utilizador)
            messagebox.showinfo("Sucesso", f"Alerta #{id_alerta} marcado como resolvido.")
            self._atualizar_tabelas()
        except Exception as e:
            messagebox.showerror("Erro", str(e))


if __name__ == "__main__":
    user = pedir_login(
        "App A - Produtores e Intermediários",
        perfis_permitidos=("operador",),
        dica_credenciais="operador1 .. operador5",
    )
    if user:
        app = AppA(user)
        app.mainloop()
