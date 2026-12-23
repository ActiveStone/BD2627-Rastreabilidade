from contextlib import contextmanager
import hashlib
import pyodbc

DB_CONFIG = {
    "driver": "{ODBC Driver 18 for SQL Server}",  # muda para 17 se tiveres o ODBC Driver 17
    "server": "localhost",
    "database": "RastreabilidadeBD",
}

PERFIL_TO_SQL_USER = {
    "administrador": "usr_admin",
    "operador": "usr_operador",
    "gestor_loja": "usr_gestor_loja",
    "consumidor": "usr_consumidor",
}


def hash_password(password: str) -> str:
    """Devolve o hash SHA-256 em hexadecimal (64 caracteres) da palavra-passe."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest().upper()


def hash_bytes(data: bytes) -> str:
    """Devolve o hash SHA-256 em hexadecimal (64 caracteres) de bytes."""
    return hashlib.sha256(data).hexdigest().upper()


@contextmanager
def get_connection(perfil: str = None, trusted: bool = True, username: str = None, password: str = None):
    """
    Context manager de ligação ao SQL Server.
    Quando `perfil` é indicado, aplica EXECUTE AS USER para impor os privilégios
    mínimos da role correspondente (RNF03) e executa REVERT ao fechar.
    """
    if trusted:
        conn_str = (
            f"DRIVER={DB_CONFIG['driver']};"
            f"SERVER={DB_CONFIG['server']};"
            f"DATABASE={DB_CONFIG['database']};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )
    else:
        conn_str = (
            f"DRIVER={DB_CONFIG['driver']};"
            f"SERVER={DB_CONFIG['server']};"
            f"DATABASE={DB_CONFIG['database']};"
            f"UID={username};"
            f"PWD={password};"
            "TrustServerCertificate=yes;"
        )

    conn = pyodbc.connect(conn_str)
    impersonated = False
    try:
        if trusted and perfil in PERFIL_TO_SQL_USER:
            sql_user = PERFIL_TO_SQL_USER[perfil]
            cur = conn.cursor()
            cur.execute(f"EXECUTE AS USER = '{sql_user}'")
            cur.close()
            impersonated = True
        yield conn
    finally:
        if impersonated:
            try:
                cur = conn.cursor()
                cur.execute("REVERT")
                cur.close()
            except Exception:
                pass
        conn.close()


if __name__ == "__main__":
    print("Drivers disponíveis:", pyodbc.drivers())
    with get_connection() as conn:
        print("Ligado com sucesso à RastreabilidadeBD!")
