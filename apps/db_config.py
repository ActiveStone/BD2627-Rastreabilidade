import pyodbc

DB_CONFIG = {
    "driver": "{ODBC Driver 18 for SQL Server}",  # muda para 17 se tiveres o ODBC Driver 17
    "server": "localhost",                        # ou "Nome do Servidor"
    "database": "RastreabilidadeBD",
}

def get_connection(trusted=True, username=None, password=None):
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
    return pyodbc.connect(conn_str)


if __name__ == "__main__":
    print("Drivers disponíveis:", pyodbc.drivers())
    conn = get_connection()
    print("Ligado com sucesso à RastreabilidadeBD!")
    conn.close()
