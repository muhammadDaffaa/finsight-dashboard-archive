#!/usr/bin/env python3
"""
generate_asset_summary.py — Realtime Asset vs Liabilitas Summary

Generate JSON summary dari Vault Obsidian untuk visualisasi coder.
Setiap kali dijalankan, data di-read FRESH dari Vault.

Usage:
  python3 generate_asset_summary.py              # Output JSON ke stdout
  python3 generate_asset_summary.py --save       # Save ke insights/asset-liability-realtime.json
  python3 generate_asset_summary.py --save --md  # Save JSON + MD summary

Exit 0: success
Exit 1: error
"""
import json
import sys
import os
import re
from datetime import datetime, date
from pathlib import Path

VAULT = Path(os.environ.get("FINSIGHT_VAULT_PATH", "/home/raspi/Documents/Obsidian/Finsight")).expanduser()
OUTPUT_DIR = VAULT / "insights"

# Mapping bulan Indonesia -> nomor (untuk parsing tanggal periode)
INDO_MONTHS = {
    "januari": 1, "februari": 2, "maret": 3, "april": 4,
    "mei": 5, "juni": 6, "juli": 7, "agustus": 8,
    "september": 9, "oktober": 10, "november": 11, "desember": 12,
}

PERIODE_START_DAY = 25  # periode budget: 25 bulan_ini – 24 bulan_depan

def get_active_period(today: date) -> tuple[date, date, str]:
    """
    Tentukan periode budget aktif berdasarkan aturan 25th-day (sama seperti daily_pulse.py).
    Returns: (period_start, period_end, period_key)
    period_key format: "YYYY-MM"
    """
    day, month, year = today.day, today.month, today.year
    if day >= PERIODE_START_DAY:
        p_start = date(year, month, PERIODE_START_DAY)
        em, ey = (month + 1, year) if month < 12 else (1, year + 1)
        p_end = date(ey, em, 24)
        period_key = f"{year}-{month:02d}"
    else:
        pm, py = (month - 1, year) if month > 1 else (12, year - 1)
        p_start = date(py, pm, PERIODE_START_DAY)
        p_end = date(year, month, 24)
        period_key = f"{py}-{pm:02d}"
    return p_start, p_end, period_key


def parse_indo_date(s: str) -> date | None:
    """Parse '25 Oktober 2026' -> date(2026,10,25). Returns None on failure."""
    m = re.match(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})', s.strip(), re.IGNORECASE)
    if not m:
        return None
    day = int(m.group(1))
    month_name = m.group(2).lower()
    year = int(m.group(3))
    if month_name not in INDO_MONTHS:
        return None
    month = INDO_MONTHS[month_name]
    try:
        return date(year, month, day)
    except ValueError:
        return None

