from contextlib import contextmanager
import hashlib
import pyodbc

DB_CONFIG = {
    "driver": "{ODBC Driver 18 for SQL Server}",  # muda para 17 se tiveres o ODBC Driver 17
    "server": "localhost",
    "database": "RastreabilidadeBD",
}

SQL_LOGINS = {
    "administrador": ("login_admin", "Admin#2026"),
    "operador": ("login_operador", "Oper#2026"),
    "gestor_loja": ("login_gestor", "Gestor#2026"),
    "consumidor": ("login_consumidor", "Cons#2026"),
    "auth": ("login_auth", "Auth#2026"),
}


def hash_password(password: str) -> str:
    """Devolve o hash SHA-256 em hexadecimal (64 caracteres) da palavra-passe."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest().upper()


def hash_bytes(data: bytes) -> str:
    """Devolve o hash SHA-256 em hexadecimal (64 caracteres) de bytes."""
    return hashlib.sha256(data).hexdigest().upper()


@contextmanager
def get_connection(perfil: str = None, trusted: bool = False):
    """
    Context manager de ligação ao SQL Server.
    - Quando `trusted=True`, liga com Windows Authentication (usado apenas na
      importação inicial de CSV e na demonstração DBA de fraude).
    - Caso contrário, liga diretamente com o Login SQL de privilégios mínimos
      do respetivo perfil (sem EXECUTE AS / REVERT).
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
        if perfil not in SQL_LOGINS:
            raise ValueError(f"Perfil SQL inválido: {perfil}")
        uid, pwd = SQL_LOGINS[perfil]
        conn_str = (
            f"DRIVER={DB_CONFIG['driver']};"
            f"SERVER={DB_CONFIG['server']};"
            f"DATABASE={DB_CONFIG['database']};"
            f"UID={uid};"
            f"PWD={pwd};"
            "TrustServerCertificate=yes;"
        )

    conn = pyodbc.connect(conn_str)
    try:
        yield conn
    finally:
        conn.close()


if __name__ == "__main__":
    print("Drivers disponíveis:", pyodbc.drivers())
    with get_connection(trusted=True) as conn:
        print("Ligado com sucesso (Windows Auth) à RastreabilidadeBD!")
    for perf in SQL_LOGINS:
        with get_connection(perfil=perf) as conn:
            print(f"Ligado com sucesso como perfil '{perf}'!")
