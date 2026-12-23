import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from db_config import get_connection
from dal import (
    TIPOS_EVENTO_LOJA,
    pedir_login,
    registar_evento_bloco,
    resolver_alerta,
    atualizar_notificacoes,
)


class AppB(tk.Tk):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.perfil = user["perfil"]
        self.id_utilizador = user["id_utilizador"]
        self.id_loja_user = user["id_loja"]

        self.title(f"App B - Gestão de Loja ({user['username']} | {user['nome_entidade']})")
        self.geometry("1080x690")
        self.minsize(920, 560)

        self.lotes = {}

        self._carregar_dados_base()
        self._construir_ui()
        self._recarregar_tudo()
        self._notificar_alertas_alta()

    def _carregar_dados_base(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT l.id_lote, l.codigo_lote, p.nome, l.estado
                    FROM dbo.LOTE l
                    JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                    ORDER BY l.id_lote DESC
                """)
                self.lotes = {f"{cod} | {nome} [{est}]": lid for lid, cod, nome, est in cur.fetchall()}
        except Exception as e:
            messagebox.showerror("Erro de Ligação", f"Não foi possível carregar dados da BD:\n{e}")

    def _notificar_alertas_alta(self):
        if not self.user.get("notificacoes_ativas"):
            return
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM dbo.vw_AlertasAtivos WHERE prioridade = 'alta'")
                n = cur.fetchone()[0]
            if n > 0:
                messagebox.showwarning(
                    "Alertas de Prioridade Alta",
                    f"Existem {n} alerta(s) ativo(s) de prioridade ALTA (quebras de frio / recolhas).",
                )
        except Exception:
            pass

    def _construir_ui(self):
        topo = ttk.Frame(self, padding=10)
        topo.pack(fill="x")

        ttk.Label(
            topo,
            text=f"App B - Gestão de Loja  |  {self.user['nome_entidade']}",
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

        self.tab_venda = ttk.Frame(notebook, padding=12)
        self.tab_evento = ttk.Frame(notebook, padding=12)
        self.tab_alertas = ttk.Frame(notebook, padding=10)
        self.tab_stats = ttk.Frame(notebook, padding=12)

        notebook.add(self.tab_venda, text="1. Vendas e Stock")
        notebook.add(self.tab_evento, text="2. Receção / Eventos em Loja")
        notebook.add(self.tab_alertas, text="3. Gestão de Alertas")
        notebook.add(self.tab_stats, text="4. Estatísticas da Loja")

        self._construir_tab_venda()
        self._construir_tab_evento()
        self._construir_tab_alertas()
        self._construir_tab_stats()

    # ------------------------------------------------------------------ TAB 1
    def _construir_tab_venda(self):
        frm = ttk.LabelFrame(self.tab_venda, text="Registar Venda (sela evento Venda no BookLedger - RF06 / Teste 6)", padding=12)
        frm.pack(fill="x", pady=(0, 10))

        ttk.Label(frm, text="Lote:").grid(row=0, column=0, sticky="w", pady=5, padx=6)
        self.cb_venda_lote = ttk.Combobox(frm, state="readonly", width=48)
        self.cb_venda_lote.grid(row=0, column=1, columnspan=3, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Quantidade (ex: 1.5):").grid(row=1, column=0, sticky="w", pady=5, padx=6)
        self.ent_venda_qtd = ttk.Entry(frm, width=18)
        self.ent_venda_qtd.insert(0, "1.0")
        self.ent_venda_qtd.grid(row=1, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Preço Unitário (€):").grid(row=1, column=2, sticky="w", pady=5, padx=6)
        self.ent_venda_preco = ttk.Entry(frm, width=18)
        self.ent_venda_preco.insert(0, "4.99")
        self.ent_venda_preco.grid(row=1, column=3, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Data/Hora:").grid(row=2, column=0, sticky="w", pady=5, padx=6)
        self.ent_venda_data = ttk.Entry(frm, width=22)
        self.ent_venda_data.insert(0, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.ent_venda_data.grid(row=2, column=1, sticky="w", pady=5, padx=6)

        ttk.Button(frm, text="Registar Venda na Loja", command=self._registar_venda).grid(
            row=2, column=2, columnspan=2, sticky="w", pady=8, padx=6
        )

        frm_st = ttk.LabelFrame(self.tab_venda, text="Stock Disponível por Lote (vw_StockPorLote)", padding=6)
        frm_st.pack(fill="both", expand=True)
        self.tree_stock = ttk.Treeview(frm_st, show="headings")
        sy = ttk.Scrollbar(frm_st, orient="vertical", command=self.tree_stock.yview)
        self.tree_stock.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_stock.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 2
    def _construir_tab_evento(self):
        frm = ttk.LabelFrame(self.tab_evento, text="Registar Receção ou Evento em Loja (BookLedger)", padding=14)
        frm.pack(fill="x", anchor="n")

        ttk.Label(frm, text="Lote:").grid(row=0, column=0, sticky="w", pady=5, padx=6)
        self.cb_ev_lote = ttk.Combobox(frm, state="readonly", width=48)
        self.cb_ev_lote.grid(row=0, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Tipo de Evento:").grid(row=1, column=0, sticky="w", pady=5, padx=6)
        self.cb_ev_tipo = ttk.Combobox(frm, values=TIPOS_EVENTO_LOJA, state="readonly", width=24)
        self.cb_ev_tipo.current(0)
        self.cb_ev_tipo.grid(row=1, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Localização:").grid(row=2, column=0, sticky="w", pady=5, padx=6)
        self.ent_ev_loc = ttk.Entry(frm, width=40)
        self.ent_ev_loc.insert(0, self.user["nome_entidade"])
        self.ent_ev_loc.grid(row=2, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Temperatura (°C):").grid(row=3, column=0, sticky="w", pady=5, padx=6)
        self.ent_ev_temp = ttk.Entry(frm, width=20)
        self.ent_ev_temp.insert(0, "3.0")
        self.ent_ev_temp.grid(row=3, column=1, sticky="w", pady=5, padx=6)

        ttk.Label(frm, text="Observações:").grid(row=4, column=0, sticky="w", pady=5, padx=6)
        self.ent_ev_obs = ttk.Entry(frm, width=48)
        self.ent_ev_obs.grid(row=4, column=1, sticky="w", pady=5, padx=6)

        ttk.Button(frm, text="Registar Evento no BookLedger", command=self._registar_evento).grid(
            row=5, column=1, sticky="w", pady=12, padx=6
        )

    # ------------------------------------------------------------------ TAB 3
    def _construir_tab_alertas(self):
        bar = ttk.Frame(self.tab_alertas)
        bar.pack(fill="x", pady=(0, 8))

        ttk.Label(bar, text="Estado:").pack(side="left", padx=(0, 4))
        self.cb_al_est = ttk.Combobox(bar, values=["activo", "resolvido", "Todos"], state="readonly", width=10)
        self.cb_al_est.current(0)
        self.cb_al_est.pack(side="left", padx=(0, 8))

        ttk.Label(bar, text="Prioridade:").pack(side="left", padx=(0, 4))
        self.cb_al_prio = ttk.Combobox(bar, values=["Todas", "alta", "media", "baixa"], state="readonly", width=10)
        self.cb_al_prio.current(0)
        self.cb_al_prio.pack(side="left", padx=(0, 8))

        ttk.Label(bar, text="Nível:").pack(side="left", padx=(0, 4))
        self.cb_al_niv = ttk.Combobox(bar, values=["Todos", "1", "2", "3", "4"], state="readonly", width=8)
        self.cb_al_niv.current(0)
        self.cb_al_niv.pack(side="left", padx=(0, 8))

        ttk.Button(bar, text="Filtrar", command=self._atualizar_alertas).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Resolver Alerta Selecionado", command=self._resolver_alerta_sel).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Verificar Novos Alertas", command=self._gerar_alertas).pack(side="left")

        self.tree_alertas = ttk.Treeview(self.tab_alertas, show="headings")
        sy = ttk.Scrollbar(self.tab_alertas, orient="vertical", command=self.tree_alertas.yview)
        self.tree_alertas.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_alertas.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ TAB 4
    def _construir_tab_stats(self):
        self.lbl_kpis = ttk.Label(self.tab_stats, text="A carregar estatísticas...", font=("Segoe UI", 10, "bold"))
        self.lbl_kpis.pack(anchor="w", pady=(0, 10))

        frm_prod = ttk.LabelFrame(self.tab_stats, text="Produtos Vendidos nesta Loja (vw_ProdutosPorLoja)", padding=6)
        frm_prod.pack(fill="both", expand=True)
        self.tree_stats = ttk.Treeview(frm_prod, show="headings")
        sy = ttk.Scrollbar(frm_prod, orient="vertical", command=self.tree_stats.yview)
        self.tree_stats.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        self.tree_stats.pack(fill="both", expand=True)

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
        lote_keys = list(self.lotes.keys())
        for cb in (self.cb_venda_lote, self.cb_ev_lote):
            cb["values"] = lote_keys
            if lote_keys and not cb.get():
                cb.current(0)
        self._atualizar_stock()
        self._atualizar_alertas()
        self._atualizar_stats()

    def _atualizar_stock(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT codigo_lote, produto, data_validade, dias_ate_validade,
                           quantidade_inicial, total_vendido, stock_disponivel, estado
                    FROM dbo.vw_StockPorLote
                    ORDER BY estado, dias_ate_validade
                """)
                self._preencher_treeview(self.tree_stock, cur)
        except Exception as e:
            messagebox.showerror("Erro ao carregar Stock", str(e))

    def _atualizar_alertas(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                sql = """
                    SELECT a.id_alerta, l.codigo_lote, p.nome AS produto,
                           a.prioridade, a.nivel_gravidade, a.motivo, a.estado,
                           a.data_hora_geracao, a.data_hora_resolucao
                    FROM dbo.ALERTA a
                    INNER JOIN dbo.LOTE l ON l.id_lote = a.id_lote
                    INNER JOIN dbo.PRODUTO p ON p.id_produto = l.id_produto
                    WHERE 1=1
                """
                params = []
                if self.cb_al_est.get() != "Todos":
                    sql += " AND a.estado = ?"
                    params.append(self.cb_al_est.get())
                if self.cb_al_prio.get() != "Todas":
                    sql += " AND a.prioridade = ?"
                    params.append(self.cb_al_prio.get())
                if self.cb_al_niv.get() != "Todos":
                    sql += " AND a.nivel_gravidade = ?"
                    params.append(int(self.cb_al_niv.get()))
                sql += " ORDER BY a.estado ASC, a.nivel_gravidade DESC, a.data_hora_geracao DESC"
                cur.execute(sql, params)
                self._preencher_treeview(self.tree_alertas, cur)
        except Exception as e:
            messagebox.showerror("Erro ao carregar Alertas", str(e))

    def _atualizar_stats(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT COUNT(*), ISNULL(SUM(quantidade), 0), ISNULL(SUM(quantidade * preco_unitario), 0)
                    FROM dbo.VENDA
                    WHERE id_loja = ?
                """, (self.id_loja_user,))
                n_vendas, qtd_total, receita = cur.fetchone()

                cur.execute("SELECT COUNT(*) FROM dbo.ALERTA WHERE estado = 'activo' AND nivel_gravidade >= 3")
                al_34 = cur.fetchone()[0]

                cur.execute("""
                    SELECT COUNT(*) FROM dbo.LOTE
                    WHERE estado = 'disponivel' AND DATEDIFF(DAY, CAST(GETDATE() AS DATE), data_validade) < 7
                """)
                val_7 = cur.fetchone()[0]

                self.lbl_kpis.config(
                    text=(
                        f"Vendas na loja: {n_vendas}   |   Unidades/kg vendidos: {qtd_total:.2f}   |   "
                        f"Receita: {receita:.2f} €   |   Alertas nível 3-4 ativos: {al_34}   |   "
                        f"Lotes validade < 7 dias: {val_7}"
                    )
                )

                cur.execute("""
                    SELECT codigo_lote, ean, produto, categoria, data_validade,
                           estado_lote, num_vendas, quantidade_vendida, receita_total
                    FROM dbo.vw_ProdutosPorLoja
                    WHERE id_loja = ?
                    ORDER BY receita_total DESC
                """, (self.id_loja_user,))
                self._preencher_treeview(self.tree_stats, cur)
        except Exception as e:
            messagebox.showerror("Erro Estatísticas", str(e))

    # ------------------------------------------------------------------ ACTIONS
    def _toggle_notificacoes(self):
        try:
            atualizar_notificacoes(self.perfil, self.id_utilizador, self.var_notif.get())
            self.user["notificacoes_ativas"] = self.var_notif.get()
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _registar_venda(self):
        try:
            id_lote = self.lotes[self.cb_venda_lote.get()]
            qtd = float(self.ent_venda_qtd.get().strip().replace(",", "."))
            preco = float(self.ent_venda_preco.get().strip().replace(",", "."))
            data_hora = self.ent_venda_data.get().strip() or None

            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    DECLARE @out_v INT;
                    EXEC dbo.sp_RegistarVenda
                        @id_loja = ?, @id_lote = ?, @id_utilizador = ?, @quantidade = ?,
                        @preco_unitario = ?, @data_hora = ?, @novo_id_venda = @out_v OUTPUT;
                    SELECT @out_v;
                    """,
                    (self.id_loja_user, id_lote, self.id_utilizador, qtd, preco, data_hora),
                )
                id_v = cur.fetchone()[0]
                conn.commit()

            messagebox.showinfo("Sucesso", f"Venda #{id_v} registada e selada no BookLedger com sucesso!")
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Venda Bloqueada / Erro", str(e))

    def _registar_evento(self):
        try:
            id_lote = self.lotes[self.cb_ev_lote.get()]
            tipo = self.cb_ev_tipo.get().strip()
            loc = self.ent_ev_loc.get().strip()
            temp_txt = self.ent_ev_temp.get().strip().replace(",", ".")
            temp = float(temp_txt) if temp_txt else None
            obs = self.ent_ev_obs.get().strip() or None

            id_ev, id_bl = registar_evento_bloco(
                perfil=self.perfil,
                id_lote=id_lote,
                id_loja=self.id_loja_user,
                id_utilizador=self.id_utilizador,
                tipo_evento=tipo,
                localizacao=loc,
                temperatura=temp,
                observacoes=obs,
            )
            messagebox.showinfo("Sucesso", f"Evento #{id_ev} selado com Bloco #{id_bl} no BookLedger!")
            self._recarregar_tudo()
        except Exception as e:
            messagebox.showerror("Erro ao Registar Evento", str(e))

    def _resolver_alerta_sel(self):
        sel = self.tree_alertas.selection()
        if not sel:
            messagebox.showwarning("Aviso", "Seleciona primeiro um alerta na tabela.")
            return
        vals = self.tree_alertas.item(sel[0], "values")
        id_alerta = int(vals[0])
        try:
            resolver_alerta(self.perfil, id_alerta, self.id_utilizador)
            messagebox.showinfo("Sucesso", f"Alerta #{id_alerta} resolvido com sucesso!")
            self._atualizar_alertas()
            self._atualizar_stats()
        except Exception as e:
            messagebox.showerror("Erro ao Resolver Alerta", str(e))

    def _gerar_alertas(self):
        try:
            with get_connection(perfil=self.perfil) as conn:
                cur = conn.cursor()
                cur.execute("EXEC dbo.sp_GerarAlertas")
                conn.commit()
            self._atualizar_alertas()
            self._atualizar_stats()
            messagebox.showinfo("Verificação Concluída", "Regras de alertas periódicos executadas.")
        except Exception as e:
            messagebox.showerror("Erro", str(e))


if __name__ == "__main__":
    user = pedir_login(
        "App B - Gestão de Loja",
        perfis_permitidos=("gestor_loja",),
        dica_credenciais="gestor_lis01, gestor_coi01, gestor_cov01, gestor_vis01, gestor_ave01",
    )
    if user:
        app = AppB(user)
        app.mainloop()
