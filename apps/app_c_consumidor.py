import os
from db_config import get_connection
import tkinter as tk
from tkinter import ttk, messagebox


class AppConsumidor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("App C - Consulta de Rastreabilidade (Consumidor)")
        self.geometry("1000x600")
        self.minsize(850, 500)

        self._criar_interface()
        self._carregar_ultimos_lotes()

    def _criar_interface(self):
        # Barra superior: pesquisa
        frame_topo = ttk.LabelFrame(self, text="Pesquisar Lote", padding=10)
        frame_topo.pack(fill="x", padx=12, pady=(10, 6))

        ttk.Label(frame_topo, text="Código do Lote:").pack(side="left", padx=(0, 6))
        self.entry_codigo = ttk.Entry(frame_topo, width=28)
        self.entry_codigo.pack(side="left", padx=(0, 8))
        self.entry_codigo.bind("<Return>", lambda e: self.pesquisar_lote())

        ttk.Button(frame_topo, text="Consultar Histórico", command=self.pesquisar_lote).pack(side="left", padx=(0, 6))
        ttk.Button(frame_topo, text="Validar Integridade (BookLedger)", command=self.validar_cadeia).pack(side="left")

        # Estado da validação
        self.lbl_status = ttk.Label(self, text="Introduz um código de lote ou clica num dos últimos 5 lotes abaixo.", font=("Segoe UI", 10, "bold"))
        self.lbl_status.pack(anchor="w", padx=14, pady=4)

        # Tabela principal: histórico de eventos do lote
        frame_hist = ttk.LabelFrame(self, text="Histórico de Rastreabilidade (vw_RastreabilidadeLote)", padding=8)
        frame_hist.pack(fill="both", expand=True, padx=12, pady=6)

        colunas_hist = ("ordem", "tipo_evento", "data_hora", "entidade", "localizacao", "temperatura", "id_bloco", "hash_actual")
        self.tree_hist = ttk.Treeview(frame_hist, columns=colunas_hist, show="headings", height=12)

        cabecalhos = {
            "ordem": ("Ordem", 55),
            "tipo_evento": ("Evento", 120),
            "data_hora": ("Data/Hora", 135),
            "entidade": ("Entidade", 150),
            "localizacao": ("Localização", 130),
            "temperatura": ("Temp (°C)", 75),
            "id_bloco": ("Bloco", 55),
            "hash_actual": ("Hash SHA-256", 220),
        }
        for col, (texto, largura) in cabecalhos.items():
            self.tree_hist.heading(col, text=texto)
            self.tree_hist.column(col, width=largura, anchor="w")

        scroll_y = ttk.Scrollbar(frame_hist, orient="vertical", command=self.tree_hist.yview)
        self.tree_hist.configure(yscrollcommand=scroll_y.set)
        self.tree_hist.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        # Painel inferior: últimos 5 lotes para clique rápido
        frame_ultimos = ttk.LabelFrame(self, text="Últimos 5 Lotes Registados (duplo clique para consultar)", padding=8)
        frame_ultimos.pack(fill="x", padx=12, pady=(4, 12))

        colunas_lotes = ("codigo_lote", "produto", "fornecedor", "data_producao", "estado")
        self.tree_lotes = ttk.Treeview(frame_ultimos, columns=colunas_lotes, show="headings", height=5)
        for col, texto, largura in [
            ("codigo_lote", "Código Lote", 140),
            ("produto", "Produto", 220),
            ("fornecedor", "Fornecedor Origem", 220),
            ("data_producao", "Produção", 120),
            ("estado", "Estado", 100),
        ]:
            self.tree_lotes.heading(col, text=texto)
            self.tree_lotes.column(col, width=largura, anchor="w")

        self.tree_lotes.pack(fill="x")
        self.tree_lotes.bind("<Double-1>", self._selecionar_lote_lista)

    def _carregar_ultimos_lotes(self):
        for item in self.tree_lotes.get_children():
            self.tree_lotes.delete(item)
        try:
            with get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT codigo_lote, produto, fornecedor_origem, data_producao, estado
                    FROM dbo.vw_Ultimos5Lotes
                """)
                for row in cursor.fetchall():
                    self.tree_lotes.insert("", "end", values=tuple(str(v) if v is not None else "" for v in row))
        except Exception as e:
            messagebox.showerror("Erro de Ligação", f"Não foi possível carregar os últimos lotes:\n{e}")

    def _selecionar_lote_lista(self, _event):
        selecionado = self.tree_lotes.selection()
        if not selecionado:
            return
        codigo = self.tree_lotes.item(selecionado[0], "values")[0]
        self.entry_codigo.delete(0, tk.END)
        self.entry_codigo.insert(0, codigo)
        self.pesquisar_lote()

    def pesquisar_lote(self):
        codigo = self.entry_codigo.get().strip()
        if not codigo:
            messagebox.showwarning("Aviso", "Introduz um código de lote.")
            return

        for item in self.tree_hist.get_children():
            self.tree_hist.delete(item)

        try:
            with get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT ordem, tipo_evento, data_hora, entidade_responsavel,
                           localizacao, temperatura, id_bloco, hash_actual
                    FROM dbo.vw_RastreabilidadeLote
                    WHERE codigo_lote = ?
                    ORDER BY ordem ASC, data_hora ASC
                """, (codigo,))
                rows = cursor.fetchall()

            if not rows:
                self.lbl_status.config(text=f"Nenhum evento encontrado para o lote '{codigo}'.", foreground="#b45309")
                return

            for row in rows:
                self.tree_hist.insert("", "end", values=tuple("" if v is None else str(v) for v in row))
            self.lbl_status.config(text=f"Lote '{codigo}': {len(rows)} evento(s) encontrado(s).", foreground="#1f2937")
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao consultar o lote:\n{e}")

    def validar_cadeia(self):
        codigo = self.entry_codigo.get().strip()
        if not codigo:
            messagebox.showwarning("Aviso", "Introduz primeiro um código de lote.")
            return

        try:
            with get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id_lote FROM dbo.LOTE WHERE codigo_lote = ?", (codigo,))
                lote = cursor.fetchone()
                if not lote:
                    messagebox.showwarning("Não encontrado", f"O lote '{codigo}' não existe na base de dados.")
                    return

                id_lote = lote[0]
                cursor.execute("EXEC dbo.sp_ValidarCadeiaLote @id_lote = ?", (id_lote,))
                resultado = cursor.fetchone()

            if resultado:
                self.lbl_status.config(text=f"Validação '{codigo}': {resultado}", foreground="#15803d")
                messagebox.showinfo("Validação BookLedger", f"Resultado da validação para '{codigo}':\n\n{resultado}")
            else:
                self.lbl_status.config(text=f"Validação '{codigo}': concluída sem registos devolvidos.", foreground="#1f2937")
        except Exception as e:
            self.lbl_status.config(text=f"Erro na validação do lote '{codigo}'.", foreground="#b91c1c")
            messagebox.showerror("Erro na Validação", f"Ocorreu um erro ao executar sp_ValidarCadeiaLote:\n{e}")


if __name__ == "__main__":
    app = AppConsumidor()
    app.mainloop()
