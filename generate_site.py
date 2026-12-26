import hashlib
import json
import os
import re
import pandas as pd

print("CWD files:", os.listdir("."))

# ---------------------------------------------------------------------------
# 1. Konfigurasi Optional Client-Side Login Gate & Google Apps Script URL
# ---------------------------------------------------------------------------
PASSCODE = os.environ.get("KMJ_PASSCODE", "").strip()
EXPECTED_HASH = (
    hashlib.sha256(PASSCODE.encode("utf-8")).hexdigest() if PASSCODE else ""
)
GAS_URL = os.environ.get(
    "KMJ_GAS_URL",
    "https://script.google.com/macros/s/AKfycbzu-SVyQWuZK4Z4-6ECmDrq5zk_5hn_nXtpthDgLEv2XGvjx7s6DSuKYOlrhPwCjo6nGA/exec",
).strip()

DEFAULT_DRIVE_URL = (
    "https://drive.google.com/drive/u/0/folders/1TnI0MrCrQOJ_Q-rEE8JaCykNmc575iT7"
)

PICKER_USERS = ["Ade", "Amal", "Angga", "Farhan", "Hera", "Toto", "RizChan"]

if PASSCODE:
    print("Login gate enabled (SHA-256 hash embedded in index.html).")
else:
    print("Login gate disabled (set KMJ_PASSCODE env var to enable).")

# ---------------------------------------------------------------------------
# 2. Load CSV klasifikasi
# ---------------------------------------------------------------------------
src_file = (
    "Event_Classification_filled.csv"
    if os.path.exists("Event_Classification_filled.csv")
    else "Event_Classification.csv"
)
df = pd.read_csv(src_file, dtype=str, keep_default_na=False)

col_map = {c.strip().lower(): c for c in df.columns}
slot_col = (
    col_map.get("slot")
    or col_map.get("datetime")
    or col_map.get("time_slot")
    or df.columns[0]
)

for col in ["MEQ", "Local", "Regional", "Teleseismik", "Total_Event"]:
    matched = col_map.get(col.lower())
    if matched:
        df[col] = pd.to_numeric(df[matched], errors="coerce").fillna(0).astype(int)
    else:
        df[col] = 0

# ---------------------------------------------------------------------------
# 3. Scan folder FP_Detection / FP_detection -> fp_manifest.json
# ---------------------------------------------------------------------------
if os.path.isdir("FP_Detection"):
    FP_DIR = "FP_Detection"
elif os.path.isdir("FP_detection"):
    FP_DIR = "FP_detection"
else:
    FP_DIR = "FP_Detection"

fp_files = []
if os.path.isdir(FP_DIR):
    for root, _, filenames in os.walk(FP_DIR):
        for fn in filenames:
            if fn.lower().endswith(".png"):
                rel = os.path.relpath(os.path.join(root, fn), FP_DIR).replace("\\", "/")
                fp_files.append(rel)
fp_files.sort()

with open("fp_manifest.json", "w", encoding="utf-8") as f:
    json.dump(fp_files, f, indent=2)
print(f"Found {len(fp_files)} PNG files in {FP_DIR}/ -> saved fp_manifest.json")

# ---------------------------------------------------------------------------
# 4. Susun catalog records
# ---------------------------------------------------------------------------
BASE_DP = "./DP_Smartsolo_DP-set"
records = []
for _, row in df.iterrows():
    slot = str(row.get(slot_col, "")).strip()
    if not slot:
        continue
    parts = slot.split()
    d_part = parts[0]
    t_raw = parts[1] if len(parts) > 1 else "000000"
    t_clean = re.sub(r"\D", "", t_raw).ljust(6, "0")[:6]
    t_fmt = f"{t_clean[0:2]}:{t_clean[2:4]}:{t_clean[4:6]}"

    meq = int(row["MEQ"])
    local = int(row["Local"])
    regional = int(row["Regional"])
    tele = int(row["Teleseismik"])
    total = int(row["Total_Event"])
    if total == 0 and (meq + local + regional + tele) > 0:
        total = meq + local + regional + tele

    times_col = col_map.get("meq_times") or col_map.get("waktu_meq")
    raw_times = str(row.get(times_col, "")).strip() if times_col else ""
    csv_times = [t.strip() for t in re.split(r"[;|,]", raw_times) if t.strip()] if raw_times else []
    csv_times = csv_times[:meq]
    while len(csv_times) < meq:
        csv_times.append("")

    status_col = col_map.get("pick_status") or col_map.get("status")
    picker_col = col_map.get("picker")
    files_col = col_map.get("uploaded_files") or col_map.get("files")

    raw_status = str(row.get(status_col, "")).strip() if status_col else ""
    if total <= 0:
        init_status = "Skip"
    elif raw_status in ("Pending", "In Progress", "Done", "Skip") and raw_status != "Pending":
        init_status = raw_status
    else:
        init_status = "In Progress"

    init_picker = str(row.get(picker_col, "")).strip() if picker_col else ""
    raw_files = str(row.get(files_col, "")).strip() if files_col else ""
    init_files = [x.strip() for x in re.split(r"[;|]", raw_files) if x.strip()] if raw_files else []

    records.append({
        "slot": f"{d_part} {t_clean}",
        "date": d_part,
        "dateCompact": re.sub(r"\D", "", d_part),
        "time": t_fmt,
        "timeCompact": t_clean,
        "MEQ": meq,
        "Local": local,
        "Regional": regional,
        "Teleseismik": tele,
        "Total_Event": total,
        "csvTimes": csv_times,
        "initStatus": init_status,
        "initPicker": init_picker,
        "initFiles": init_files,
        "label": str(row.get(col_map.get("label", ""), "")).strip(),
        "folder_path": f"{BASE_DP}/{d_part}/{t_clean}",
    })

records.sort(key=lambda r: r["slot"])
print(f"Loaded {len(records)} slots from {src_file} (slot col: {slot_col})")

picker_options_html = "\n".join(
    f'        <option value="{u}">{u}</option>' for u in PICKER_USERS
)

