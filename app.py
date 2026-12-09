
import os
import re
import datetime as dt

import certifi
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, HTTPException

app = FastAPI(title="MATTRACK PT PAL API")

SHEET_NAMES = {
    "INS": "Laporan Harian Inspektur",
    "M02": "Laporan Harian Inspektur M02",
    "M30": "Laporan Harian Inspektur M30",
    "M03": "Laporan Harian Inspektur M03",
    "DOC": "Laporan Dokumen Harian",
    "DOC_ARCHIVE": "Laporan Dokumen Harian JANUARI ",
}

SHEET_ORDER = ["INS", "M02", "M30", "M03", "DOC", "DOC_ARCHIVE"]

FIELDS = [
    ("nomor", "No."),
    ("sumberSheet", "Sumber Sheet"),
    ("jenisLaporan", "Jenis Laporan"),
    ("tanggalUtama", "Tanggal Utama"),
    ("tanggalReport", "Tanggal Laporan"),
    ("tanggalDiterima", "Tanggal Diterima Dokumen"),
    ("tanggalDikerjakan", "Tanggal Dikerjakan"),
    ("kodeProyek", "NO PROYEK"),
    ("namaProyek", "NAMA PROYEK"),
    ("proyek", "Proyek"),
    ("po", "PO / PO IM4"),
    ("noSper", "NO SPER / NO PC"),
    ("deskripsi", "Deskripsi Material"),
    ("vendor", "Vendor"),
    ("status", "Status Barang"),
    ("pengiriman", "Pengiriman"),
    ("batasPengiriman", "Batas Pengiriman"),
    ("stampKam", "Tanggal Kedatangan Material"),
    ("lokasiGudang", "Lokasi Gudang"),
    ("mrrNo", "MRR - No"),
    ("inspector", "Inspector"),
    ("tanggalPengecekan", "Tanggal Pengecekan"),
    ("catatan", "Catatan"),
    ("buktiPenerimaan", "Bukti Penerimaan"),
]



def get_connection():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError(
            "DATABASE_URL belum tersedia di environment."
        )

    return psycopg.connect(
        dsn,
        sslmode="verify-full",
        sslrootcert=certifi.where(),
        row_factory=dict_row,
    )



def iso(value):
    if value is None:
        return ""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()[:10]
    return str(value).strip()


def get_records():
    sql = """
        SELECT
            record_id,
            sheet_code,
            source_row,
            record_type,
            source_no,
            report_date,
            received_date,
            worked_date,
            project_code,
            project_name,
            po_number,
            sper_number,
            material_description,
            vendor,
            goods_status,
            shipment_status,
            delivery_deadline,
            delivery_deadline_raw,
            arrival_stamp,
            warehouse_location,
            mrr_number,
            inspector_name,
            inspection_date,
            notes,
            evidence_reference,
            row_hash
        FROM pal_monitoring.material_record
        ORDER BY
            CASE sheet_code
                WHEN 'INS' THEN 1
                WHEN 'M02' THEN 2
                WHEN 'M30' THEN 3
                WHEN 'M03' THEN 4
                WHEN 'DOC' THEN 5
                WHEN 'DOC_ARCHIVE' THEN 6
                ELSE 7
            END,
            source_row
    """

    with get_connection() as conn:
        return conn.execute(sql).fetchall()


