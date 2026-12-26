import argparse
import datetime
import json
import os
import re
import time
import urllib.request
import pandas as pd

# ---------------------------------------------------------------------------
# Konfigurasi
# ---------------------------------------------------------------------------
SRC_FILE = (
    "Event_Classification_filled.csv"
    if os.path.exists("Event_Classification_filled.csv")
    else "Event_Classification.csv"
)
SHEET_NAME = "Progress"
SPREADSHEET_TITLE = "KMJ-monitoring-DB"

GAS_URL = os.environ.get(
    "KMJ_GAS_URL",
    "https://script.google.com/macros/s/AKfycbzu-SVyQWuZK4Z4-6ECmDrq5zk_5hn_nXtpthDgLEv2XGvjx7s6DSuKYOlrhPwCjo6nGA/exec",
).strip()

BATCH_SIZE = 250
SLEEP_SEC = 1.2
TIMEOUT_SEC = 120
MAX_RETRIES = 4
NOW_ISO = datetime.datetime.now(datetime.timezone.utc).isoformat()
VALID_STATUSES = ("Pending", "In Progress", "Done", "Skip")

HEADERS = [
    "slot",
    "MEQ",
    "Local",
    "Regional",
    "Teleseismik",
    "meq_times",
    "status",
    "picker",
    "files",
    "updated_at",
]


def build_rows(csv_path: str) -> list[dict]:
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    col_map = {c.strip().lower(): c for c in df.columns}

    slot_col = (
        col_map.get("slot")
        or col_map.get("datetime")
        or col_map.get("time_slot")
        or df.columns[0]
    )
    times_col = col_map.get("meq_times") or col_map.get("waktu_meq")
    status_col = col_map.get("pick_status") or col_map.get("status")
    picker_col = col_map.get("picker")
    files_col = col_map.get("uploaded_files") or col_map.get("files")
    upd_col = col_map.get("updated_at")

    def to_series(name: str):
        matched = col_map.get(name.lower())
        if not matched:
            return pd.Series([0] * len(df), index=df.index)
        return pd.to_numeric(df[matched], errors="coerce")

    meq_s = to_series("MEQ")
    loc_s = to_series("Local")
    reg_s = to_series("Regional")
    tel_s = to_series("Teleseismik")

    records = []
    for idx, row in df.iterrows():
        raw_slot = str(row.get(slot_col, "")).strip()
        if not raw_slot:
            continue

        parts = raw_slot.split()
        d_part = parts[0]
        t_raw = parts[1] if len(parts) > 1 else "000000"
        t_clean = re.sub(r"\D", "", t_raw).ljust(6, "0")[:6]
        slot_norm = f"{d_part} {t_clean}"

        meq = 0 if pd.isna(meq_s.iloc[idx]) else max(0, int(meq_s.iloc[idx]))
        local = 0 if pd.isna(loc_s.iloc[idx]) else max(0, int(loc_s.iloc[idx]))
        regional = 0 if pd.isna(reg_s.iloc[idx]) else max(0, int(reg_s.iloc[idx]))
        tele = 0 if pd.isna(tel_s.iloc[idx]) else max(0, int(tel_s.iloc[idx]))
        total_event = meq + local + regional + tele

        raw_times = str(row.get(times_col, "")).strip() if times_col else ""
        if raw_times.startswith("["):
            try:
                times_list = json.loads(raw_times)
                if not isinstance(times_list, list):
                    times_list = []
            except Exception:
                times_list = []
        else:
            times_list = (
                [t.strip() for t in re.split(r"[;|,]", raw_times) if t.strip()]
                if raw_times
                else []
            )
        times_list = [str(t) for t in times_list[:meq]]
        while len(times_list) < meq:
            times_list.append("")

        raw_status = str(row.get(status_col, "")).strip() if status_col else ""
        if total_event <= 0:
            status = "Skip"
        elif raw_status in VALID_STATUSES and raw_status != "Pending":
            status = raw_status
        else:
            status = "In Progress"

        picker = str(row.get(picker_col, "")).strip() if picker_col else ""

        raw_files = str(row.get(files_col, "")).strip() if files_col else ""
        if raw_files.startswith("["):
            try:
                files_list = json.loads(raw_files)
                if not isinstance(files_list, list):
                    files_list = []
            except Exception:
                files_list = []
        else:
            files_list = (
                [f.strip() for f in re.split(r"[;|]", raw_files) if f.strip()]
                if raw_files
                else []
            )

        updated_at = (
            str(row.get(upd_col, "")).strip() if upd_col else ""
        ) or NOW_ISO

        records.append({
            "slot": slot_norm,
            "MEQ": meq,
            "Local": local,
            "Regional": regional,
            "Teleseismik": tele,
            "meq_times": json.dumps(times_list, ensure_ascii=False),
            "status": status,
            "picker": picker,
            "files": json.dumps(files_list, ensure_ascii=False),
            "updated_at": updated_at,
        })

    records.sort(key=lambda r: r["slot"])
    return records


