import os
import json
import argparse
import numpy as np
import pandas as pd
from faker import Faker
from datetime import datetime, timedelta

fake = Faker()

OUTPUT_BASE = "data"
STATE_DIR = os.path.join(OUTPUT_BASE, "_state")

CURRENCIES = ["EUR", "USD", "GBP", "MXN"]
COUNTRIES = ["ES", "US", "GB", "MX", "DE", "FR", "IT", "NL"]
MCC_CODES = [5411, 5812, 5999, 4511, 7011, 5541, 6011, 7995]
TX_TYPES = ["card_payment", "wire_transfer", "atm_withdrawal", "refund"]
TX_STATUSES = ["completed", "failed", "pending", "reversed"]


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def dirty_text(series: pd.Series, frac: float = 0.03) -> pd.Series:
    """Inyecta espacios en blanco y mayúsculas/minúsculas mezcladas en un porcentaje de filas."""
    s = series.astype(str).copy()
    n = int(len(s) * frac)
    if n == 0:
        return s
    idx = np.random.choice(s.index, size=n, replace=False)
    for i in idx:
        val = s.at[i]
        mode = np.random.choice(["upper", "lower", "spaces", "mixed"])
        if mode == "upper":
            s.at[i] = val.upper()
        elif mode == "lower":
            s.at[i] = val.lower()
        elif mode == "spaces":
            s.at[i] = f"  {val}  "
        else:
            s.at[i] = f" {val.capitalize()} "
    return s


