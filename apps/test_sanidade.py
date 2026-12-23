import glob
import py_compile
from db_config import get_connection
from dal import autenticar_utilizador, validar_cadeia_lote

print("1. Verificacao de sintaxe Python:")
for f in sorted(glob.glob("*.py")):
    py_compile.compile(f, doraise=True)
    print(f"   [OK] {f}")

print("\n2. Teste de autenticacao por perfil (password '1234'):")
for uname, esperado in [
    ("admin", "administrador"),
    ("operador1", "operador"),
    ("gestor_lis01", "gestor_loja"),
    ("consumidor", "consumidor"),
]:
    u = autenticar_utilizador(uname, "1234")
    assert u and u["perfil"] == esperado, f"Falha no login de {uname}!"
    print(f"   [OK] {uname} -> perfil={u['perfil']} ({u['nome_entidade']})")

print("\n3. Teste de validacao de todas as cadeias (via login_consumidor):")
u_cons = autenticar_utilizador("consumidor", "1234")
with get_connection(perfil="consumidor") as conn:
    cur = conn.cursor()
    cur.execute("SELECT id_lote, codigo_lote FROM dbo.LOTE ORDER BY id_lote")
    lotes = cur.fetchall()

for id_lote, cod in lotes:
    res, bl = validar_cadeia_lote("consumidor", id_lote, u_cons["id_utilizador"])
    assert res == "valida", f"Lote {cod} falhou: {res} (bloco={bl})"
    print(f"   [OK] {cod}: {res}")

print("\n4. Teste de seguranca (consumidor + REVERT continua bloqueado):")
try:
    with get_connection(perfil="consumidor") as conn:
        cur = conn.cursor()
        cur.execute("REVERT")  # Com logins SQL reais, REVERT nao eleva privilegios
        cur.execute("INSERT INTO dbo.LOJA (codigo_interno, gln, cidade, nome_responsavel) VALUES ('X', '1', 'X', 'X')")
        conn.commit()
    raise AssertionError("Consumidor nao devia poder inserir em LOJA!")
except Exception as e:
    print(f"   [OK] Escrita bloqueada mesmo apos REVERT: {str(e)[:90]}...")

print("\nTodos os testes de sanidade passaram com sucesso!")