def convert_record(r):
    code = r["sheet_code"]
    is_inspector = r["record_type"] == "inspector"

    report_date = iso(r["report_date"])
    received_date = iso(r["received_date"])
    worked_date = iso(r["worked_date"])

    deadline = (
        iso(r["delivery_deadline"])
        or (r["delivery_deadline_raw"] or "")
    )

    values = {
        "nomor": str(r["source_no"] or r["source_row"]),
        "sumberSheet": SHEET_NAMES.get(code, code),
        "jenisLaporan": "Inspektur" if is_inspector else "Dokumen",
        "tanggalUtama": report_date if is_inspector else received_date,
        "tanggalReport": report_date,
        "tanggalDiterima": received_date,
        "tanggalDikerjakan": worked_date,
        "kodeProyek": r["project_code"] or "",
        "namaProyek": r["project_name"] or "",
        "proyek": r["project_name"] or r["project_code"] or "",
        "po": r["po_number"] or "",
        "noSper": r["sper_number"] or "",
        "deskripsi": r["material_description"] or "",
        "vendor": r["vendor"] or "",
        "status": r["goods_status"] or "",
        "pengiriman": r["shipment_status"] or "",
        "batasPengiriman": deadline,
        "stampKam": iso(r["arrival_stamp"]),
        "lokasiGudang": r["warehouse_location"] or "",
        "mrrNo": r["mrr_number"] or "",
        "inspector": r["inspector_name"] or "",
        "tanggalPengecekan": iso(r["inspection_date"]),
        "catatan": r["notes"] or "",
        "buktiPenerimaan": r["evidence_reference"] or "",
    }

    evidence = values["buktiPenerimaan"]

    return {
        "id": str(r["record_id"]),
        "sheetId": code,
        "sourceSheet": SHEET_NAMES.get(code, code),
        "sourceRow": r["source_row"],
        "sourceType": r["record_type"],
        "editToken": r["row_hash"] or "",
        "evidenceUrl": (
            evidence if re.match(r"^https?://\S+$", evidence)
            else ""
        ),
        "values": values,
    }


@app.get("/")
def home():
    return {
        "application": "MATTRACK PT PAL",
        "message": "Backend aktif.",
        "health": "/api/health",
        "dashboard": "/api/dashboard",
    }


@app.get("/api/health")
def health():
    try:
        with get_connection() as conn:
            database = conn.execute(
                "SELECT current_database() AS db"
            ).fetchone()["db"]

            total = conn.execute("""
                SELECT COUNT(*) AS total
                FROM pal_monitoring.material_record
            """).fetchone()["total"]

            grouped = conn.execute("""
                SELECT sheet_code, COUNT(*) AS total
                FROM pal_monitoring.material_record
                GROUP BY sheet_code
            """).fetchall()

        counts = {
            row["sheet_code"]: row["total"]
            for row in grouped
        }

        return {
            "status": "connected",
            "database": database,
            "total_records": total,
            "per_sheet": {
                code: counts.get(code, 0)
                for code in SHEET_ORDER
            },
        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/dashboard")
def dashboard():
    try:
        rows = get_records()
        records = [convert_record(r) for r in rows]

        counts = {
            code: sum(
                1 for r in records
                if r["sheetId"] == code
            )
            for code in SHEET_ORDER
        }

        projects = sorted({
            r["values"]["proyek"]
            for r in records
            if r["values"]["proyek"]
        })

        statuses = sorted({
            r["values"]["status"]
            for r in records
            if r["values"]["status"]
        })

        source_counts = [
            {
                "key": code,
                "name": SHEET_NAMES[code],
                "count": counts[code],
                "missing": counts[code] == 0,
            }
            for code in SHEET_ORDER
        ]

        return {
            "records": records,
            "fields": [
                {
                    "key": key,
                    "label": label,
                    "type": "text",
                    "required": False,
                }
                for key, label in FIELDS
            ],
            "projects": projects,
            "statuses": statuses,
            "sheetNames": [
                SHEET_NAMES[c]
                for c in SHEET_ORDER
                if counts[c] > 0
            ],
            "sourceCounts": source_counts,
            "missingSheets": [
                SHEET_NAMES[c]
                for c in SHEET_ORDER
                if counts[c] == 0
            ],
            "initialized": False,
            "readOnly": True,
            "updatedAt": dt.datetime.now(
                dt.timezone(dt.timedelta(hours=7))
            ).strftime("%d/%m/%Y %H:%M:%S"),
        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