def save_state(df_customers: pd.DataFrame, df_accounts: pd.DataFrame, df_pending_tx: pd.DataFrame, meta: dict):
    ensure_dir(STATE_DIR)
    df_customers.to_csv(os.path.join(STATE_DIR, "customers_state.csv"), index=False)
    df_accounts.to_csv(os.path.join(STATE_DIR, "accounts_state.csv"), index=False)
    df_pending_tx.to_csv(os.path.join(STATE_DIR, "pending_tx_state.csv"), index=False)
    with open(os.path.join(STATE_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)


def load_state():
    if not os.path.exists(os.path.join(STATE_DIR, "meta.json")):
        raise FileNotFoundError(
            "No existe estado previo en data/_state/. Ejecuta primero: python generate_fintech_data.py --init"
        )
    df_c = pd.read_csv(os.path.join(STATE_DIR, "customers_state.csv"))
    df_a = pd.read_csv(os.path.join(STATE_DIR, "accounts_state.csv"))
    df_p = pd.read_csv(os.path.join(STATE_DIR, "pending_tx_state.csv"))
    with open(os.path.join(STATE_DIR, "meta.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)
    return df_c, df_a, df_p, meta


def inject_tx_errors(df_tx: pd.DataFrame, ref_date: datetime, dup_frac: float = 0.008) -> pd.DataFrame:
    """Inyecta errores realistas de calidad de datos en transacciones."""
    df = df_tx.copy()
    n = len(df)
    if n < 100:
        return df

    # 1. Nulos en importes y claves
    df.loc[np.random.choice(df.index, max(1, int(n * 0.0015)), replace=False), "amount"] = np.nan
    df.loc[np.random.choice(df.index, max(1, int(n * 0.0005)), replace=False), "transaction_id"] = np.nan

    # 2. Importes negativos en tipos que NO son refund
    non_refund = df[df["transaction_type"] != "refund"]
    if len(non_refund) > 0:
        neg_idx = non_refund.sample(min(len(non_refund), max(1, int(n * 0.002)))).index
        df.loc[neg_idx, "amount"] = -np.abs(df.loc[neg_idx, "amount"])

    # 3. account_id huérfanos (Late-Arriving Dimensions)
    n_orphans = max(1, int(n * 0.003))
    orphan_idx = np.random.choice(df.index, n_orphans, replace=False)
    df.loc[orphan_idx, "account_id"] = [f"ACC-ORPHAN-{i:04d}" for i in range(n_orphans)]

    # 4. Fechas futuras y updated_at < created_at
    future_idx = np.random.choice(df.index, max(1, int(n * 0.0008)), replace=False)
    df.loc[future_idx, "created_at"] = (ref_date + timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")

    # 5. Textos sucios
    df["currency"] = dirty_text(df["currency"], frac=0.02)
    df["status"] = dirty_text(df["status"], frac=0.02)

    # 6. Duplicados de red
    n_dups = max(1, int(n * dup_frac))
    df = pd.concat([df, df.sample(n_dups)], ignore_index=True)
    return df


def run_init(target_date_str: str):
    ref_date = datetime.strptime(target_date_str, "%Y-%m-%d").replace(hour=12, minute=0, second=0)
    print(f"🚀 Generando CARGA HISTÓRICA INICIAL (Fecha base: {target_date_str})...")
    out_dir = os.path.join(OUTPUT_BASE, "initial")
    ensure_dir(out_dir)

    # 1. Clientes base (10,000)
    n_cust = 10_000
    cust_ids = [f"CUST-{i:06d}" for i in range(1, n_cust + 1)]
    created_offsets = np.random.randint(1, 730, size=n_cust)
    created_at = [ref_date - timedelta(days=int(d), seconds=int(np.random.randint(0, 86400))) for d in created_offsets]
    updated_at = [c + timedelta(days=int(np.random.randint(0, 30))) for c in created_at]

    df_cust_clean = pd.DataFrame({
        "customer_id": cust_ids,
        "full_name": [fake.name() for _ in range(n_cust)],
        "email": [fake.email() for _ in range(n_cust)],
        "country_code": np.random.choice(COUNTRIES, size=n_cust),
        "kyc_status": np.random.choice(["verified", "pending", "rejected"], size=n_cust, p=[0.80, 0.15, 0.05]),
        "risk_tier": np.random.choice(["low", "medium", "high"], size=n_cust, p=[0.65, 0.25, 0.10]),
        "credit_limit_eur": np.round(np.random.uniform(500, 50000, size=n_cust), 2),
        "created_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in created_at],
        "updated_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in updated_at],
    })

    # Versión sucia para exportar a raw_customers.csv
    df_cust_raw = df_cust_clean.copy()
    df_cust_raw["kyc_status"] = dirty_text(df_cust_raw["kyc_status"], frac=0.04)
    df_cust_raw["risk_tier"] = dirty_text(df_cust_raw["risk_tier"], frac=0.04)
    df_cust_raw.loc[np.random.choice(df_cust_raw.index, 30, replace=False), "customer_id"] = np.nan
    df_cust_raw = pd.concat([df_cust_raw, df_cust_raw.sample(150)], ignore_index=True)

    # 2. Cuentas base (15,000)
    n_acc = 15_000
    acc_ids = [f"ACC-{i:06d}" for i in range(1, n_acc + 1)]
    opened_offsets = np.random.randint(1, 700, size=n_acc)
    opened_at = [ref_date - timedelta(days=int(d)) for d in opened_offsets]
    acc_updated_at = [o + timedelta(days=int(np.random.randint(0, 15))) for o in opened_at]

    df_acc_clean = pd.DataFrame({
        "account_id": acc_ids,
        "customer_id": np.random.choice(cust_ids, size=n_acc),
        "iban": [f"ES{np.random.randint(10,99)}{np.random.randint(1000000000, 9999999999, dtype=np.int64)}" for _ in range(n_acc)],
        "currency": np.random.choice(CURRENCIES, size=n_acc, p=[0.50, 0.25, 0.15, 0.10]),
        "account_status": np.random.choice(["active", "frozen", "closed"], size=n_acc, p=[0.85, 0.10, 0.05]),
        "opened_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in opened_at],
        "updated_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in acc_updated_at],
    })

    df_acc_raw = df_acc_clean.copy()
    df_acc_raw["currency"] = dirty_text(df_acc_raw["currency"], frac=0.03)
    df_acc_raw = pd.concat([df_acc_raw, df_acc_raw.sample(100)], ignore_index=True)

    # 3. Transacciones históricas (200,000)
    n_tx = 200_000
    tx_ids = [f"TXN-{i:08d}" for i in range(1, n_tx + 1)]
    tx_offsets = np.random.randint(0, 365 * 86400, size=n_tx)
    tx_created = [ref_date - timedelta(seconds=int(s)) for s in tx_offsets]
    tx_updated = [c + timedelta(minutes=int(np.random.randint(0, 120))) for c in tx_created]
    tx_types = np.random.choice(TX_TYPES, size=n_tx, p=[0.55, 0.20, 0.15, 0.10])
    amounts = np.round(np.random.exponential(scale=180.0, size=n_tx) + 1.0, 2)
    amounts = np.where(tx_types == "refund", -amounts, amounts)

    df_tx_clean = pd.DataFrame({
        "transaction_id": tx_ids,
        "account_id": np.random.choice(acc_ids, size=n_tx),
        "merchant_id": [f"MERCH-{m:04d}" for m in np.random.randint(1, 1500, size=n_tx)],
        "mcc_code": np.random.choice(MCC_CODES, size=n_tx),
        "amount": amounts,
        "currency": np.random.choice(CURRENCIES, size=n_tx, p=[0.50, 0.25, 0.15, 0.10]),
        "transaction_type": tx_types,
        "status": np.random.choice(TX_STATUSES, size=n_tx, p=[0.80, 0.07, 0.10, 0.03]),
        "created_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in tx_created],
        "updated_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in tx_updated],
    })

    # Guardamos una bolsa de transacciones 'pending' para poder actualizarlas en días futuros
    df_pending_pool = df_tx_clean[df_tx_clean["status"] == "pending"].sample(5000).copy()
    df_tx_raw = inject_tx_errors(df_tx_clean, ref_date)

    # 4. Tipos de cambio históricos (últimos 400 días)
    dates = pd.date_range(start=ref_date - timedelta(days=400), end=ref_date)
    rates_rows = []
    for dt in dates:
        rates_rows.extend([
            {"rate_date": dt.strftime("%Y-%m-%d"), "currency": "USD", "rate_to_eur": round(np.random.uniform(0.88, 0.96), 4)},
            {"rate_date": dt.strftime("%Y-%m-%d"), "currency": "GBP", "rate_to_eur": round(np.random.uniform(1.14, 1.21), 4)},
            {"rate_date": dt.strftime("%Y-%m-%d"), "currency": "MXN", "rate_to_eur": round(np.random.uniform(0.048, 0.056), 5)},
            {"rate_date": dt.strftime("%Y-%m-%d"), "currency": "EUR", "rate_to_eur": 1.0000},
        ])
    df_rates = pd.DataFrame(rates_rows)

    # Exportar carga inicial
    df_cust_raw.to_csv(os.path.join(out_dir, "raw_customers.csv"), index=False)
    df_acc_raw.to_csv(os.path.join(out_dir, "raw_accounts.csv"), index=False)
    df_tx_raw.to_csv(os.path.join(out_dir, "raw_transactions.csv"), index=False)
    df_rates.to_csv(os.path.join(out_dir, "raw_exchange_rates.csv"), index=False)

    # Guardar estado persistente
    meta = {
        "last_date": target_date_str,
        "last_cust_num": n_cust,
        "last_acc_num": n_acc,
        "last_tx_num": n_tx,
    }
    save_state(df_cust_clean, df_acc_clean, df_pending_pool, meta)
    print(f"✅ Carga inicial lista en {out_dir}/ ({len(df_tx_raw):,} tx, {len(df_cust_raw):,} clientes, {len(df_acc_raw):,} cuentas)")


def run_daily(target_date_str: str, tx_count: int, schema_drift: bool):
    df_cust, df_acc, df_pending, meta = load_state()
    ref_date = datetime.strptime(target_date_str, "%Y-%m-%d").replace(hour=12, minute=0, second=0)
    out_dir = os.path.join(OUTPUT_BASE, "daily", target_date_str)
    ensure_dir(out_dir)

    print(f"🚀 Generando LOTE DIARIO para {target_date_str} (tx nuevas: ~{tx_count:,}, schema_drift={schema_drift})...")

    # ---------------------------------------------------------
    # 1. Evolución de CLIENTES (base estable + altas + cambios + bajas)
    # ---------------------------------------------------------
    # a) Cambios de estado en 300-500 clientes existentes (dispara SCD2)
    n_changes = np.random.randint(300, 501)
    change_idx = df_cust.sample(min(n_changes, len(df_cust))).index
    df_cust.loc[change_idx, "risk_tier"] = np.random.choice(["low", "medium", "high"], size=len(change_idx), p=[0.4, 0.35, 0.25])
    df_cust.loc[change_idx, "kyc_status"] = np.random.choice(["verified", "pending", "rejected"], size=len(change_idx), p=[0.7, 0.15, 0.15])
    df_cust.loc[change_idx, "credit_limit_eur"] = np.round(df_cust.loc[change_idx, "credit_limit_eur"] * np.random.uniform(0.8, 1.3, size=len(change_idx)), 2)
    df_cust.loc[change_idx, "updated_at"] = ref_date.strftime("%Y-%m-%d %H:%M:%S")

    # b) Bajas físicas / Hard deletes (20-50 clientes)
    n_deletes = np.random.randint(20, 51)
    remaining_idx = df_cust.drop(change_idx).index
    delete_idx = np.random.choice(remaining_idx, size=min(n_deletes, len(remaining_idx)), replace=False)
    df_cust = df_cust.drop(delete_idx).reset_index(drop=True)

    # c) Altas de clientes nuevos (100-250 clientes)
    n_new_cust = np.random.randint(100, 251)
    start_c = meta["last_cust_num"] + 1
    new_cust_ids = [f"CUST-{i:06d}" for i in range(start_c, start_c + n_new_cust)]
    ts_str = ref_date.strftime("%Y-%m-%d %H:%M:%S")
    df_new_cust = pd.DataFrame({
        "customer_id": new_cust_ids,
        "full_name": [fake.name() for _ in range(n_new_cust)],
        "email": [fake.email() for _ in range(n_new_cust)],
        "country_code": np.random.choice(COUNTRIES, size=n_new_cust),
        "kyc_status": np.random.choice(["verified", "pending", "rejected"], size=n_new_cust, p=[0.6, 0.35, 0.05]),
        "risk_tier": np.random.choice(["low", "medium", "high"], size=n_new_cust, p=[0.7, 0.2, 0.1]),
        "credit_limit_eur": np.round(np.random.uniform(500, 30000, size=n_new_cust), 2),
        "created_at": ts_str,
        "updated_at": ts_str,
    })
    df_cust = pd.concat([df_cust, df_new_cust], ignore_index=True)
    meta["last_cust_num"] += n_new_cust

    # ---------------------------------------------------------
    # 2. Evolución de CUENTAS (base estable + cuentas nuevas + cambios de estado)
    # ---------------------------------------------------------
    n_acc_changes = np.random.randint(50, 120)
    acc_chg_idx = df_acc.sample(min(n_acc_changes, len(df_acc))).index
    df_acc.loc[acc_chg_idx, "account_status"] = np.random.choice(["active", "frozen", "closed"], size=len(acc_chg_idx), p=[0.6, 0.25, 0.15])
    df_acc.loc[acc_chg_idx, "updated_at"] = ts_str

    # 1 cuenta nueva por cada cliente nuevo
    start_a = meta["last_acc_num"] + 1
    new_acc_ids = [f"ACC-{i:06d}" for i in range(start_a, start_a + n_new_cust)]
    df_new_acc = pd.DataFrame({
        "account_id": new_acc_ids,
        "customer_id": new_cust_ids,
        "iban": [f"ES{np.random.randint(10,99)}{np.random.randint(1000000000, 9999999999, dtype=np.int64)}" for _ in range(n_new_cust)],
        "currency": np.random.choice(CURRENCIES, size=n_new_cust, p=[0.50, 0.25, 0.15, 0.10]),
        "account_status": "active",
        "opened_at": ts_str,
        "updated_at": ts_str,
    })
    df_acc = pd.concat([df_acc, df_new_acc], ignore_index=True)
    meta["last_acc_num"] += n_new_cust

    # ---------------------------------------------------------
    # 3. Flujo masivo aleatorio de TRANSACCIONES (Delta diario)
    # ---------------------------------------------------------
    active_accs = df_acc[df_acc["account_status"] == "active"]["account_id"].values
    start_t = meta["last_tx_num"] + 1
    tx_ids = [f"TXN-{i:08d}" for i in range(start_t, start_t + tx_count)]
    tx_created = [ref_date - timedelta(seconds=int(s)) for s in np.random.randint(0, 86400, size=tx_count)]
    tx_updated = [c + timedelta(minutes=int(np.random.randint(0, 60))) for c in tx_created]
    tx_types = np.random.choice(TX_TYPES, size=tx_count, p=[0.55, 0.20, 0.15, 0.10])
    amounts = np.round(np.random.exponential(scale=180.0, size=tx_count) + 1.0, 2)
    amounts = np.where(tx_types == "refund", -amounts, amounts)

    df_tx_new = pd.DataFrame({
        "transaction_id": tx_ids,
        "account_id": np.random.choice(active_accs, size=tx_count),
        "merchant_id": [f"MERCH-{m:04d}" for m in np.random.randint(1, 1500, size=tx_count)],
        "mcc_code": np.random.choice(MCC_CODES, size=tx_count),
        "amount": amounts,
        "currency": np.random.choice(CURRENCIES, size=tx_count, p=[0.50, 0.25, 0.15, 0.10]),
        "transaction_type": tx_types,
        "status": np.random.choice(TX_STATUSES, size=tx_count, p=[0.80, 0.07, 0.10, 0.03]),
        "created_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in tx_created],
        "updated_at": [d.strftime("%Y-%m-%d %H:%M:%S") for d in tx_updated],
    })
    meta["last_tx_num"] += tx_count

    # Late-arriving updates (actualizamos 800 transacciones que quedaron en 'pending')
    n_late = min(800, len(df_pending))
    if n_late > 0:
        late_idx = df_pending.sample(n_late).index
        df_late = df_pending.loc[late_idx].copy()
        df_late["status"] = np.random.choice(["completed", "reversed"], size=n_late, p=[0.85, 0.15])
        df_late["updated_at"] = ts_str
        df_pending = df_pending.drop(late_idx)
    else:
        df_late = pd.DataFrame(columns=df_tx_new.columns)

    # Recargamos la bolsa de 'pending' con algunas de hoy para futuros días
    new_pendings = df_tx_new[df_tx_new["status"] == "pending"].sample(min(1000, len(df_tx_new[df_tx_new["status"] == "pending"])))
    df_pending = pd.concat([df_pending, new_pendings], ignore_index=True).tail(5000)

    df_tx_daily = pd.concat([df_tx_new, df_late], ignore_index=True)
    df_tx_daily = inject_tx_errors(df_tx_daily, ref_date)

    # Simulación opcional de Schema Drift (para Tickets 5 y 8)
    if schema_drift:
        df_tx_daily["mcc_code"] = "MCC-" + df_tx_daily["mcc_code"].astype(str)
        df_tx_daily["device_ip_country"] = np.random.choice(COUNTRIES, size=len(df_tx_daily))

    # 4. Tipos de cambio del día
    df_rates = pd.DataFrame([
        {"rate_date": target_date_str, "currency": "USD", "rate_to_eur": round(np.random.uniform(0.88, 0.96), 4)},
        {"rate_date": target_date_str, "currency": "GBP", "rate_to_eur": round(np.random.uniform(1.14, 1.21), 4)},
        {"rate_date": target_date_str, "currency": "MXN", "rate_to_eur": round(np.random.uniform(0.048, 0.056), 5)},
        {"rate_date": target_date_str, "currency": "EUR", "rate_to_eur": 1.0000},
    ])

    # Exportar archivos del día
    df_cust.to_csv(os.path.join(out_dir, "raw_customers.csv"), index=False)
    df_acc.to_csv(os.path.join(out_dir, "raw_accounts.csv"), index=False)
    df_tx_daily.to_csv(os.path.join(out_dir, "raw_transactions.csv"), index=False)
    df_rates.to_csv(os.path.join(out_dir, "raw_exchange_rates.csv"), index=False)

    # Actualizar estado
    meta["last_date"] = target_date_str
    save_state(df_cust, df_acc, df_pending, meta)

    print(
        f"✅ Lote diario completado en {out_dir}/\n"
        f"   - Clientes vigentes: {len(df_cust):,} (+{n_new_cust} nuevos, {len(change_idx)} modificados, -{len(delete_idx)} bajas)\n"
        f"   - Cuentas vigentes:  {len(df_acc):,} (+{n_new_cust} nuevas, {len(acc_chg_idx)} modificadas)\n"
        f"   - Transacciones hoy: {len(df_tx_daily):,} ({tx_count:,} nuevas + {n_late} late updates + duplicados)"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generador continuo con estado para Fintech (Databricks + dbt)")
    parser.add_argument("--init", action="store_true", help="Genera la carga histórica inicial y crea data/_state/")
    parser.add_argument("--date", type=str, default=datetime.today().strftime("%Y-%m-%d"), help="Fecha del lote (YYYY-MM-DD)")
    parser.add_argument("--tx-count", type=int, default=30000, help="Número de transacciones nuevas por ejecución diaria")
    parser.add_argument("--schema-drift", action="store_true", help="Inyecta cambio de esquema (nueva columna + cambio de tipo)")
    args = parser.parse_args()

    if args.init:
        run_init(args.date)
    else:
        run_daily(args.date, args.tx_count, args.schema_drift)