"""Standalone ledger CLI proposal; test only with paths redirected to /tmp."""
import csv
import datetime
import io
import os
import sys

BASE_DIR = "/home/raspi/Documents/Obsidian/Finsight"
ACC_PATH = os.path.join(BASE_DIR, "assets/master_accounts.csv")
LEDGER_PATH = os.path.join(BASE_DIR, "transactions/master_ledger.csv")
ALIASES = {
    "cash": "Kas_Fisik", "kas": "Kas_Fisik", "uang tunai": "Kas_Fisik",
    "jago emergency": "Jago_Emergency", "jago tracker": "Jago_Tracker",
    "cc bca": "CC_BCA_Terpakai", "jago sewa rumah": "Jago_Sewa",
}


def normalize(value):
    return " ".join(value.replace("_", " ").casefold().split())


def read_table(path):
    with open(path, "rb") as stream:
        raw = stream.read()
    lines = raw.decode("utf-8").splitlines(keepends=True)
    reader = csv.DictReader(lines, strict=True)
    fields = reader.fieldnames
    expected = ("Akun", "Saldo", "Terakhir_Update", "Keterangan") if path == ACC_PATH else (
        "Tanggal", "Keterangan", "Kategori", "Subkategori", "Akun", "Masuk", "Keluar")
    if fields != list(expected):
        raise ValueError("Header CSV tidak sesuai schema")
    previous, records = reader.line_num, []
    prefix = "".join(lines[:previous]).encode("utf-8")
    for number, row in enumerate(reader, 1):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV rusak pada baris data {number}; koreksi pemilik diperlukan")
        chunk = "".join(lines[previous:reader.line_num]).encode("utf-8")
        records.append((row, chunk))
        previous = reader.line_num
    if prefix + b"".join(chunk for _, chunk in records) != raw:
        raise ValueError("CSV memiliki baris kosong ambigu; tidak ditulis")
    return fields, prefix, records


def encode_row(row, fields, ending="\r\n"):
    stream = io.StringIO(newline="")
    csv.DictWriter(stream, fieldnames=fields, quoting=csv.QUOTE_MINIMAL,
                   lineterminator=ending).writerow(row)
    return stream.getvalue().encode("utf-8")


def save_table(path, table, rows):
    fields, prefix, records = table
    chunks = []
    for index, row in enumerate(rows):
        original, chunk = records[index]
        ending = "\r\n" if chunk.endswith(b"\r\n") else "\n"
        chunks.append(chunk if row == original else encode_row(row, fields, ending))
    with open(path, "wb") as stream:
        stream.write(prefix + b"".join(chunks))


def standarisasi_akun(value, records):
    registry = {normalize(row["Akun"]): row["Akun"] for row, _ in records}
    if len(registry) != len(records):
        raise ValueError("Normalisasi akun master ambigu; tidak ditulis")
    if normalize(value) == "unknown":
        return "Unknown"
    key = normalize(ALIASES.get(normalize(value), value))
    if key not in registry:
        raise ValueError("Akun tidak dikenal. Akun valid: " + ", ".join(registry.values()) + ", Unknown")
    return registry[key]


def change_balance(table, account, delta, day):
    rows = [dict(row) for row, _ in table[2]]
    for row in rows:
        if row["Akun"] == account:
            row["Saldo"] = str(int(row["Saldo"]) + delta)
            row["Terakhir_Update"] = day
    return rows


def rp(value):
    return f"Rp{abs(int(value)):,}".replace(",", ".")


def show_balance():
    for row, _ in read_table(ACC_PATH)[2]:
        print(f"{row['Akun']}: {rp(row['Saldo'])}")


def show_today():
    day = str(datetime.date.today())
    for index, (row, _) in enumerate(
        (item for item in read_table(LEDGER_PATH)[2] if item[0]["Tanggal"][:10] == day), 1
    ):
        print(f"{index}. {row['Keterangan']} | {row['Akun']}")


def add_transaction(tgl, deskripsi, nominal, akun_raw, kategori, tipe="expense"):
    datetime.date.fromisoformat(tgl)
    amount = int(nominal)
    if amount < 0 or tipe not in {"income", "expense"}:
        raise ValueError("Nominal harus nonnegatif; tipe harus income/expense")
    accounts, ledger = read_table(ACC_PATH), read_table(LEDGER_PATH)
    account = standarisasi_akun(akun_raw, accounts[2])
    incoming, outgoing = (amount, 0) if tipe == "income" else (0, amount)
    row = {"Tanggal": tgl, "Keterangan": deskripsi, "Kategori": kategori, "Subkategori": "-",
           "Akun": account, "Masuk": incoming, "Keluar": outgoing}
    if ledger[2] and not ledger[2][-1][1].endswith(b"\n"):
        raise ValueError("Ledger tanpa newline akhir; koreksi pemilik diperlukan")
    updated = change_balance(accounts, account, incoming - outgoing, tgl)
    payload = encode_row(row, ledger[0])
    if account != "Unknown":
        save_table(ACC_PATH, accounts, updated)
    with open(LEDGER_PATH, "ab") as stream:
        stream.write(payload)


def mutate_transaction(index_str, new_nominal=None):
    accounts, ledger = read_table(ACC_PATH), read_table(LEDGER_PATH)
    day = str(datetime.date.today())
    positions = [index for index, (row, _) in enumerate(ledger[2]) if row["Tanggal"][:10] == day]
    selection = int(index_str)
    if not 1 <= selection <= len(positions):
        raise ValueError("Nomor transaksi tidak ditemukan")
    position = positions[selection - 1]
    row = dict(ledger[2][position][0])
    account = standarisasi_akun(row["Akun"], accounts[2])
    incoming, outgoing = int(row["Masuk"]), int(row["Keluar"])
    if incoming < 0 or outgoing < 0 or bool(incoming) == bool(outgoing):
        raise ValueError("Arah transaksi ambigu; koreksi pemilik diperlukan")
    replacement = 0 if new_nominal is None else int(new_nominal)
    if replacement < 0:
        raise ValueError("Nominal harus nonnegatif")
    delta = (replacement - incoming) if incoming else (outgoing - replacement)
    row["Masuk"], row["Keluar"] = str(replacement if incoming else 0), str(replacement if outgoing else 0)
    chunks = [chunk for _, chunk in ledger[2]]
    ending = "\r\n" if chunks[position].endswith(b"\r\n") else "\n"
    chunks[position] = b"" if new_nominal is None else encode_row(row, ledger[0], ending)
    updated = change_balance(accounts, account, delta, day)
    if account != "Unknown":
        save_table(ACC_PATH, accounts, updated)
    with open(LEDGER_PATH, "wb") as stream:
        stream.write(ledger[1] + b"".join(chunks))


def delete_transaction(index_str):
    mutate_transaction(index_str)


def update_transaction(index_str, new_nominal):
    mutate_transaction(index_str, new_nominal)


if __name__ == "__main__":
    commands = {"show": show_balance, "today": show_today, "add": add_transaction,
                "delete": delete_transaction, "update": update_transaction}
    try:
        if len(sys.argv) < 2 or sys.argv[1] not in commands:
            raise ValueError("Command valid: show, today, add, delete, update")
        commands[sys.argv[1]](*sys.argv[2:])
    except (ValueError, TypeError, OSError, csv.Error) as error:
        print(f"GAGAL: {error}", file=sys.stderr)
        sys.exit(1)