def fetch_existing_slots() -> set[str]:
    url = f"{GAS_URL}?t={int(time.time())}"
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not isinstance(data, list):
        return set()
    return {str(r.get("slot", "")).strip() for r in data if r.get("slot")}


def post_batch_with_retry(batch: list[dict], batch_num: int) -> str:
    payload = json.dumps(batch, ensure_ascii=False).encode("utf-8")
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(
                GAS_URL,
                data=payload,
                headers={"Content-Type": "text/plain;charset=utf-8"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as err:
            last_err = err
            wait = 2.5 * attempt
            print(f"  [retry {attempt}/{MAX_RETRIES}] Batch {batch_num} gagal ({err}), tunggu {wait:.1f}s...")
            time.sleep(wait)
    raise RuntimeError(f"Batch {batch_num} gagal setelah {MAX_RETRIES} percobaan: {last_err}")


def push_via_gas(records: list[dict], start_batch: int = 1, resume: bool = False) -> None:
    target = records
    if resume:
        try:
            existing = fetch_existing_slots()
            print(f"Resume mode: {len(existing)} slot sudah ada di Google Sheets.")
            target = [r for r in records if r["slot"] not in existing]
        except Exception as err:
            print(f"Warning: gagal cek slot existing ({err}), lanjut kirim semua.")

    total = len(target)
    if total == 0:
        print("Semua slot sudah ada di Sheets. Tidak ada yang perlu dikirim.")
        return

    total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE
    print(f"Pushing {total} rows to Google Apps Script ({total_batches} batches of {BATCH_SIZE})...")
    for idx, i in enumerate(range(0, total, BATCH_SIZE), start=1):
        if idx < start_batch:
            continue
        batch = target[i : i + BATCH_SIZE]
        body = post_batch_with_retry(batch, idx)
        print(f"  Batch {idx}/{total_batches}: {len(batch)} rows -> {body[:120]}")
        time.sleep(SLEEP_SEC)


def export_csv_backup(records: list[dict], out_path: str = "KMJ_monitoring_DB_seed.csv") -> None:
    pd.DataFrame(records, columns=HEADERS).to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"Saved backup CSV -> {out_path} ({len(records)} rows)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-batch", type=int, default=1)
    parser.add_argument("--resume", action="store_true", help="Lewati slot yang sudah ada di Sheets")
    args = parser.parse_args()

    if not os.path.exists(SRC_FILE):
        raise FileNotFoundError(f"Tidak ditemukan {SRC_FILE}")

    records = build_rows(SRC_FILE)
    print(f"Loaded {len(records)} slots from {SRC_FILE}")
    export_csv_backup(records)

    if GAS_URL and "YOUR_DEPLOYMENT_ID" not in GAS_URL:
        push_via_gas(records, start_batch=args.start_batch, resume=args.resume)
    else:
        print("Lewati push cloud: set KMJ_GAS_URL.")


if __name__ == "__main__":
    main()