def detect_budget_period(budget_periods_dir: Path, today: date, warnings: list) -> tuple[str | None, str | None, str | None]:
    """
    Pilih file budget periode yang AKTIF berdasarkan logika periode aktif (25th-day rule),
    bukan hanya rentang tanggal di header file.

    Returns: (budget_period_file, budget_content, budget_period_warning)
    - Hitung periode aktif menggunakan get_active_period() (sama seperti daily_pulse.py)
    - Cari file yang Periode Aktif-nya cocok dengan periode aktif yang dihitung
    - Jika tidak ditemukan, fallback ke periode terdekat di masa LALU (bukan depan)
    - Jika parsing gagal, isi warning (jangan fallback ke mtime).
    - TIDAK pernah memakai file periode DEPAN (template/proyeksi) untuk periode aktif.
    """
    budget_period_warning = None
    candidates = []  # list of (start_date, end_date, filename, content, period_key_from_header)

    if not budget_periods_dir.exists():
        budget_period_warning = f"Budget periods dir not found: {budget_periods_dir}"
        return None, None, budget_period_warning

    md_files = sorted(budget_periods_dir.glob("*.md"))
    if not md_files:
        budget_period_warning = "No budget period files (*.md) found in budgets/periods/"
        return None, None, budget_period_warning

    # Parse all period files
    for f in md_files:
        content = read_file(f)
        m = re.search(r'\*\*Periode Aktif:\*\*\s*(.+)', content)
        if not m:
            warnings.append(f"Budget period file {f.name}: 'Periode Aktif' header not found; skipped for period selection")
            continue
        header = m.group(1).strip()
        # header seperti: "25 Oktober 2026 – 24 November 2026"
        parts = re.split(r'\s*[–-]\s*', header, maxsplit=1)
        if len(parts) != 2:
            warnings.append(f"Budget period file {f.name}: could not split Periode Aktif into start/end; skipped")
            continue
        start_date = parse_indo_date(parts[0])
        end_date = parse_indo_date(parts[1])
        if start_date is None or end_date is None:
            warnings.append(f"Budget period file {f.name}: failed to parse date in '{header}'; skipped")
            continue
        # Extract period_key from start_date (YYYY-MM)
        period_key = f"{start_date.year}-{start_date.month:02d}"
        candidates.append((start_date, end_date, f.name, content, period_key))

    if not candidates:
        budget_period_warning = "No budget period files could be parsed (Periode Aktif header missing or invalid in all files)"
        return None, None, budget_period_warning

    # Calculate the ACTIVE period using 25th-day rule (same as daily_pulse.py)
    active_start, active_end, active_period_key = get_active_period(today)

    # 1. Cari file yang period_key-nya cocok dengan periode aktif
    for start_date, end_date, fname, content, period_key in candidates:
        if period_key == active_period_key:
            return fname, content, None

    # 2. Jika tidak ada file untuk periode aktif, cari periode terdekat di masa LALU
    # (bukan masa depan - periode depan belum dimulai, data di sana adalah template/proyeksi)
    past = [(s, e, fn, c, pk) for (s, e, fn, c, pk) in candidates if e < today]
    if past:
        # Pilih yang end_date paling dekat dengan today (periode lalu paling baru)
        past.sort(key=lambda x: x[1], reverse=True)
        s, e, fname, content, pk = past[0]
        warnings.append(f"Active period {active_period_key} not found in vault; using most recent past period {pk} ({s} – {e})")
        budget_period_warning = f"Using past period {pk} ({s} – {e}) — active period {active_period_key} file missing"
        return fname, content, budget_period_warning

    # 3. SEMUA periode di masa depan (edge case: vault baru, belum ada periode lalu)
    # JANGAN gunakan file periode depan — data di sana adalah template/proyeksi, bukan aktual.
    # Kembalikan error eksplisit agar caller bisa handle (mis. skip budget, tampilkan warning di UI).
    future = [(s, e, fn, c, pk) for (s, e, fn, c, pk) in candidates if s >= today]
    if future:
        future.sort(key=lambda x: x[0])
        s, e, fname, content, pk = future[0]
        budget_period_warning = (
            f"Active period {active_period_key} not found and NO past periods available. "
            f"Earliest future period is {pk} ({s} – {e}) but it contains TEMPLATE/PROJECTION data. "
            f"Budget data will be unavailable for active period."
        )
        warnings.append(budget_period_warning)
        return None, None, budget_period_warning

    # Fallback (should not reach here)
    candidates.sort(key=lambda x: x[1], reverse=True)
    s, e, fname, content, pk = candidates[0]
    budget_period_warning = f"Fallback to {fname} (period {pk}) — unexpected state"
    warnings.append(budget_period_warning)
    return fname, content, budget_period_warning

def read_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""

def parse_valuation(content: str, section: str) -> dict:
    """Parse valuation dari file markdown."""
    lines = content.split("\n")
    result = {}
    in_section = False
    for line in lines:
        if section in line:
            in_section = True
            continue
        if in_section and line.startswith("###"):
            break
        if in_section and "|" in line and "---" not in line and "Field" not in line and "Item" not in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 2:
                result[parts[0]] = parts[1]
    return result