template_html = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>KMJ-monitoring — MEQ Monitoring & FP Detection</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
  <style>
    :root {
      --bg: #f1f5f9; --card: #ffffff; --text: #0f172a; --muted: #64748b; --line: #e2e8f0;
      --p0: #f1f5f9; --p0t: #475569;
      --p1: #fee2e2; --p1t: #991b1b;
      --p2: #fef3c7; --p2t: #92400e;
      --p3: #dbeafe; --p3t: #1e40af;
      --p4: #f3e8ff; --p4t: #6b21a8;
      --ok: #dcfce7; --okt: #166534;
      --fp: #ede9fe; --fpt: #5b21b6;
      --accent: #0f172a; --accent2: #2563eb;
    }
    * { box-sizing: border-box; }
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: var(--bg); color: var(--text); }
    header {
      background: #0f172a; color: #f8fafc; padding: 14px 24px;
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
      position: sticky; top: 0; z-index: 20; box-shadow: 0 2px 8px rgba(0,0,0,.15);
    }
    header h1 { margin: 0; font-size: 17px; letter-spacing: -.01em; }
    header .sub { font-size: 12px; color: #94a3b8; margin-top: 2px; }
    .container { max-width: 1580px; margin: 16px auto; padding: 0 18px 40px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; margin-bottom: 12px; }
    .kpi { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 11px 14px; }
    .kpi .label { font-size: 10.5px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; font-weight: 600; }
    .kpi .val { font-size: 20px; font-weight: 700; margin-top: 4px; }
    .tabs { display: flex; gap: 6px; margin-bottom: 12px; }
    .tab-btn {
      padding: 8px 16px; border: 1px solid var(--line); background: #fff;
      border-radius: 8px; font-weight: 600; font-size: 13px; cursor: pointer;
    }
    .tab-btn.active { background: var(--accent2); color: #fff; border-color: var(--accent2); }
    .tab-pane { display: none; }
    .tab-pane.active { display: block; }
    .chart-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
      gap: 14px; margin-bottom: 14px;
    }
    .chart-card {
      background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px;
    }
    .chart-card h3 { margin: 0 0 10px; font-size: 14px; color: #334155; }
    .chart-box { position: relative; height: 260px; }
    .panel { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
    .bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    input, select, button {
      font-size: 12.5px; padding: 6px 10px; border: 1px solid #cbd5e1;
      border-radius: 7px; background: #fff; color: var(--text);
    }
    input[type="number"] { width: 56px; text-align: right; }
    button { cursor: pointer; font-weight: 600; transition: all .15s ease; }
    button:hover:not(:disabled) { background: #f8fafc; border-color: #94a3b8; }
    button:disabled { opacity: .6; cursor: not-allowed; }
    button.primary { background: var(--accent2); color: #fff; border-color: var(--accent2); }
    button.primary:hover:not(:disabled) { background: #1d4ed8; }
    button.done-btn { background: var(--ok); color: var(--okt); border-color: #86efac; }
    button.dark { background: var(--accent); color: #fff; border-color: var(--accent); }
    button.small { padding: 4px 8px; font-size: 11.5px; }
    .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
    .b-P0-NoEvent { background: var(--p0); color: var(--p0t); }
    .b-P1-Regional { background: var(--p1); color: var(--p1t); }
    .b-P2-Local { background: var(--p2); color: var(--p2t); }
    .b-P3-MEQ { background: var(--p3); color: var(--p3t); }
    .b-P4-Teleseismik { background: var(--p4); color: var(--p4t); }
    .btn-fp {
      background: var(--fp); color: var(--fpt); border: 1px solid #ddd6fe;
      padding: 4px 8px; border-radius: 6px; font-size: 11.5px; font-weight: 700;
    }
    .btn-fp:hover { background: #ddd6fe; }
    .table-wrap {
      overflow: auto; max-height: 620px; border: 1px solid var(--line);
      border-radius: 10px; background: var(--card);
    }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { border-bottom: 1px solid var(--line); padding: 7px 8px; text-align: left; white-space: nowrap; vertical-align: top; }
    th { background: #f8fafc; position: sticky; top: 0; z-index: 3; font-size: 11.5px; color: #334155; }
    tr:hover td { background: #f8fafc; }
    code { background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 11px; }
    .toast {
      font-size: 12px; color: var(--okt); background: var(--ok);
      padding: 5px 12px; border-radius: 999px; display: none; font-weight: 600;
    }
    .muted { color: var(--muted); font-size: 11px; }
    .file-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; max-width: 280px; }
    .chip {
      background: #eff6ff; border: 1px solid #bfdbfe; color: #1e3a8a;
      border-radius: 999px; padding: 2px 7px; font-size: 10.5px; display: inline-flex; align-items: center; gap: 4px;
    }
    .chip button { border: none; background: transparent; padding: 0; font-size: 12px; color: #dc2626; cursor: pointer; }
    .meq-times { margin-top: 2px; display: flex; flex-direction: column; gap: 4px; min-width: 150px; }
    .meq-row { display: flex; align-items: center; gap: 4px; }
    .meq-row input { padding: 3px 6px; font-size: 11.5px; width: 95px; }
    .event-upload-list { display: flex; flex-direction: column; gap: 5px; }
    .event-upload-row {
      display: flex; align-items: center; gap: 5px; font-size: 11px;
      background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 3px 6px;
    }
    .event-upload-row.uploaded { background: #f0fdf4; border-color: #bbf7d0; }
    .row-event td { background: #fffbeb; }
    .row-edited { outline: 2px solid #2563eb; outline-offset: -2px; }
    .pager { display: flex; justify-content: space-between; align-items: center; padding: 10px 4px; font-size: 12px; }

    .modal-backdrop {
      display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, .82);
      z-index: 100; justify-content: center; align-items: center; padding: 20px;
    }
    .modal-backdrop.active { display: flex; }
    .modal-box {
      background: #fff; border-radius: 12px; max-width: 1120px; width: 100%;
      max-height: 92vh; display: flex; flex-direction: column; overflow: hidden;
      box-shadow: 0 25px 50px -12px rgba(0,0,0,.4);
    }
    .modal-head {
      padding: 12px 18px; border-bottom: 1px solid var(--line);
      display: flex; justify-content: space-between; align-items: center; gap: 10px;
    }
    .modal-body {
      padding: 16px; overflow: auto; display: flex; flex-direction: column;
      align-items: center; justify-content: center; background: #0f172a; flex: 1; color: #e2e8f0;
    }
    .modal-body img { max-width: 100%; max-height: 68vh; border-radius: 6px; background: #fff; }
    .modal-foot {
      padding: 10px 18px; border-top: 1px solid var(--line);
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
      background: #f8fafc;
    }

    #authGate {
      position: fixed; inset: 0; background: #0f172a; z-index: 200;
      display: none; justify-content: center; align-items: center; padding: 20px;
    }
    #authGate.active { display: flex; }
    .auth-card {
      background: #fff; color: var(--text); border-radius: 14px; padding: 24px;
      width: 100%; max-width: 380px; box-shadow: 0 20px 40px rgba(0,0,0,.35);
    }
    .auth-card h2 { margin: 0 0 6px; font-size: 18px; }
    .auth-card label { display: block; font-size: 12px; font-weight: 600; margin-top: 12px; margin-bottom: 4px; }
    .auth-card input, .auth-card select { width: 100%; }
    .auth-err { color: #b91c1c; font-size: 12px; margin-top: 8px; min-height: 16px; }
  </style>
</head>
<body>
  <div id="authGate">
    <form class="auth-card" id="authForm">
      <h2>KMJ-monitoring Access</h2>
      <div class="muted">Pilih user dan masukkan passcode tim (gate sisi-klien).</div>
      <label for="authPicker">Pilih User / Picker</label>
      <select id="authPicker" required>
        <option value="">-- Pilih picker --</option>
__PICKER_OPTIONS__
      </select>
      <label for="authPass">Passcode Tim</label>
      <input id="authPass" type="password" required placeholder="Masukkan passcode" />
      <div class="auth-err" id="authErr"></div>
      <div style="margin-top:14px;display:flex;justify-content:flex-end;">
        <button type="submit" class="primary">Masuk Dashboard</button>
      </div>
    </form>
  </div>

  <header>
    <div>
      <h1>KMJ-monitoring — MEQ Monitoring & FP Detection</h1>
      <div class="sub" id="fpStatus">Memuat manifest __FP_DIR__...</div>
    </div>
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
      <span class="muted" id="activePickerBadge" style="color:#cbd5e1;"></span>
      <div id="toast" class="toast">Tersimpan</div>
      <button type="button" class="small" onclick="openAllFpGallery()">Galeri Semua FP PNG</button>
      <a href="help.html" target="_blank" rel="noopener" style="text-decoration:none;"><button type="button" class="small" title="Buka Panduan Penggunaan">? Bantuan</button></a>
      <button type="button" class="small" id="lockBtn" style="display:none;" onclick="lockGate()">Kunci</button>
    </div>
  </header>

  <div class="container">
    <div class="kpis" id="kpis"></div>

    <div class="tabs">
      <button type="button" class="tab-btn active" id="tabBtnMonitoring" onclick="switchTab('monitoring')">Monitoring & Upload</button>
      <button type="button" class="tab-btn" id="tabBtnRecap" onclick="switchTab('recap')">Rekapitulasi & Grafik</button>
    </div>

    <div id="paneMonitoring" class="tab-pane active">
      <div class="panel">
        <div class="bar">
          <select id="slotScope">
            <option value="all">Semua Slot (Full Grid)</option>
            <option value="event_only">Hanya Slot Ada Event (>0)</option>
            <option value="has_fp">Hanya Slot Ada PNG __FP_DIR__</option>
            <option value="edited_only">Hanya Update User Baru</option>
          </select>
          <select id="prioFilter">
            <option value="">Semua Prioritas</option>
            <option value="P1-Regional">P1-Regional</option>
            <option value="P2-Local">P2-Local</option>
            <option value="P3-MEQ">P3-MEQ</option>
            <option value="P4-Teleseismik">P4-Teleseismik</option>
            <option value="P0-NoEvent">P0-NoEvent</option>
          </select>
          <select id="statusFilter">
            <option value="">Semua Status</option>
            <option value="In Progress">In Progress</option>
            <option value="Done">Done</option>
            <option value="Skip">Skip</option>
            <option value="Pending">Pending</option>
          </select>
          <input id="dateFilter" type="date" title="Pilih tanggal slot" />
          <select id="timeSlotFilter" title="Pilih slot waktu 10 menit">
            <option value="">Semua Slot 10 Menit</option>
          </select>
          <button type="button" class="small" id="clearDateTimeBtn">Reset Tgl/Jam</button>
          <input id="searchInput" type="search" placeholder="Cari slot / tanggal / waktu / file..." style="min-width:210px;" />
          <label style="font-size:12px;display:flex;align-items:center;gap:5px;">
            Drive:
            <input id="driveUrl" type="url" size="24" placeholder="https://drive.google.com/..." />
          </label>
          <button id="openDriveBtn" type="button">Buka Drive</button>
          <button id="importJsonBtn" type="button">Import Progress JSON</button>
          <input id="importJsonInput" type="file" accept=".json" style="display:none;" />
          <button id="exportCatalogBtn" type="button">Export CSV</button>
          <button id="syncCloudBtn" type="button">Sync Cloud</button>
          <button id="exportProgressBtn" class="primary" type="button">Export Progress JSON</button>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Slot Waktu</th>
              <th>Prioritas</th>
              <th>FP Detection (PNG)</th>
              <th>MEQ</th>
              <th>Local</th>
              <th>Regional</th>
              <th>Tele</th>
              <th>Total</th>
              <th>List Waktu MEQ</th>
              <th>Status</th>
              <th>Picker</th>
              <th>Upload per Event (#1, #2, #3...)</th>
              <th>Folder Lokal</th>
            </tr>
          </thead>
          <tbody id="tbody"></tbody>
        </table>
      </div>

      <div class="pager">
        <div id="pageInfo" class="muted"></div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="small" id="prevPage">← Prev</button>
          <button type="button" class="small" id="nextPage">Next →</button>
        </div>
      </div>
    </div>

    <div id="paneRecap" class="tab-pane">
      <div class="chart-grid">
        <div class="chart-card">
          <h3>Status Slot Keseluruhan</h3>
          <div class="chart-box"><canvas id="chartStatus"></canvas></div>
        </div>
        <div class="chart-card">
          <h3>Progress MEQ per Tanggal (Done vs Sisa)</h3>
          <div class="chart-box"><canvas id="chartDaily"></canvas></div>
        </div>
        <div class="chart-card">
          <h3>Progress per Picker</h3>
          <div class="chart-box"><canvas id="chartPicker"></canvas></div>
        </div>
      </div>

      <div class="panel">
        <h3 style="margin:0 0 8px;font-size:14px;">Tabel Rekapitulasi MEQ per Tanggal</h3>
        <div style="overflow:auto;max-height:360px;">
          <table>
            <thead>
              <tr>
                <th>Tanggal</th>
                <th>Total Event MEQ</th>
                <th>Sudah Upload (Done)</th>
                <th>Belum Upload (In Progress)</th>
                <th>% Progress</th>
              </tr>
            </thead>
            <tbody id="recapTbody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <!-- Modal Lightbox Preview PNG -->
  <div class="modal-backdrop" id="fpModal" onclick="if(event.target===this) closeFpModal()">
    <div class="modal-box">
      <div class="modal-head">
        <div>
          <strong id="modalTitle">FP Detection Preview</strong>
          <div class="muted" id="modalSub"></div>
        </div>
        <div style="display:flex;gap:6px;">
          <a id="modalOpenRaw" href="#" target="_blank" rel="noopener"><button type="button" class="small">Buka Tab Baru</button></a>
          <button type="button" class="small dark" onclick="closeFpModal()">Tutup (Esc)</button>
        </div>
      </div>
      <div class="modal-body">
        <img id="modalImg" src="" alt="FP Detection PNG" onerror="handleModalImgError()" />
        <div id="modalErr" class="muted" style="display:none;margin-top:10px;color:#fca5a5;">
          Gambar tidak ditemukan di repo/folder. Pastikan file PNG sudah di-push ke folder <code>__FP_DIR__/</code>.
        </div>
      </div>
      <div class="modal-foot">
        <div class="muted" id="modalCounter"></div>
        <div style="display:flex;gap:8px;">
          <button type="button" class="small" onclick="stepFp(-1)">← Sebelumnya</button>
          <button type="button" class="small" onclick="stepFp(1)">Berikutnya →</button>
        </div>
      </div>
    </div>
  </div>

  <script>
    const BASE_CATALOG = __CATALOG_JSON__;
    const FP_FALLBACK = __FP_FALLBACK_JSON__;
    const FP_DIR = __FP_DIR_JSON__;
    const EXPECTED_HASH = __EXPECTED_HASH_JSON__;
    const GAS_URL = __GAS_URL_JSON__;
    const DEFAULT_DRIVE_URL = __DEFAULT_DRIVE_URL_JSON__;
    const MAX_DRIVE_UPLOAD_BYTES = 3 * 1024 * 1024; // Maksimal 3 MB
    const KEY_REC = "kmj_monitoring_records_v6";
    const KEY_DRIVE = "kmj_monitoring_drive_v6";
    const KEY_AUTH = "kmj_monitoring_auth_v1";
    const KEY_DIRTY = "kmj_monitoring_dirty_v1";
    const PAGE_SIZE = 100;

    let fpManifest = Array.isArray(FP_FALLBACK) ? [...FP_FALLBACK] : [];
    let dirtySlots = new Set(JSON.parse(localStorage.getItem(KEY_DIRTY) || "[]"));
    const pendingEventFiles = new Map(); // key = `${slot}__#${idx}` -> File
    const uploadingKeys = new Set();     // key = `${slot}__#${idx}`
    let cloudPushTimer = null;
    let isSyncing = false;
    let currentPage = 1;
    let modalList = [];
    let modalIdx = 0;
    let currentPicker = "";

    let chartStatusInst = null;
    let chartDailyInst = null;
    let chartPickerInst = null;

    (function populateTenMinSlots() {
      for (let m = 0; m < 24 * 60; m += 10) {
        const hh = String(Math.floor(m / 60)).padStart(2, "0");
        const mm = String(m % 60).padStart(2, "0");
        const val = `${hh}:${mm}`;
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = val;
        timeSlotFilter.appendChild(opt);
      }
    })();

    function normalizeFpPath(item) {
      const clean = String(item || "").replace(/^\/+/, "").replace(/\\/g, "/");
      if (clean.toLowerCase().startsWith("fp_detection/")) return clean;
      return `${FP_DIR}/${clean}`;
    }

    function extractFolderId(url) {
      const m = String(url || "").match(/\/folders\/([a-zA-Z0-9_-]+)/);
      return m ? m[1] : "1TnI0MrCrQOJ_Q-rEE8JaCykNmc575iT7";
    }

    function cleanHHMMSS(val, fallback) {
      const digits = String(val || "").replace(/\D/g, "");
      if (digits.length >= 6) return digits.slice(0, 6);
      if (digits.length >= 4) return digits.padEnd(6, "0");
      return String(fallback || "000000").replace(/\D/g, "").padEnd(6, "0").slice(0, 6);
    }

    function fmtHHMMSS(hhmmss) {
      const s = cleanHHMMSS(hhmmss, "000000");
      return `${s.slice(0, 2)}:${s.slice(2, 4)}:${s.slice(4, 6)}`;
    }

    function parseJsonSafe(val, fallback) {
      if (Array.isArray(val)) return val;
      if (typeof val !== "string" || !val.trim()) return fallback;
      try { return JSON.parse(val); } catch { return fallback; }
    }

    function saveDirty() {
      localStorage.setItem(KEY_DIRTY, JSON.stringify([...dirtySlots]));
    }

    function markDirty(r) {
      r.userEdited = true;
      r.edited = true;
      r.updatedAt = new Date().toISOString();
      dirtySlots.add(r.slot);
      saveDirty();
      persist();
      scheduleCloudPush();
    }

    async function sha256Hex(text) {
      const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
      return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
    }

    function initAuthGate() {
      if (!EXPECTED_HASH) return;
      lockBtn.style.display = "inline-block";
      const saved = JSON.parse(sessionStorage.getItem(KEY_AUTH) || "null");
      if (saved && saved.hash === EXPECTED_HASH) {
        currentPicker = saved.picker || "";
        activePickerBadge.textContent = currentPicker ? `Picker: ${currentPicker}` : "";
        return;
      }
      authGate.classList.add("active");
    }

    authForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const picker = authPicker.value.trim();
      const pass = authPass.value;
      const digest = await sha256Hex(pass);
      if (digest !== EXPECTED_HASH) {
        authErr.textContent = "Passcode tidak cocok.";
        return;
      }
      currentPicker = picker;
      sessionStorage.setItem(KEY_AUTH, JSON.stringify({ hash: digest, picker }));
      activePickerBadge.textContent = currentPicker ? `Picker: ${currentPicker}` : "";
      authErr.textContent = "";
      authPass.value = "";
      authGate.classList.remove("active");
    });

    window.lockGate = () => {
      sessionStorage.removeItem(KEY_AUTH);
      authGate.classList.add("active");
    };

    function loadRecords() {
      const saved = JSON.parse(localStorage.getItem(KEY_REC) || "{}");
      return BASE_CATALOG.map(base => {
        const s = saved[base.slot] || {};
        const userEdited = Boolean(s.userEdited);
        const meq = userEdited && Number.isFinite(s.MEQ) ? s.MEQ : base.MEQ;
        const local = userEdited && Number.isFinite(s.Local) ? s.Local : base.Local;
        const regional = userEdited && Number.isFinite(s.Regional) ? s.Regional : base.Regional;
        const tele = userEdited && Number.isFinite(s.Teleseismik) ? s.Teleseismik : base.Teleseismik;
        const total = meq + local + regional + tele;
        const srcTimes = userEdited && Array.isArray(s.meqTimes) ? s.meqTimes : base.csvTimes;
        const meqTimes = srcTimes.slice(0, meq);
        while (meqTimes.length < meq) meqTimes.push("");
        const fallbackStatus = total <= 0 ? "Skip" : "In Progress";
        return {
          ...base,
          MEQ: meq, Local: local, Regional: regional, Teleseismik: tele, Total_Event: total,
          status: s.status || base.initStatus || fallbackStatus,
          picker: s.picker || base.initPicker || "",
          files: Array.isArray(s.files) ? s.files : (base.initFiles || []),
          meqTimes,
          userEdited,
          edited: userEdited,
          updatedAt: s.updatedAt || "",
        };
      });
    }

    let records = loadRecords();

    if (records.length) {
      const dates = records.map(r => r.date).filter(d => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
      if (dates.length) {
        dateFilter.min = dates[0];
        dateFilter.max = dates[dates.length - 1];
      }
    }

    function matchFpImages(r) {
      if (!fpManifest.length) return [];
      const d = r.dateCompact;
      const dDash = r.date.toLowerCase();
      const hh = r.timeCompact.slice(0, 2);
      const mm = r.timeCompact.slice(2, 4);
      const ss = r.timeCompact.slice(4, 6);

      const reExactSec = new RegExp(`(^|[^0-9])${hh}[:_-]?${mm}[:_-]?${ss}([^0-9]|$)`);
      const reExactMin = new RegExp(`(^|[^0-9])${hh}[:_-]?${mm}([0-5][0-9])?([^0-9]|$)`);

      const sameDate = fpManifest.filter(p => {
        const norm = p.toLowerCase();
        return (d && norm.includes(d)) || (dDash && norm.includes(dDash));
      });

      const exactSec = sameDate.find(p => reExactSec.test(p.toLowerCase()));
      if (exactSec) return [exactSec];

      const exactMin = sameDate.find(p => reExactMin.test(p.toLowerCase()));
      return exactMin ? [exactMin] : [];
    }

    fetch("fp_manifest.json?t=" + Date.now())
      .then(res => res.ok ? res.json() : Promise.reject())
      .then(data => {
        if (Array.isArray(data) && data.length > 0) {
          fpManifest = data;
          fpStatus.textContent = `${FP_DIR}: ${fpManifest.length} file PNG terdeteksi (auto-sync GitHub Pages)`;
          render();
        } else {
          fpStatus.textContent = `${FP_DIR}: ${fpManifest.length} file PNG`;
        }
      })
      .catch(() => {
        fpStatus.textContent = `${FP_DIR}: ${fpManifest.length} file PNG (fallback build)`;
      });

    async function pullCloudProgress(silent = false) {
      if (!GAS_URL || !GAS_URL.startsWith("http")) return;
      if (isSyncing) return;
      isSyncing = true;
      try {
        const res = await fetch(`${GAS_URL}?t=${Date.now()}`, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const rows = await res.json();
        if (!Array.isArray(rows)) return;

        const byKey = new Map(records.map(r => [r.slot, r]));
        let merged = 0;

        for (const row of rows) {
          const r = byKey.get(String(row.slot || "").trim());
          if (!r) continue;

          const cloudTs = Date.parse(row.updated_at || 0) || 0;
          const localTs = Date.parse(r.updatedAt || 0) || 0;
          if (dirtySlots.has(r.slot) && localTs > cloudTs) continue;
          if (r.userEdited && localTs > cloudTs) continue;

          const meq = Math.max(0, parseInt(row.MEQ, 10) || 0);
          const localEv = Math.max(0, parseInt(row.Local, 10) || 0);
          const regional = Math.max(0, parseInt(row.Regional, 10) || 0);
          const tele = Math.max(0, parseInt(row.Teleseismik, 10) || 0);
          const parsedTimes = parseJsonSafe(row.meq_times, []);
          const meqTimes = Array.from({ length: meq }, (_, i) => String(parsedTimes[i] || ""));

          r.MEQ = meq;
          r.Local = localEv;
          r.Regional = regional;
          r.Teleseismik = tele;
          r.Total_Event = meq + localEv + regional + tele;
          r.meqTimes = meqTimes;
          r.status = row.status || (r.Total_Event <= 0 ? "Skip" : "In Progress");
          r.picker = row.picker || "";
          r.files = parseJsonSafe(row.files, []);
          r.userEdited = true;
          r.edited = true;
          r.updatedAt = row.updated_at || r.updatedAt || "";
          dirtySlots.delete(r.slot);
          merged++;
        }

        saveDirty();
        persist();
        render();
        if (!silent) showToast(`Sync selesai (${merged} slot)`);
      } catch (err) {
        console.warn("Pull cloud gagal:", err);
        if (!silent) alert("Gagal mengambil data dari Google Sheets. Cek URL deployment Apps Script.");
      } finally {
        isSyncing = false;
      }
    }

    function scheduleCloudPush() {
      if (!GAS_URL || !GAS_URL.startsWith("http")) return;
      clearTimeout(cloudPushTimer);
      cloudPushTimer = setTimeout(pushCloudProgress, 800);
    }

    async function pushCloudProgress() {
      if (!GAS_URL || !GAS_URL.startsWith("http") || !dirtySlots.size) return;
      const batch = [...dirtySlots]
        .map(slot => records.find(r => r.slot === slot))
        .filter(Boolean)
        .map(r => ({
          slot: r.slot,
          MEQ: r.MEQ,
          Local: r.Local,
          Regional: r.Regional,
          Teleseismik: r.Teleseismik,
          meq_times: r.meqTimes,
          status: r.status,
          picker: r.picker,
          files: r.files,
          user_edited: true,
          updated_at: r.updatedAt || new Date().toISOString(),
        }));

      try {
        await fetch(GAS_URL, {
          method: "POST",
          headers: { "Content-Type": "text/plain;charset=utf-8" },
          body: JSON.stringify(batch),
        });
        batch.forEach(item => dirtySlots.delete(item.slot));
        saveDirty();
        showToast(`Tersimpan ke Sheets (${batch.length} slot)`);
      } catch (err) {
        console.warn("Push cloud gagal (tersimpan lokal):", err);
      }
    }

    function fileToBase64(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const res = String(reader.result || "");
          const idx = res.indexOf(",");
          resolve(idx >= 0 ? res.slice(idx + 1) : res);
        };
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }

    async function uploadFileToDrive(slot, file, customStamp) {
      if (!GAS_URL || !GAS_URL.startsWith("http")) {
        alert("GAS_URL belum diatur. Cek variabel KMJ_GAS_URL.");
        return false;
      }
    if (!file.name.toLowerCase().endsWith(".pick")) {
      alert(`Hanya file format .pick yang diizinkan ("${file.name}").`);
      return false;
    }
    if (file.size >= MAX_DRIVE_UPLOAD_BYTES) {
      alert(`File "${file.name}" berukuran >= 3 MB. Maksimal harus kurang dari 3 MB.`);
      return false;
    }
      const targetFolderUrl = (driveUrl.value || DEFAULT_DRIVE_URL).trim();
      const base64Data = await fileToBase64(file);
      const payload = {
        action: "upload_file",
        slot,
        customStamp,
        fileName: file.name,
        mimeType: file.type || "application/octet-stream",
        folderUrl: targetFolderUrl,
        folderId: extractFolderId(targetFolderUrl),
        base64Data,
      };
      try {
        const res = await fetch(GAS_URL, {
          method: "POST",
          headers: { "Content-Type": "text/plain;charset=utf-8" },
          body: JSON.stringify(payload),
        });
        const text = await res.text();
        let out = {};
        try { out = JSON.parse(text); } catch { out = { ok: false, error: text.slice(0, 200) }; }
        if (!out.ok) {
          alert(`Upload gagal: ${out.error || "Unknown error"}`);
          return false;
        }
        return true;
      } catch (err) {
        alert(`Gagal terhubung ke Apps Script: ${err.message}`);
        return false;
      }
    }

    async function deleteFileFromDrive(slot, customStamp, fileName) {
      if (!GAS_URL || !GAS_URL.startsWith("http")) {
        alert("GAS_URL belum diatur.");
        return false;
      }
      const targetFolderUrl = (driveUrl.value || DEFAULT_DRIVE_URL).trim();
      try {
        const res = await fetch(GAS_URL, {
          method: "POST",
          headers: { "Content-Type": "text/plain;charset=utf-8" },
          body: JSON.stringify({
            action: "delete_file",
            slot,
            customStamp,
            fileName: fileName || "",
            folderId: extractFolderId(targetFolderUrl),
          }),
        });
        const text = await res.text();
        let out = {};
        try { out = JSON.parse(text); } catch { out = { ok: false, error: text.slice(0, 200) }; }
        if (!out.ok) {
          alert(`Gagal hapus di Drive: ${out.error || "Unknown error"}`);
          return false;
        }
        return true;
      } catch (err) {
        alert(`Gagal terhubung ke Apps Script: ${err.message}`);
        return false;
      }
    }
    
    window.openUploadDrive = () => {
      const targetUrl = (driveUrl.value || DEFAULT_DRIVE_URL).trim();
      if (targetUrl.startsWith("http")) window.open(targetUrl, "_blank", "noopener");
    };

    function computePriority(r) {
      if (r.Total_Event <= 0) return "P0-NoEvent";
      if (r.Regional > 0) return "P1-Regional";
      if (r.Local > 0) return "P2-Local";
      if (r.MEQ > 0) return "P3-MEQ";
      return "P4-Teleseismik";
    }

    function persist() {
      const map = {};
      for (const r of records) {
        if (r.userEdited || r.files.length > 0 || r.picker || (r.Total_Event > 0 && r.status !== "In Progress") || (r.Total_Event <= 0 && r.status !== "Skip")) {
          map[r.slot] = {
            MEQ: r.MEQ, Local: r.Local, Regional: r.Regional, Teleseismik: r.Teleseismik,
            status: r.status, picker: r.picker, files: r.files, meqTimes: r.meqTimes,
            userEdited: Boolean(r.userEdited), edited: Boolean(r.userEdited), updatedAt: r.updatedAt || ""
          };
        }
      }
      localStorage.setItem(KEY_REC, JSON.stringify(map));
    }

    function showToast(msg) {
      toast.textContent = msg;
      toast.style.display = "inline-block";
      clearTimeout(window._t);
      window._t = setTimeout(() => toast.style.display = "none", 2200);
    }

    driveUrl.value = localStorage.getItem(KEY_DRIVE) || DEFAULT_DRIVE_URL;
    driveUrl.onchange = () => localStorage.setItem(KEY_DRIVE, driveUrl.value.trim() || DEFAULT_DRIVE_URL);
    openDriveBtn.onclick = () => window.openUploadDrive();

    function renderKPIs() {
      const sum = k => records.reduce((a, b) => a + b[k], 0);
      const evSlots = records.filter(r => r.Total_Event > 0).length;
      const updatedSlots = records.filter(r => r.userEdited).length;
      const fpMatchedSlots = records.filter(r => matchFpImages(r).length > 0).length;
      const data = [
        ["Total Slot", records.length.toLocaleString()],
        ["Slot Ada Event", evSlots.toLocaleString()],
        ["MEQ / Local / Reg / Tele", `${sum("MEQ")} / ${sum("Local")} / ${sum("Regional")} / ${sum("Teleseismik")}`],
        [`PNG ${FP_DIR}`, `${fpManifest.length} (${fpMatchedSlots} slot)`],
        ["Update User Baru", updatedSlots.toLocaleString()],
      ];
      kpis.innerHTML = data.map(([l, v]) => `<div class="kpi"><div class="label">${l}</div><div class="val">${v}</div></div>`).join("");
    }

    function getFiltered() {
      const scope = slotScope.value;
      const pf = prioFilter.value;
      const sf = statusFilter.value;
      const df = dateFilter.value;
      const tf = timeSlotFilter.value;
      const q = searchInput.value.trim().toLowerCase();
      return records.filter(r => {
        const prio = computePriority(r);
        const fps = matchFpImages(r);
        if (scope === "event_only" && r.Total_Event <= 0) return false;
        if (scope === "has_fp" && fps.length === 0) return false;
        if (scope === "edited_only" && !r.userEdited) return false;
        if (pf && prio !== pf) return false;
        if (sf && r.status !== sf) return false;
        if (df && r.date !== df && r.dateCompact !== df.replace(/-/g, "")) return false;
        if (tf && r.time.slice(0, 5) !== tf) return false;
        if (q) {
          const hay = `${r.slot} ${prio} ${r.picker} ${r.files.join(" ")} ${r.meqTimes.join(" ")} ${fps.join(" ")}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    }

    function render() {
      renderKPIs();
      const filtered = getFiltered();
      const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
      if (currentPage > totalPages) currentPage = totalPages;
      const start = (currentPage - 1) * PAGE_SIZE;
      const shown = filtered.slice(start, start + PAGE_SIZE);

      tbody.innerHTML = shown.map(r => {
        const prio = computePriority(r);
        const fps = matchFpImages(r);
        const cls = [r.Total_Event > 0 ? "row-event" : "", r.userEdited ? "row-edited" : ""].join(" ").trim();
        const fpCell = fps.length
          ? `<button type="button" class="btn-fp" onclick="openSlotFp('${r.slot}')">Lihat PNG</button>`
          : `<span class="muted">-</span>`;

        const meqInputs = r.MEQ > 0
          ? `<div class="meq-times">${Array.from({ length: r.MEQ }, (_, i) => `
              <div class="meq-row">
                <span class="muted">#${i+1}</span>
                <input type="text" value="${r.meqTimes[i] || ""}" placeholder="HH:MM:SS" onchange="setMeqTime('${r.slot}', ${i}, this.value)" />
              </div>`).join("")}</div>`
          : `<span class="muted">-</span>`;

        let uploadCellHtml = "";
        if (r.MEQ > 0) {
          uploadCellHtml = `<div class="event-upload-list">` +
            Array.from({ length: r.MEQ }, (_, i) => {
              const tRaw = (r.meqTimes[i] || "").trim();
              const hhmmss = tRaw ? cleanHHMMSS(tRaw, r.timeCompact) : "";
              const stamp = hhmmss ? `${r.dateCompact}_${hhmmss}` : "";
              const uploadedForIdx = stamp ? r.files.find(fn => fn.startsWith(`${stamp}__`)) : null;
              const key = `${r.slot}__#${i}`;
              const staged = pendingEventFiles.get(key);
              const isUp = uploadingKeys.has(key);

              const btnLabel = isUp ? "..." : (uploadedForIdx ? "Ganti" : "Upload");
              const btnClass = uploadedForIdx ? "small done-btn" : "small primary";
              const statusTag = uploadedForIdx
                ? `<span style="color:#166534;font-weight:700;min-width:54px;">#${i + 1} ✓</span>`
                : `<span class="muted" style="min-width:54px;"><b>#${i + 1}</b> ${tRaw ? fmtHHMMSS(hhmmss) : "(isi jam)"}</span>`;

              return `<div class="event-upload-row ${uploadedForIdx ? "uploaded" : ""}">
                ${statusTag}
                <input type="file" accept=".pick" ${!tRaw ? "disabled" : ""} style="width:105px;padding:1px;font-size:10.5px;"
                    onchange="stageEventFile('${r.slot}', ${i}, this.files, this)" />
                <button type="button" class="${btnClass}" ${(!tRaw || isUp) ? "disabled" : ""}
                  onclick="triggerEventUpload('${r.slot}', ${i})">${btnLabel}</button>
                ${uploadedForIdx ? `<button type="button" class="small" style="color:#dc2626;border-color:#fca5a5;" ${isUp ? "disabled" : ""}
                  onclick="deleteEventFile('${r.slot}', ${i})">Hapus</button>` : ""}
                ${staged ? `<span class="muted" title="${staged.name}">(${staged.name.slice(0, 10)}${staged.name.length > 10 ? "…" : ""})</span>` : ""}
              </div>`;
            }).join("") +
            `</div>`;
        } else {
          uploadCellHtml = `<span class="muted">Tidak ada slot MEQ</span>`;
        }

        const chips = r.files.map((f, idx) =>
          `<span class="chip" title="${f}">${f} <button type="button" onclick="removeFile('${r.slot}', ${idx})">×</button></span>`
        ).join("");

        const encodedPath = encodeURIComponent(r.folder_path);
        return `<tr class="${cls}">
          <td><b>${r.date}</b><br><span class="muted">${r.time}</span></td>
          <td><span class="badge b-${prio}">${prio}</span></td>
          <td>${fpCell}</td>
          <td><input type="number" min="0" value="${r.MEQ}" onchange="setClass('${r.slot}', 'MEQ', this.value)" /></td>
          <td><input type="number" min="0" value="${r.Local}" onchange="setClass('${r.slot}', 'Local', this.value)" /></td>
          <td><input type="number" min="0" value="${r.Regional}" onchange="setClass('${r.slot}', 'Regional', this.value)" /></td>
          <td><input type="number" min="0" value="${r.Teleseismik}" onchange="setClass('${r.slot}', 'Teleseismik', this.value)" /></td>
          <td><b>${r.Total_Event}</b></td>
          <td>${meqInputs}</td>
          <td>
            <select onchange="setStatus('${r.slot}', this.value)">
              ${["In Progress","Done","Skip","Pending"].map(s => `<option ${r.status===s?"selected":""}>${s}</option>`).join("")}
            </select>
          </td>
          <td><input size="8" value="${r.picker}" placeholder="Picker" onchange="setPicker('${r.slot}', this.value)" /></td>
          <td>
            ${uploadCellHtml}
            <div class="file-chips">${chips}</div>
          </td>
          <td><code>${r.folder_path}</code> <button type="button" class="small" onclick="copyEncodedPath('${encodedPath}')">Copy</button></td>
        </tr>`;
      }).join("");

      pageInfo.textContent = `Menampilkan ${filtered.length ? start + 1 : 0}–${Math.min(start + PAGE_SIZE, filtered.length)} dari ${filtered.length} slot (Halaman ${currentPage}/${totalPages})`;
      prevPage.disabled = currentPage <= 1;
      nextPage.disabled = currentPage >= totalPages;

      if (paneRecap.classList.contains("active")) {
        renderRecapCharts();
      }
    }

    window.copyEncodedPath = enc => {
      navigator.clipboard?.writeText(decodeURIComponent(enc));
      showToast("Path tersalin");
    };

    window.handleModalImgError = () => {
      modalImg.style.display = "none";
      modalErr.style.display = "block";
    };

    function updateModal() {
      if (!modalList.length) return;
      const url = encodeURI(normalizeFpPath(modalList[modalIdx]));
      modalErr.style.display = "none";
      modalImg.style.display = "block";
      modalImg.src = url;
      modalOpenRaw.href = url;
      modalSub.textContent = url;
      modalCounter.textContent = `Gambar ${modalIdx + 1} dari ${modalList.length}`;
    }
    window.openSlotFp = (slot) => {
      const r = records.find(x => x.slot === slot);
      if (!r) return;
      modalList = matchFpImages(r);
      modalIdx = 0;
      modalTitle.textContent = `Slot ${r.date} ${r.time}`;
      updateModal();
      fpModal.classList.add("active");
    };
    window.openAllFpGallery = () => {
      if (!fpManifest.length) return alert(`Belum ada file PNG di ${FP_DIR}/ atau fp_manifest.json.`);
      modalList = fpManifest;
      modalIdx = 0;
      modalTitle.textContent = `Galeri Semua ${FP_DIR} PNG`;
      updateModal();
      fpModal.classList.add("active");
    };
    window.closeFpModal = () => fpModal.classList.remove("active");
    window.stepFp = (d) => {
      if (!modalList.length) return;
      modalIdx = (modalIdx + d + modalList.length) % modalList.length;
      updateModal();
    };
    document.addEventListener("keydown", e => {
      if (!fpModal.classList.contains("active")) return;
      if (e.key === "Escape") closeFpModal();
      if (e.key === "ArrowRight") stepFp(1);
      if (e.key === "ArrowLeft") stepFp(-1);
    });

    function bySlot(slot) { return records.find(r => r.slot === slot); }
    function stampPicker(r) {
      if (!r.picker && currentPicker) r.picker = currentPicker;
    }

    window.setClass = async (slot, field, val) => {
      const r = bySlot(slot); if (!r) return;
      const n = Math.max(0, parseInt(val, 10) || 0);
      r[field] = n;
      r.Total_Event = r.MEQ + r.Local + r.Regional + r.Teleseismik;

      if (field === "MEQ") {
        r.meqTimes = r.meqTimes.slice(0, n);
        while (r.meqTimes.length < n) r.meqTimes.push("");
      }

      // Jika jadi No Event (Total_Event == 0) dan masih ada file ter-upload
      if (r.Total_Event === 0 && r.files.length > 0) {
        const okDel = confirm(
          `Slot ini berubah menjadi No Event (0).\nHapus juga ${r.files.length} file yang sudah ter-upload dari dashboard dan Google Drive?`
        );
        if (okDel) {
          for (const fn of [...r.files]) {
            const stamp = fn.includes("__") ? fn.split("__")[0] : "";
            await deleteFileFromDrive(r.slot, stamp, fn);
          }
          r.files = [];
          r.status = "Skip";
          showToast("File dihapus & slot diset Skip");
        }
      } else if (!r.userEdited || r.status === "Pending") {
        r.status = r.Total_Event <= 0 ? "Skip" : "In Progress";
      }

      stampPicker(r);
      markDirty(r);
      render();
    };

    window.setMeqTime = (slot, idx, val) => {
      const r = bySlot(slot); if (!r) return;
      r.meqTimes[idx] = val.trim();
      stampPicker(r);
      markDirty(r);
      render();
    };
    window.setStatus = (slot, status) => {
      const r = bySlot(slot); if (!r) return;
      if (status === "Done" && r.files.length === 0) {
        alert("Wajib lampirkan minimal 1 file/bukti upload sebelum menandai Done.");
        render(); return;
      }
      r.status = status; stampPicker(r); markDirty(r); render();
    };
    window.setPicker = (slot, picker) => {
      const r = bySlot(slot); if (!r) return;
      r.picker = picker.trim(); markDirty(r);
    };

    window.stageEventFile = (slot, idx, fileList, inputEl) => {
      const f = fileList?.[0];
      if (!f) return;
    
      const isPick = f.name.toLowerCase().endsWith(".pick");
      if (!isPick) {
        alert(`Format tidak diizinkan: "${f.name}"\nHanya file dengan ekstensi .pick yang boleh diupload.`);
        if (inputEl) inputEl.value = "";
        pendingEventFiles.delete(`${slot}__#${idx}`);
        return;
      }
    
      if (f.size >= MAX_DRIVE_UPLOAD_BYTES) {
        const mb = (f.size / (1024 * 1024)).toFixed(2);
        alert(`Ukuran file terlalu besar (${mb} MB).\nMaksimal ukuran file kurang dari 3 MB.`);
        if (inputEl) inputEl.value = "";
        pendingEventFiles.delete(`${slot}__#${idx}`);
        return;
      }
    
      pendingEventFiles.set(`${slot}__#${idx}`, f);
      render();
    };

    window.triggerEventUpload = async (slot, idx) => {
      const r = bySlot(slot); if (!r) return;
      const rawTime = (r.meqTimes[idx] || "").trim();
      if (!rawTime) {
        alert(`Isi dulu waktu MEQ #${idx + 1} sebelum upload.`);
        return;
      }

      const key = `${slot}__#${idx}`;
      const f = pendingEventFiles.get(key);
      if (!f) {
        alert(`Pilih file untuk #${idx + 1} (${rawTime}) terlebih dahulu.`);
        return;
      }

      const hhmmss = cleanHHMMSS(rawTime, r.timeCompact);
      const stamp = `${r.dateCompact}_${hhmmss}`;
      const storedName = `${stamp}__${f.name}`;

      const okConfirm = confirm(
        `Upload untuk #${idx + 1} (${fmtHHMMSS(hhmmss)})?\nNama file di Drive:\n${storedName}`
      );
      if (!okConfirm) return;

      uploadingKeys.add(key);
      render();

      const ok = await uploadFileToDrive(slot, f, stamp);
      uploadingKeys.delete(key);
      pendingEventFiles.delete(key);

      if (ok) {
        r.files = r.files.filter(name => !name.startsWith(`${stamp}__`));
        r.files.push(storedName);
        if (r.files.length >= r.MEQ) r.status = "Done";
        stampPicker(r);
        markDirty(r);
        await pushCloudProgress();
        showToast(`#${idx + 1} tersimpan: ${storedName}`);
      }
      render();
    };
    
    window.deleteEventFile = async (slot, idx) => {
      const r = bySlot(slot); if (!r) return;
      const rawTime = (r.meqTimes[idx] || "").trim();
      if (!rawTime) return;

      const hhmmss = cleanHHMMSS(rawTime, r.timeCompact);
      const stamp = `${r.dateCompact}_${hhmmss}`;
      const existing = r.files.find(fn => fn.startsWith(`${stamp}__`));
      if (!existing) return;

      if (!confirm(`Hapus file "${existing}" dari dashboard dan Google Drive?`)) return;

      const key = `${slot}__#${idx}`;
      uploadingKeys.add(key);
      render();

      const ok = await deleteFileFromDrive(slot, stamp, existing);
      uploadingKeys.delete(key);

      if (ok) {
        r.files = r.files.filter(name => !name.startsWith(`${stamp}__`));
        if (r.files.length === 0 && r.status === "Done") {
          r.status = r.Total_Event <= 0 ? "Skip" : "In Progress";
        }
        markDirty(r);
        await pushCloudProgress();
        showToast(`#${idx + 1} dihapus`);
      }
      render();
    };
    
    window.removeFile = async (slot, idx) => {
      const r = bySlot(slot); if (!r) return;
      const targetName = r.files[idx];
      if (!targetName) return;

      if (!confirm(`Hapus file "${targetName}" dari dashboard dan Google Drive?`)) return;

      const stamp = targetName.includes("__") ? targetName.split("__")[0] : "";
      const ok = await deleteFileFromDrive(r.slot, stamp, targetName);

      if (ok) {
        r.files.splice(idx, 1);
        if (r.files.length === 0 && r.status === "Done") {
          r.status = r.Total_Event <= 0 ? "Skip" : "In Progress";
        }
        markDirty(r);
        await pushCloudProgress();
        render();
        showToast(`File "${targetName}" dihapus dari Drive`);
      } else {
        alert("Gagal menghapus file di Google Drive. Pastikan Code.gs sudah ter-deploy ulang (New version).");
      }
    };

    importJsonBtn.onclick = () => importJsonInput.click();
    importJsonInput.onchange = e => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const data = JSON.parse(reader.result);
          const list = Array.isArray(data.records) ? data.records : [];
          let updated = 0;
          for (const item of list) {
            const r = bySlot(item.slot);
            if (!r) continue;
            Object.assign(r, item, { userEdited: true, edited: true, updatedAt: new Date().toISOString() });
            dirtySlots.add(r.slot);
            updated++;
          }
          if (data.driveRestrictedUrl) {
            driveUrl.value = data.driveRestrictedUrl;
            localStorage.setItem(KEY_DRIVE, data.driveRestrictedUrl);
          }
          saveDirty(); persist(); scheduleCloudPush(); render();
          showToast(`Import berhasil: ${updated} slot diperbarui`);
        } catch { alert("Format JSON tidak valid."); }
      };
      reader.readAsText(file);
      e.target.value = "";
    };

    syncCloudBtn.onclick = async () => {
      await pushCloudProgress();
      await pullCloudProgress(false);
    };

    exportProgressBtn.onclick = () => {
      const payload = {
        project: "KMJ-monitoring",
        driveRestrictedUrl: (driveUrl.value || DEFAULT_DRIVE_URL).trim(),
        exportedAt: new Date().toISOString(),
        records: records.filter(r => r.userEdited || r.files.length > 0 || (r.Total_Event > 0 && r.status !== "In Progress")),
      };
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
      a.download = "kmj_monitoring_pick_progress.json";
      a.click();
    };

    exportCatalogBtn.onclick = () => {
      const header = ["Slot","MEQ","Local","Regional","Teleseismik","Total_Event","MEQ_Times","Pick_Status","Picker","Uploaded_Files","FP_PNG_Count","User_Edited"];
      const lines = [header.join(",")];
      for (const r of records) {
        const row = [
          r.slot, r.MEQ, r.Local, r.Regional, r.Teleseismik, r.Total_Event,
          r.meqTimes.join(";"), r.status, r.picker, r.files.join(";"), matchFpImages(r).length, r.userEdited ? 1 : 0
        ].map(v => `"${String(v ?? "").replace(/"/g, '""')}"`);
        lines.push(row.join(","));
      }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" }));
      a.download = "Event_Classification_updated.csv";
      a.click();
    };

    clearDateTimeBtn.onclick = () => {
      dateFilter.value = "";
      timeSlotFilter.value = "";
      currentPage = 1;
      render();
    };

    prevPage.onclick = () => { if (currentPage > 1) { currentPage--; render(); } };
    nextPage.onclick = () => { currentPage++; render(); };
    [slotScope, prioFilter, statusFilter, dateFilter, timeSlotFilter].forEach(el => {
      el.onchange = () => { currentPage = 1; render(); };
    });
    searchInput.oninput = () => { currentPage = 1; render(); };

    window.switchTab = (name) => {
      const isRecap = name === "recap";
      tabBtnMonitoring.classList.toggle("active", !isRecap);
      tabBtnRecap.classList.toggle("active", isRecap);
      paneMonitoring.classList.toggle("active", !isRecap);
      paneRecap.classList.toggle("active", isRecap);
      if (isRecap) renderRecapCharts();
    };

    function renderRecapCharts() {
      if (typeof Chart === "undefined") return;

      const statusCounts = { "Done": 0, "In Progress": 0, "Skip": 0, "Pending": 0 };
      records.forEach(r => {
        statusCounts[r.status] = (statusCounts[r.status] || 0) + 1;
      });

      if (chartStatusInst) chartStatusInst.destroy();
      chartStatusInst = new Chart(document.getElementById("chartStatus"), {
        type: "doughnut",
        data: {
          labels: Object.keys(statusCounts),
          datasets: [{
            data: Object.values(statusCounts),
            backgroundColor: ["#22c55e", "#f59e0b", "#94a3b8", "#cbd5e1"],
          }]
        },
        options: { responsive: true, maintainAspectRatio: false }
      });

      const byDate = new Map();
      records.forEach(r => {
        if (r.MEQ <= 0) return;
        if (!byDate.has(r.date)) byDate.set(r.date, { total: 0, done: 0 });
        const d = byDate.get(r.date);
        d.total += r.MEQ;
        const uploadedCount = Math.min(r.MEQ, (r.files || []).length);
        d.done += uploadedCount;
      });

      const dates = [...byDate.keys()].sort();
      const doneArr = dates.map(dt => byDate.get(dt).done);
      const leftArr = dates.map(dt => Math.max(0, byDate.get(dt).total - byDate.get(dt).done));

      if (chartDailyInst) chartDailyInst.destroy();
      chartDailyInst = new Chart(document.getElementById("chartDaily"), {
        type: "bar",
        data: {
          labels: dates,
          datasets: [
            { label: "Done (Uploaded)", data: doneArr, backgroundColor: "#22c55e" },
            { label: "In Progress", data: leftArr, backgroundColor: "#f59e0b" }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } }
        }
      });

      const byPicker = new Map();
      records.forEach(r => {
        const p = r.picker || "(Belum dipilih)";
        if (r.Total_Event <= 0) return;
        if (!byPicker.has(p)) byPicker.set(p, { done: 0, prog: 0 });
        const entry = byPicker.get(p);
        if (r.status === "Done") entry.done++;
        else if (r.status === "In Progress") entry.prog++;
      });

      const pickers = [...byPicker.keys()];
      if (chartPickerInst) chartPickerInst.destroy();
      chartPickerInst = new Chart(document.getElementById("chartPicker"), {
        type: "bar",
        data: {
          labels: pickers,
          datasets: [
            { label: "Slot Done", data: pickers.map(p => byPicker.get(p).done), backgroundColor: "#2563eb" },
            { label: "Slot In Progress", data: pickers.map(p => byPicker.get(p).prog), backgroundColor: "#cbd5e1" }
          ]
        },
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } }
      });

      recapTbody.innerHTML = dates.map(dt => {
        const { total, done } = byDate.get(dt);
        const sisa = Math.max(0, total - done);
        const pct = total ? ((done / total) * 100).toFixed(1) : "0.0";
        return `<tr>
          <td><b>${dt}</b></td>
          <td>${total}</td>
          <td style="color:#166534;font-weight:700;">${done}</td>
          <td style="color:#92400e;">${sisa}</td>
          <td><b>${pct}%</b></td>
        </tr>`;
      }).join("") || `<tr><td colspan="5" class="muted">Belum ada data MEQ.</td></tr>`;
    }

    initAuthGate();
    render();
    pullCloudProgress(true);
  </script>
</body>
</html>
"""

html = (
    template_html
    .replace("__PICKER_OPTIONS__", picker_options_html)
    .replace("__FP_DIR__", FP_DIR)
    .replace("__CATALOG_JSON__", json.dumps(records, ensure_ascii=False))
    .replace("__FP_FALLBACK_JSON__", json.dumps(fp_files, ensure_ascii=False))
    .replace("__FP_DIR_JSON__", json.dumps(FP_DIR))
    .replace("__EXPECTED_HASH_JSON__", json.dumps(EXPECTED_HASH))
    .replace("__GAS_URL_JSON__", json.dumps(GAS_URL))
    .replace("__DEFAULT_DRIVE_URL_JSON__", json.dumps(DEFAULT_DRIVE_URL))
)

with open("index.html", "w", encoding="utf-8") as f:
    f.write(html)
print("Saved index.html (ready for GitHub Pages)")

