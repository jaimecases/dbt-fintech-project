import os
import re
import argparse
from datetime import datetime
from pathlib import Path

# Limpia variables SSL vacías de Windows antes de importar el SDK
for var in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE"):
    val = os.environ.get(var, "").strip()
    if var in os.environ and (not val or not os.path.exists(val)):
        os.environ.pop(var, None)

from databricks.sdk import WorkspaceClient
from databricks import sql

HOST = "dbc-b954da3f-1899.cloud.databricks.com"
HTTP_PATH = "/sql/1.0/warehouses/b779e01dd44e1e76"
TOKEN = os.environ["DATABRICKS_TOKEN"]

CATALOG = "workspace"
SCHEMA = "dbt_dev"
VOLUME = "landing_csv"


def resolve_load_date(folder: Path, explicit_date: str | None) -> str:
    """Usa --date si se pasa; si no, extrae YYYY-MM-DD del nombre de la carpeta o usa hoy."""
    if explicit_date:
        return explicit_date
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", folder.name):
        return folder.name
    return datetime.today().strftime("%Y-%m-%d")


def upload_and_ingest(local_dir: Path, load_date: str):
    csv_files = list(local_dir.glob("*.csv"))
    if not csv_files:
        print(f"No se encontraron CSVs en {local_dir}")
        return

    w = WorkspaceClient(host=f"https://{HOST}", token=TOKEN)

    with sql.connect(server_hostname=HOST, http_path=HTTP_PATH, access_token=TOKEN) as conn:
        with conn.cursor() as cursor:
            for csv_file in csv_files:
                table_name = csv_file.stem  # ej: raw_transactions
                dated_filename = f"{table_name}_{load_date}.csv"  # ej: raw_transactions_2026-12-22.csv
                volume_dir = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}/{table_name}"
                volume_file_path = f"{volume_dir}/{dated_filename}"
                full_table_name = f"{CATALOG}.{SCHEMA}.{table_name}"

                print(f"Subiendo {csv_file.name} -> {volume_file_path} ...")
                with open(csv_file, "rb") as f:
                    w.files.upload(volume_file_path, f, overwrite=True)

                cursor.execute(f"CREATE TABLE IF NOT EXISTS {full_table_name}")

                print(f"Ejecutando COPY INTO en {full_table_name} ...")
                cursor.execute(f"""
                    COPY INTO {full_table_name}
                    FROM '{volume_dir}'
                    FILEFORMAT = CSV
                    FORMAT_OPTIONS (
                        'header' = 'true',
                        'inferSchema' = 'true'
                    )
                    COPY_OPTIONS (
                        'mergeSchema' = 'true'
                    )
                """)
                result = cursor.fetchone()
                print(f"   -> Resultado {table_name}: {result}")

    print(f"Ingesta completada para la fecha {load_date}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sube CSVs fechados a un Volume de Databricks y ejecuta COPY INTO")
    parser.add_argument("--folder", type=str, required=True, help="Carpeta local con los CSVs (ej. data/daily/2026-12-22)")
    parser.add_argument("--date", type=str, default=None, help="Fecha opcional YYYY-MM-DD (por defecto la de la carpeta o hoy)")
    args = parser.parse_args()

    folder_path = Path(args.folder)
    load_date = resolve_load_date(folder_path, args.date)
    upload_and_ingest(folder_path, load_date)