def parse_liabilities(content: str) -> list:
    """Parse hutang dari hutang.md — hanya record_status=confirmed yang valid."""
    normalized_content = re.sub(r'\s+(?=##\s)', '\n', content)
    normalized_content = re.sub(r'\s+(?=###\s)', '\n', normalized_content)
    normalized_content = re.sub(r'\s+-\s+(?=\*\*[\w])', '\n- ', normalized_content)
    lines = normalized_content.split("\n")
    debts = []
    current = {}
    skip_subsection = False
    for line in lines:
        if line.startswith("## ") and "Record Lama" not in line:
            if current:
                debts.append(current)
            current = {"title": line.strip("# ").strip(), "record_status": "confirmed"}
            skip_subsection = False
        elif line.startswith("### ") and any(label in line.lower() for label in ("record lama", "riwayat pelunasan")):
            skip_subsection = True
        elif skip_subsection:
            continue
        elif current and ("**Jumlah" in line or "**Sisa Hutang" in line or "**Sisa Pokok" in line or "**Sisa:**" in line):
            amount_match = re.search(r'\*\*(?:Sisa Hutang|Sisa Pokok|Sisa|Jumlah):\*\*\s*(.+)', line)
            if amount_match:
                current["amount"] = amount_match.group(1).strip()
        elif current and "**Jatuh Tempo" in line:
            current["due"] = line.split("**Jatuh Tempo:**")[1].strip()
        elif current and "**Status" in line:
            current["status"] = line.split("**Status:**")[1].strip()
        elif current and "**Tanggal Hutang" in line:
            current["date"] = line.split("**Tanggal Hutang:**")[1].strip()
        elif current and "**Catatan" in line and "catatan" not in current:
            current["note"] = line.split("**Catatan:**")[1].strip()
        elif current and "**record_status" in line:
            current["record_status"] = line.split("**record_status:**")[1].strip()
    if current:
        debts.append(current)
    return debts

