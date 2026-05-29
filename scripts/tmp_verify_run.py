import glob
import os
import sqlite3

from openpyxl import load_workbook


def main() -> None:
    con = sqlite3.connect("data/realty.db")
    cur = con.cursor()
    cur.execute("select count(*), count(distinct lot_code) from torgi_lots")
    total, uniq = cur.fetchone()
    cur.execute(
        "select count(*) from torgi_lots "
        "where city not in ('Москва','Санкт-Петербург') or city is null or trim(city)=''"
    )
    bad_city = cur.fetchone()[0]
    cur.execute("select count(*) from torgi_lots where address is null or trim(address)=''")
    empty_addr = cur.fetchone()[0]
    con.close()

    print(f"DB total={total} uniq={uniq} dups={total-uniq} bad_city={bad_city} empty_addr={empty_addr}")

    tx = sorted(glob.glob("reports/torgi_report_*.xlsx"))
    rx = sorted(glob.glob("reports/realty_report_*.xlsx"))
    print(f"TFILE {os.path.basename(tx[-1]) if tx else 'none'}")
    print(f"RFILE {os.path.basename(rx[-1]) if rx else 'none'}")

    if tx:
        wb = load_workbook(tx[-1])
        ws = wb.active
        hdr = [c.value for c in ws[1]]
        ai = hdr.index("Адрес") + 1
        ci = hdr.index("Город") + 1
        rows = ws.max_row - 1
        empty_addr_x = 0
        empty_city_x = 0
        for r in range(2, ws.max_row + 1):
            if not str(ws.cell(r, ai).value or "").strip():
                empty_addr_x += 1
            if not str(ws.cell(r, ci).value or "").strip():
                empty_city_x += 1
        print(f"TXLS rows={rows} empty_addr={empty_addr_x} empty_city={empty_city_x}")

    if rx:
        wb = load_workbook(rx[-1])
        ws = wb.active
        hdr = [c.value for c in ws[1]]
        ai = hdr.index("Адрес") + 1
        sample = str(ws.cell(2, ai).value or "")
        has_prefix = sample.startswith("Москва,") or sample.startswith("Санкт-Петербург,")
        print(f"RSAMPLE {sample[:120]}")
        print(f"RPREFIX {has_prefix}")


if __name__ == "__main__":
    main()