def parse_amount(s: str) -> float:
    """Parse 'Rp2.158.987' -> 2158987.0"""
    if not s:
        return 0.0
    s = s.replace("Rp", "").replace(".", "").replace(",", "").replace("**", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_liquid_accounts(savings: str, warnings: list) -> dict:
    """
    Parse liquid account balances from 'Saldo Akun' table in savings.md.
    Returns dict with: bca, gopay, jago_kantong_sewa, total_dana_cair, all_accounts
    Parses ALL account rows in the table (not hardcoded) and verifies against the Total label.
    """
    result = {
        "bca": 0.0,
        "gopay": 0.0,
        "jago_kantong_sewa": 0.0,
        "total_dana_cair": 0.0,
        "all_accounts": {}  # account_name -> amount for verification
    }
    
    # Find the Saldo Akun table
    lines = savings.split("\n")
    in_table = False
    for line in lines:
        if "Saldo Akun" in line:
            in_table = True
            continue
        if in_table and line.startswith("|") and "---" not in line and "Akun" not in line and "Total" not in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 2:
                account = parts[0]
                amount_str = parts[1]
                amt = parse_amount(amount_str)
                if amt > 0:
                    result["all_accounts"][account] = amt
                    # Keep backward-compatible fields for known accounts
                    if "BCA" in account and "Jago" not in account:
                        result["bca"] = amt
                    elif "GoPay" in account:
                        result["gopay"] = amt
                    elif "Kantong Sewa" in account:
                        result["jago_kantong_sewa"] = amt
        if in_table and ("| Total" in line or "**Total dana cair**" in line) and "dana cair" in line.lower():
            # Parse the total row as verification
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 2:
                result["total_dana_cair"] = parse_amount(parts[1])
            break
        # Jangan berhenti di baris kosong tepat setelah header — tabel baru
        # dimulai 1 baris di bawahnya. Berhenti hanya di konten non-tabel nyata.
        if in_table and not line.startswith("|") and line.strip():
            break
    
    # Verify total matches sum of ALL parsed accounts
    calculated_total = sum(result["all_accounts"].values())
    if result["total_dana_cair"] > 0 and abs(result["total_dana_cair"] - calculated_total) > 1:
        warnings.append(
            f"Liquid accounts total mismatch: table total={result['total_dana_cair']:,.0f}, "
            f"sum of {len(result['all_accounts'])} parsed accounts={calculated_total:,.0f}. "
            f"Accounts: {result['all_accounts']}"
        )
        result["total_dana_cair"] = calculated_total
    elif result["total_dana_cair"] == 0:
        result["total_dana_cair"] = calculated_total
        warnings.append(
            f"Liquid accounts: 'Total dana cair' label not found or zero; "
            f"using calculated sum of {len(result['all_accounts'])} accounts={calculated_total:,.0f}"
        )
    
    return result

def _extract_snapshot_date(source_field: str) -> str | None:
    """
    Extract snapshot date from a 'Sumber Harga' cell like:
    'Lotus Archi (snapshot 2026-10-17)' or 'ANTAM (snapshot 2026-10-17)'
    Returns 'YYYY-MM-DD' string or None.
    """
    m = re.search(r'snapshot\s*(\d{4}-\d{2}-\d{2})', source_field, re.IGNORECASE)
    if m:
        return m.group(1)
    return None

def _parse_qty_grams(savings: str, item_name: str) -> int:
    """
    Parse qty_grams from savings.md table row for a given item.
    Format: | <item_name> | <N> gr | ...
    Returns 0 if not found.
    """
    m = re.search(rf'{re.escape(item_name)}\s*\|\s*(\d+)\s*gr', savings)
    if m:
        return int(m.group(1))
    return 0

def extract_cc_amount(hutang_content: str) -> float:
    """Extract CC Payment amount dari record confirmed terbaru (supersedes lama)."""
    # Cari section CC Payment
    cc_match = re.search(r'## 5\. Kartu Kredit.*?(?=\n## |\Z)', hutang_content, re.DOTALL)
    if not cc_match:
        return 0.0
    cc_section = cc_match.group()
    # Cari record confirmed
    confirmed = re.search(r'\*\*Jumlah:\*\*\s*(Rp[\d\.]+).*?record_status:\*\*\s*confirmed', cc_section, re.DOTALL)
    if confirmed:
        return parse_amount(confirmed.group(1))
    # Fallback: ambil jumlah pertama yang bukan corrected
    all_amounts = re.findall(r'\*\*Jumlah:\*\*\s*(Rp[\d\.]+)', cc_section)
    corrected = re.findall(r'\*\*Jumlah:\*\*\s*(Rp[\d\.]+).*?corrected', cc_section, re.DOTALL)
    for amt in all_amounts:
        if amt not in corrected:
            return parse_amount(amt)
    return 0.0

def _parse_liability_amount(debts_raw: list, title_keyword: str, warnings: list, field_name: str, amount_key: str = "**Jumlah:") -> float | None:
    """Extract a liability amount by title keyword from parsed debts. Returns None if not found (no hardcoded fallback).
    Skips debts with status containing 'Lunas' (paid) or amount = 0.
    """
    for d in debts_raw:
        if title_keyword in d.get("title", ""):
            # Skip paid debts (status contains 'Lunas')
            status = d.get("status", "")
            if status and "Lunas" in status:
                warnings.append(f"Liability '{title_keyword}' has status '{status}' (Lunas); excluded from total")
                return None
            amt_str = d.get("amount")
            if amt_str:
                amt = parse_amount(amt_str)
                # Skip zero-amount debts
                if amt == 0:
                    warnings.append(f"Liability '{title_keyword}' amount is 0; excluded from total")
                    return None
                return amt
            else:
                warnings.append(f"Liability '{title_keyword}' found but amount is empty; field: {field_name}")
                return None
    warnings.append(f"Liability '{title_keyword}' not found in parsed debts; field: {field_name}")
    return None

def _parse_liability_field(content: str, title_keyword: str, warnings: list, field_name: str, field_label: str) -> float | None:
    """Parse a specific field (e.g. 'Jumlah Per Bulan') from hutang.md section matching title keyword. No hardcoded fallback."""
    import re
    # Cari section header (## N. <title_keyword>)
    section = re.search(rf'##\s*\d+\.\s*{re.escape(title_keyword)}.*?(?=\n## |\Z)', content, re.DOTALL)
    if not section:
        warnings.append(f"Liability section '{title_keyword}' not found in hutang.md; field: {field_name}")
        return None
    m = re.search(rf'\*\*{re.escape(field_label)}:\*\*\s*(Rp[\d\.,]+)', section.group())
    if m:
        return parse_amount(m.group(1))
    warnings.append(f"Field '{field_label}' not found in section '{title_keyword}'; field: {field_name}")
    return None

def parse_budget(content: str) -> dict:
    """Parse budget aktif — hanya baris pos utama (kolom pertama = nomor pos, dinamis)."""
    lines = content.split("\n")
    budget = {}
    in_table = False
    for line in lines:
        if "Alokasi vs Realisasi" in line:
            in_table = True
            continue
        if in_table and "---" in line:
            continue
        if in_table and line.startswith("##"):
            break
        if in_table and "|" in line and "---" not in line and "No" not in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            # Hanya baris pos utama: kolom pertama = nomor pos (digit) DAN kategori non-empty.
            # JANGAN hardcode batas nomor pos — jumlah pos bisa bertambah (mis. pos 13 Debt Settlement).
            if (len(parts) >= 6 and parts[0].isdigit()
                    and parts[2] and parts[2] not in ("Kategori", "category")):
                budget[parts[1]] = {
                    "category": parts[2],
                    "allocated": parse_amount(parts[3]),
                    "realized": parse_amount(parts[4]),
                    "remaining": parse_amount(parts[5]),
                }
    return budget

def parse_planned_expenses(content: str) -> list:
    """Parse planned expenses dari budget periode."""
    lines = content.split("\n")
    expenses = []
    in_table = False
    for line in lines:
        if "Planned Expenses" in line and "---" not in line:
            in_table = True
            continue
        if in_table and "---" in line:
            continue
        if in_table and line.startswith("##"):
            break
        if in_table and "|" in line and "---" not in line and "Item" not in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if len(parts) >= 7 and parts[0] != "Item":
                expenses.append({
                    "item": parts[0],
                    "category": parts[1],
                    "amount": parse_amount(parts[2]),
                    "due": parts[3],
                    "period": parts[4],
                    "source": parts[5],
                    "status": parts[6],
                })
    return expenses

def get_latest_insight_date() -> str:
    """Cari insight aset/liabilitas terbaru."""
    files = sorted(OUTPUT_DIR.glob("*asset-liability*.md"), reverse=True)
    if files:
        return files[0].stem
    return ""

def _fmt_mtime(path: Path) -> str | None:
    """Format file mtime as 'YYYY-MM-DD HH:MM', or None if file doesn't exist."""
    try:
        ts = os.path.getmtime(path)
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return None


def main():
    today = date.today().isoformat()
    
    # --- ASET ---
    parse_warnings = []
    savings = read_file(VAULT / "assets" / "savings.md")
    
    # Parse liquid accounts from Saldo Akun table (BCA, GoPay, Jago Kantong Sewa)
    liquid_accounts = parse_liquid_accounts(savings, parse_warnings)
    bca = liquid_accounts["bca"]
    gopay = liquid_accounts["gopay"]
    jago_kantong_sewa = liquid_accounts["jago_kantong_sewa"]
    total_dana_cair = liquid_accounts["total_dana_cair"]
    
    # Emergency Fund — parse from savings.md (bukan hardcoded)
    ef_amount = 0.0
    ef_match = re.search(r'Emergency Fund.*?\*\*Kondisi aktual:\*\*\s*(Rp[\d\.,]+)', savings, re.DOTALL)
    ef_amount = parse_amount(ef_match.group(1)) if ef_match else 0.0
    
    # Emas Arci — parse qty_grams, sell/buyback price, & source_date dari savings.md
    emas_jual = 0.0
    emas_buyback = 0.0
    emas_qty_grams = _parse_qty_grams(savings, "Emas Arci")
    emas_source_date = None
    emas_match = re.search(r'Emas Arci\s*\|\s*(\d+)\s*gr\s*\|\s*\*{0,2}(Rp[\d\.]+)\*{0,2}\s*\|\s*(Rp[\d\.]+)\s*\|(.+?)\|', savings, re.DOTALL)
    if emas_match:
        emas_qty_grams = int(emas_match.group(1))
        emas_jual = parse_amount(emas_match.group(2))
        emas_buyback = parse_amount(emas_match.group(3))
        emas_source_date = _extract_snapshot_date(emas_match.group(4))
    
    # Silverium — parse qty_grams dari savings.md
    silverium_valued = "⚠️" not in savings.split("Silverium")[1].split("\n")[0] if "Silverium" in savings else False
    silverium_qty_grams = _parse_qty_grams(savings, "Silverium")
    
    # Aset Istri — Emas Antam
    emas_istri_jual = 0.0
    emas_istri_buyback = 0.0
    emas_istri_qty_grams = _parse_qty_grams(savings, "Emas Antam")
    emas_istri_source_date = None
    istri_match = re.search(r'Emas Antam\s\|\s*(\d+)\s*gr\s\|\s*(Rp[\d\.]+)\s\|\s*(Rp[\d\.]+)\s\|(.+?)\|', savings, re.DOTALL)
    if istri_match:
        emas_istri_qty_grams = int(istri_match.group(1))
        emas_istri_jual = parse_amount(istri_match.group(2))
        emas_istri_buyback = parse_amount(istri_match.group(3))
        emas_istri_source_date = _extract_snapshot_date(istri_match.group(4))
    
    # US Stocks — parse amount: dari file (bukan hardcoded)
    us_stocks_usd = 0.0
    us_stocks_file = read_file(VAULT / "assets" / "investment" / "us" / "us-stocks.md")
    us_match = re.search(r'amount:\s*([\d\.]+)\s*\n\s*currency:\s*USD', us_stocks_file, re.DOTALL)
    if us_match:
        us_stocks_usd = float(us_match.group(1))
    
    # Indo Stocks — parse amount: dari file (bukan hardcoded)
    indo_stocks_idr = 0.0
    indo_file = read_file(VAULT / "assets" / "investment" / "id" / "indo-stocks.md")
    indo_match = re.search(r'amount:\s*([\d\.]+)', indo_file)
    if indo_match:
        indo_stocks_idr = float(indo_match.group(1))
    
    # --- LIABILITAS ---
    hutang_content = read_file(VAULT / "liabilities" / "hutang.md")
    debts_raw = parse_liabilities(hutang_content)
    
    # Parse amounts — no hardcoded fallback. None + warning if parse fails.
    pt_bont = _parse_liability_amount(debts_raw, "PT Bont", parse_warnings, "pt_bont")
    cc_payment = extract_cc_amount(hutang_content)  # regex-based, sudah benar
    ipl = _parse_liability_amount(debts_raw, "IPL", parse_warnings, "ipl_oktober")
    djendra = _parse_liability_amount(debts_raw, "Djendra", parse_warnings, "djendra")
    mobil_remaining = _parse_liability_amount(debts_raw, "Mobil", parse_warnings, "cicilan_mobil_remaining")
    mobil_monthly = _parse_liability_field(hutang_content, "Mobil", parse_warnings, "cicilan_mobil_monthly", "Jumlah Per Bulan")
    
    short_term = (pt_bont or 0) + cc_payment + (ipl or 0) + (djendra or 0)
    total_liab = short_term + (mobil_remaining or 0)
    
    # --- BUDGET ---
    # Deteksi file periode aktif berdasarkan rentang tanggal di header
    # '**Periode Aktif:**' (bukan mtime)
    budget_periods_dir = VAULT / "budgets" / "periods"
    budget_period_file, budget_content, budget_period_warning = detect_budget_period(
        budget_periods_dir, date.today(), parse_warnings
    )
    
    # Handle missing budget period file gracefully
    if budget_content:
        budget = parse_budget(budget_content)
        planned = parse_planned_expenses(budget_content)
    else:
        budget = {}
        planned = []
        if budget_period_warning:
            parse_warnings.append(f"budget: {budget_period_warning}")
    
    # Parse gaji dari file budget (bukan hardcoded)
    # HANYA ambil dari format "(aktual: Rp...)" di section "Ringkasan Keuangan".
    # JANGAN fallback ke template value (baris **Gaji:** pertama/terakhir tanpa "aktual").
    gaji = 0.0
    gaji_found = False

    if budget_content:
        # Cari di section "Ringkasan Keuangan" - format: "- **Gaji:** RpX (aktual: RpY)"
        ringkasan_match = re.search(
            r'## Ringkasan Keuangan.*?(?:- \*\*Gaji:\*\*\s*Rp[\d\.]+\s*\(aktual:\s*(Rp[\d\.]+)\))',
            budget_content, re.DOTALL
        )
        if ringkasan_match:
            gaji = parse_amount(ringkasan_match.group(1))
            gaji_found = True
        else:
            parse_warnings.append(
                "gaji: '(aktual: Rp...)' format not found in 'Ringkasan Keuangan' section; "
                "template value ignored. Add actual gaji in format: '- **Gaji:** RpX (aktual: RpY)'"
            )
    else:
        parse_warnings.append("gaji: budget_content is empty (no budget period file for active period)")

    # Total alokasi = expense saja (exclude SALARY/income)
    total_allocated = sum(v["allocated"] for k, v in budget.items() if k != "SALARY")
    total_planned = sum(e["amount"] for e in planned)
    sisa_alokasi = gaji - total_allocated if gaji_found else 0.0

    # --- RECEIVABLES ---
    receivables_content = read_file(VAULT / "receivables" / "receivables.md")
    has_receivables = "Tidak ada piutang" not in receivables_content
    
    # --- DATA FRESHNESS (from mtime file sumber) ---
    assets_mtime = _fmt_mtime(VAULT / "assets" / "savings.md")
    liabilities_mtime = _fmt_mtime(VAULT / "liabilities" / "hutang.md")
    budget_mtime = _fmt_mtime(VAULT / "budgets" / "periods" / budget_period_file) if budget_period_file else None
    
    # --- BUILD JSON ---
    # Liquid assets: EF + Dana Cair (BCA + GoPay + Kantong Sewa)
    total_liquid = ef_amount + total_dana_cair
    total_aset = total_liquid + emas_jual  # verified liquid + verified non-liquid (emas)
    total_aset_buyback = total_liquid + emas_buyback
    
    net_worth_sell = total_aset + emas_istri_jual - total_liab
    net_worth_buyback = total_aset_buyback + emas_istri_buyback - total_liab
    
    summary = {
        "generated_at": datetime.now().isoformat(),
        "generated_date": today,
        "source": "Vault Obsidian (realtime read)",
        "budget_period_file": budget_period_file,
        "budget_period_warning": budget_period_warning,
        "assets": {
            "liquid": {
                "emergency_fund": ef_amount,
                "dana_bebas": bca + gopay,      # BCA + GoPay (dana bebas)
                "kantong_sewa": jago_kantong_sewa,  # Jago Kantong Sewa Rumah
                "trading_fund": None,
                "total_liquid": total_liquid
            },
            "non_liquid": {
                "emas_arci_2gr": {
                    "qty_grams": emas_qty_grams,
                    "sell_price": emas_jual,
                    "buyback_price": emas_buyback,
                    "source_date": emas_source_date
                },
                "silverium_10gr": {
                    "qty_grams": silverium_qty_grams,
                    "sell_price": None,
                    "buyback_price": None,
                    "valued": silverium_valued
                },
                "us_stocks": {
                    "amount_usd": us_stocks_usd,
                    "tickers": ["NVDA", "SPCX"]
                },
                "indo_stocks": {
                    "amount_idr": indo_stocks_idr
                },
                "emas_antam_istri": {
                    "qty_grams": emas_istri_qty_grams,
                    "sell_price": emas_istri_jual,
                    "buyback_price": emas_istri_buyback,
                    "source_date": emas_istri_source_date,
                    "category": "aset_istri"
                }
            },
            "total_verified": total_aset + emas_istri_jual,
            "total_verified_buyback": total_aset_buyback + emas_istri_buyback
        },
        "liabilities": {
            "short_term": {
                "pt_bont": {"amount": pt_bont, "due_date": "2026-10-25"},
                "cc_payment": {"amount": cc_payment, "due_date": "2026-10-25"},
                "ipl_oktober": {"amount": ipl, "due_date": "2026-10-01", "status": "overdue"},
                "djendra": {"amount": djendra, "due_date": None},
                "total": short_term
            },
            "long_term": {
                "cicilan_mobil": {
                    "amount": mobil_remaining,
                    "monthly": mobil_monthly,
                    "end_date": "2029-10"
                },
                "total": mobil_remaining
            },
            "total": total_liab,
            "parse_warnings": parse_warnings if parse_warnings else None
        },
        "net_worth": {
            "sell_price": net_worth_sell,
            "buyback_price": net_worth_buyback
        },
        "ratios": {
            "asset_to_liability": round((total_aset + emas_istri_jual) / total_liab, 4) if total_liab > 0 else 0,
            "liquid_to_short_term": round(total_liquid / short_term, 4) if short_term > 0 else 0,
            "emergency_fund_to_target": round(ef_amount / 35000000, 6),
            "mobil_to_total": round((mobil_remaining or 0) / total_liab, 4) if total_liab > 0 else 0
        },
        "budget": {
            "gaji": gaji,
            "total_allocated": total_allocated,
            "sisa_alokasi": sisa_alokasi,
            "total_planned_expenses": total_planned,
            "gap": total_planned - sisa_alokasi
        },
        "planned_expenses": planned,
        "receivables": {
            "has_active": has_receivables
        },
        "data_freshness": {
            "assets_last_updated": assets_mtime,
            "liabilities_last_updated": liabilities_mtime,
            "budget_last_updated": budget_mtime,
            "note": "Data di-read FRESH dari Vault saat script dijalankan"
        }
    }
    
    # Output
    output_json = json.dumps(summary, indent=2, ensure_ascii=False)
    
    if "--save" in sys.argv:
        output_path = OUTPUT_DIR / "asset-liability-realtime.json"
        output_path.write_text(output_json, encoding="utf-8")
        print(f"✅ Saved to {output_path}")
        
        if "--md" in sys.argv:
            md_path = OUTPUT_DIR / "asset-liability-realtime.md"
            # Helper: hutang yang sudah Lunas di-parse sebagai None → tampil 'Lunas (—)',
            # bukan crash di format spec. Lihat parse_warnings di JSON.
            def _f(v):
                return "Lunas (—)" if v is None else f"Rp{v:,.0f}"
            md_content = f"""# Asset vs Liabilitas — Realtime Summary

**Generated:** {datetime.now().isoformat()}
**Source:** Vault Obsidian (realtime)

## Ringkasan

| Metric | Value |
|--------|-------|
| Total Aset | Rp{total_aset + emas_istri_jual:,.0f} |
| Total Liabilitas | Rp{total_liab:,.0f} |
| Net Worth | Rp{net_worth_sell:,.0f} |
| Aset/Liabilitas | {summary['ratios']['asset_to_liability']:.1%} |
| Sisa Alokasi | Rp{sisa_alokasi:,.0f} |
| Planned Expenses | Rp{total_planned:,.0f} |
| Gap | Rp{summary['budget']['gap']:,.0f} |

## Breakdown Liabilitas

| Item | Amount | Due |
|------|--------|-----|
| PT Bont | {_f(pt_bont)} | 25 Okt |
| CC Payment | {_f(cc_payment)} | 25 Okt |
| IPL | {_f(ipl)} | Overdue |
| Djendra | {_f(djendra)} | TBD |
| Mobil (sisa) | {_f(mobil_remaining)} | Okt 2029 |

## Breakdown Aset

| Item | Amount |
|------|--------|
| Emas Arci ({emas_qty_grams} gr) | Rp{emas_jual:,.0f} |
| Emas Antam (istri, {emas_istri_qty_grams} gr) | Rp{emas_istri_jual:,.0f} |
| Emergency Fund | Rp{ef_amount:,.0f} |
| US Stocks | ${us_stocks_usd} |

---

*Untuk data lengkap, lihat JSON: `insights/asset-liability-realtime.json`*
"""
            md_path.write_text(md_content, encoding="utf-8")
            print(f"✅ Saved to {md_path}")
    else:
        print(output_json)

if __name__ == "__main__":
    main()
