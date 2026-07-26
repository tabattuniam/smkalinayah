"""SMK Alinayah — Sistem Absensi Guru & Portal Sekolah."""
from __future__ import annotations

import base64
import io
import json
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import qrcode
import requests
from fastapi import FastAPI, Request, Form, Cookie, Response, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from storage import Storage

# ── Config ─────────────────────────────────────────────────────────────────────

DB_PATH  = str(Path(__file__).parent / "data" / "smkalinayah.db")
CFG_PATH = Path(__file__).parent / "data" / "config.json"

db = Storage(DB_PATH)

def _load_cfg() -> dict:
    if CFG_PATH.exists():
        return json.loads(CFG_PATH.read_text())
    return {}

def _save_cfg(cfg: dict):
    CFG_PATH.parent.mkdir(exist_ok=True)
    CFG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))

# ── WA helper ──────────────────────────────────────────────────────────────────

def _normalize_wa(nomor: str) -> str:
    n = "".join(c for c in nomor if c.isdigit())
    if n.startswith("0"):
        n = "62" + n[1:]
    return n

def send_wa(nomor: str, pesan: str) -> tuple[bool, str]:
    cfg = _load_cfg()
    wa_url   = cfg.get("wa_url", "")
    wa_token = cfg.get("wa_token", "")
    if not wa_url or not wa_token:
        return False, "WA belum dikonfigurasi"
    if not nomor:
        return False, "Nomor kosong"
    try:
        r = requests.post(
            f"{wa_url}/chat/send/text",
            json={"phone": _normalize_wa(nomor), "body": pesan},
            headers={"Token": wa_token},
            timeout=8,
        )
        data = r.json()
        if data.get("success") or data.get("code") == 200:
            return True, ""
        return False, data.get("message", str(data))
    except Exception as e:
        return False, str(e)

# ── App ────────────────────────────────────────────────────────────────────────

class NeedLogin(Exception):
    pass

UPLOADS_DIR = Path(__file__).parent / "data" / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="SMK Al-Inayah")
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
tpl = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

@app.exception_handler(NeedLogin)
async def need_login_handler(request: Request, exc: NeedLogin):
    return RedirectResponse("/login", status_code=302)

SCHOOL = {
    "nama": "SMK Al-Inayah",
    "tagline": "Unggul dalam Ilmu, Mulia dalam Akhlak",
    "visi": "Menjadi sekolah menengah kejuruan unggul menghasilkan SDM terampil, berkarakter, siap bersaing di dunia kerja",
    "misi": [
        "Pendidikan berbasis ilmu pengetahuan, teknologi, keimanan dan ketaqwaan",
        "Menghasilkan tamatan berkualitas sesuai kebutuhan pasar kerja",
        "Menanamkan jiwa wirausaha untuk kemandirian",
        "Meningkatkan kesejahteraan personal dan lingkungan yang tertib",
        "Mencegah kerusakan dan melestarikan fungsi lingkungan",
    ],
    "alamat": "Jl. Lesmana, Desa Perintis Jaya, Kec. Rimbo Bujang, Kab. Tebo, Jambi 37553",
    "telepon": "085788120417",
    "email": "smkalinayah@gmail.com",
    "wa": "6285788120417",
    "tahun_berdiri": "2019",
    "stats": {
        "siswa": "1.100+",
        "guru": "90+",
        "alumni": "1.000+",
        "ustadz": "50+",
    },
    "jurusan": [
        {"nama": "Teknik Sepeda Motor",   "singkat": "TSM", "logo": "/static/img/tsm.png",
         "desc": "Menguasai teknologi otomotif sepeda motor modern."},
        {"nama": "Desain Komunikasi Visual", "singkat": "DKV", "logo": "/static/img/dkv.png",
         "desc": "Mengembangkan kreativitas di bidang desain grafis dan videografi."},
        {"nama": "Akuntansi & Keuangan", "singkat": "AK",  "logo": "/static/img/ak.png",
         "desc": "Mempersiapkan ahli keuangan yang kompeten."},
        {"nama": "Bisnis & Pemasaran",   "singkat": "BDP", "logo": "/static/img/pemasaran.png",
         "desc": "Mengembangkan jiwa wirausaha dan kemampuan pemasaran digital."},
    ],
    "fasilitas": [
        {"nama": "Perpustakaan Digital", "icon": "📚"},
        {"nama": "Bengkel Sepeda Motor", "icon": "🔧"},
        {"nama": "Studio DKV",           "icon": "🎨"},
        {"nama": "Lab Akuntansi",        "icon": "💻"},
        {"nama": "Lapangan Olahraga",    "icon": "⚽"},
        {"nama": "Musholla",             "icon": "🕌"},
        {"nama": "Aula Serbaguna",       "icon": "🏛️"},
        {"nama": "Kantin Sekolah",       "icon": "🍽️"},
    ],
}

SESSIONS: dict[str, dict] = {}

STATUS_LABEL = {
    "hadir":    ("🟢", "Hadir",     "bg-green-100 text-green-800"),
    "izin":     ("🟡", "Izin",      "bg-yellow-100 text-yellow-800"),
    "sakit":    ("🔵", "Sakit",     "bg-blue-100 text-blue-800"),
    "alpha":    ("🔴", "Alpha",     "bg-red-100 text-red-800"),
    "terlambat":("🟠", "Terlambat", "bg-orange-100 text-orange-800"),
}

def require_login(request: Request) -> dict:
    token = request.cookies.get("session")
    user = SESSIONS.get(token or "")
    if not user:
        raise NeedLogin()
    return user

def _ctx(request: Request, **kw) -> dict:
    now = datetime.now()
    return {"request": request, "now": now, "school": SCHOOL, "status_label": STATUS_LABEL, **kw}

# ── Landing ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    return tpl.TemplateResponse(request=request, name="landing.html", context=_ctx(request))

# ── Auth ───────────────────────────────────────────────────────────────────────

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, err: str = ""):
    return tpl.TemplateResponse(request=request, name="login.html", context=_ctx(request, err=err))

@app.post("/login")
async def login_post(request: Request, username: str = Form(...), password: str = Form(...)):
    user = db.login(username, password)
    if not user:
        return RedirectResponse("/login?err=Username+atau+password+salah", status_code=302)
    token = secrets.token_hex(24)
    SESSIONS[token] = user
    resp = RedirectResponse("/dashboard", status_code=302)
    resp.set_cookie("session", token, httponly=True, max_age=86400 * 7)
    return resp

@app.get("/logout")
async def logout(request: Request):
    token = request.cookies.get("session")
    SESSIONS.pop(token or "", None)
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie("session")
    return resp

# ── Dashboard ──────────────────────────────────────────────────────────────────

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, tanggal: str = ""):
    user = require_login(request)
    now = datetime.now()
    if not tanggal:
        tanggal = now.strftime("%Y-%m-%d")
    stats         = db.get_dashboard_stats(tanggal)
    absensi_list  = db.list_absensi(tanggal)
    jurusan_list  = db.list_jurusan()
    jadwal_hari   = db.get_dashboard_jadwal(tanggal)
    return tpl.TemplateResponse(request=request, name="dashboard.html", context=_ctx(
        request, user=user, stats=stats, absensi_list=absensi_list,
        jurusan_list=jurusan_list, tanggal=tanggal, jadwal_hari=jadwal_hari
    ))

# ── Absensi (admin) ────────────────────────────────────────────────────────────

@app.get("/absensi", response_class=HTMLResponse)
async def absensi_page(request: Request, tanggal: str = ""):
    user = require_login(request)
    now = datetime.now()
    if not tanggal:
        tanggal = now.strftime("%Y-%m-%d")
    absensi_list = db.list_absensi(tanggal)
    guru_list    = db.list_guru()
    return tpl.TemplateResponse(request=request, name="absensi.html", context=_ctx(
        request, user=user, absensi_list=absensi_list,
        guru_list=guru_list, tanggal=tanggal
    ))

@app.post("/absensi/tambah")
async def absensi_tambah(request: Request,
    guru_id: int = Form(...), tanggal: str = Form(...),
    jam_masuk: str = Form(""), jam_keluar: str = Form(""),
    status: str = Form(...), keterangan: str = Form("")):
    require_login(request)
    db.save_absensi(guru_id, tanggal, jam_masuk, jam_keluar, status, keterangan)
    return RedirectResponse(f"/absensi?tanggal={tanggal}", status_code=302)

@app.post("/absensi/{aid}/hapus")
async def absensi_hapus(request: Request, aid: int):
    require_login(request)
    db.delete_absensi(aid)
    return RedirectResponse("/absensi", status_code=302)

# ── A: Absen Mandiri (public) ──────────────────────────────────────────────────

@app.get("/absen", response_class=HTMLResponse)
async def absen_mandiri(request: Request, t: str = "", ok: str = "", err: str = ""):
    now        = datetime.now()
    hari       = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu","Minggu"][now.weekday()]
    guru_list  = db.list_guru()
    guru_token = db.get_guru_by_token(t) if t else None
    # jadwal hari ini untuk guru yang scan QR
    jadwal_token = db.get_jadwal_guru_hari(guru_token["id"], hari) if guru_token else []
    return tpl.TemplateResponse(request=request, name="absen_mandiri.html", context=_ctx(
        request, guru_list=guru_list, guru_token=guru_token, token=t,
        ok=ok, err=err, hari=hari, jadwal_token=jadwal_token
    ))

@app.post("/absen")
async def absen_mandiri_post(request: Request,
    mode: str = Form("pin"),
    guru_id: int = Form(0),
    pin: str = Form(""),
    token: str = Form(""),
    status: str = Form("hadir"),
    keterangan: str = Form(""),
    foto: UploadFile = File(None)):

    now     = datetime.now()
    tanggal = now.strftime("%Y-%m-%d")
    jam     = now.strftime("%H:%M")
    hari    = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu","Minggu"][now.weekday()]

    # Identifikasi guru
    guru = None
    if mode == "qr" and token:
        guru = db.get_guru_by_token(token)
        if not guru:
            return RedirectResponse("/absen?err=QR+tidak+valid", status_code=302)
    elif mode == "pin" and pin:
        guru = db.get_guru_by_pin(pin.strip())
        if not guru:
            return RedirectResponse("/absen?err=PIN+salah+atau+tidak+ditemukan", status_code=302)
    elif guru_id:
        guru = db.get_guru(guru_id)
        if not guru:
            return RedirectResponse("/absen?err=Guru+tidak+ditemukan", status_code=302)
        if not pin or guru.get("pin") != pin.strip():
            return RedirectResponse("/absen?err=PIN+salah", status_code=302)
    else:
        return RedirectResponse("/absen?err=Pilih+nama+guru+dan+masukkan+PIN", status_code=302)

    # Terlambat hanya berlaku jika status hadir
    if status == "hadir":
        jam_pertama = db.get_jam_pertama_guru(guru["id"], hari)
        batas = jam_pertama if jam_pertama else "07:30"
        if jam > batas:
            status = "terlambat"

    # Simpan & kompres foto jika ada
    foto_path = ""
    if foto and foto.filename:
        ext = Path(foto.filename).suffix.lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"):
            content = await foto.read()
            if 0 < len(content) <= 15 * 1024 * 1024:  # max 15MB input
                try:
                    from PIL import Image, ExifTags
                    img = Image.open(io.BytesIO(content))
                    # Koreksi orientasi dari EXIF (foto kamera HP sering terbalik)
                    try:
                        for key, val in ExifTags.TAGS.items():
                            if val == "Orientation":
                                exif = img._getexif()
                                if exif and key in exif:
                                    orientation = exif[key]
                                    rotations = {3: 180, 6: 270, 8: 90}
                                    if orientation in rotations:
                                        img = img.rotate(rotations[orientation], expand=True)
                                break
                    except Exception:
                        pass
                    # Konversi ke RGB (bisa RGBA dari PNG)
                    if img.mode not in ("RGB", "L"):
                        img = img.convert("RGB")
                    # Resize max 1024px di sisi terpanjang
                    img.thumbnail((1024, 1024), Image.LANCZOS)
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=72, optimize=True)
                    fname = f"{tanggal}_{guru['id']}_{uuid.uuid4().hex[:8]}.jpg"
                    (UPLOADS_DIR / fname).write_bytes(buf.getvalue())
                    foto_path = fname
                except Exception:
                    pass  # Foto gagal diproses, lanjut tanpa foto

    db.save_absensi(guru["id"], tanggal, jam, "", status, keterangan, foto_path)

    # C: WA notification ke guru
    if guru.get("no_hp"):
        label_map = {"hadir": "Hadir ✅", "terlambat": "Terlambat 🟠", "izin": "Izin 🟡", "sakit": "Sakit 🔵"}
        pesan = (
            f"🏫 *SMK Al-Inayah*\n\n"
            f"Halo *{guru['nama']}*,\n"
            f"Absensi Anda berhasil dicatat:\n\n"
            f"📅 Tanggal : {tanggal}\n"
            f"🕐 Jam     : {jam}\n"
            f"📋 Status  : {label_map.get(status, status)}\n"
            + (f"📝 Ket    : {keterangan}\n" if keterangan else "")
            + f"\nTerima kasih 🙏"
        )
        send_wa(guru["no_hp"], pesan.strip())

    nama_guru = guru["nama"]
    return RedirectResponse(f"/absen?ok={nama_guru}+berhasil+absen+({status})", status_code=302)

# ── Guru ───────────────────────────────────────────────────────────────────────

@app.get("/guru", response_class=HTMLResponse)
async def guru_page(request: Request, jurusan_id: int = None):
    user = require_login(request)
    guru_list    = db.list_guru(jurusan_id)
    jurusan_list = db.list_jurusan()
    return tpl.TemplateResponse(request=request, name="guru.html", context=_ctx(
        request, user=user, guru_list=guru_list,
        jurusan_list=jurusan_list, filter_jurusan=jurusan_id or ""
    ))

@app.post("/guru/tambah")
async def guru_tambah(request: Request,
    nip: str = Form(...), nama: str = Form(...),
    email: str = Form(""), no_hp: str = Form(""),
    jurusan_id: int = Form(...)):
    require_login(request)
    db.create_guru(nip, nama, email, no_hp, jurusan_id)
    return RedirectResponse("/guru", status_code=302)

@app.post("/guru/{gid}/edit")
async def guru_edit(request: Request, gid: int,
    nip: str = Form(...), nama: str = Form(...),
    email: str = Form(""), no_hp: str = Form(""),
    jurusan_id: int = Form(...), status: str = Form("aktif")):
    require_login(request)
    db.update_guru(gid, nip, nama, email, no_hp, jurusan_id, status)
    return RedirectResponse("/guru", status_code=302)

@app.post("/guru/{gid}/hapus")
async def guru_hapus(request: Request, gid: int):
    require_login(request)
    db.delete_guru(gid)
    return RedirectResponse("/guru", status_code=302)

# B: Set PIN guru
@app.post("/guru/{gid}/pin")
async def guru_set_pin(request: Request, gid: int, pin: str = Form(...)):
    require_login(request)
    pin = pin.strip()
    if not pin.isdigit() or len(pin) < 4 or len(pin) > 8:
        return RedirectResponse("/guru?err=PIN+harus+4-8+digit+angka", status_code=302)
    db.set_guru_pin(gid, pin)
    return RedirectResponse("/guru", status_code=302)

# B: Generate/reset token QR guru
@app.post("/guru/{gid}/generate-token")
async def guru_generate_token(request: Request, gid: int):
    require_login(request)
    token = uuid.uuid4().hex
    db.set_guru_token(gid, token)
    return RedirectResponse(f"/guru/{gid}/qr", status_code=302)

# B: Halaman QR code guru
@app.get("/guru/{gid}/qr", response_class=HTMLResponse)
async def guru_qr_page(request: Request, gid: int):
    user = require_login(request)
    guru = db.get_guru(gid)
    if not guru:
        return RedirectResponse("/guru", status_code=302)

    qr_data_uri = ""
    if guru.get("token"):
        base_url = str(request.base_url).rstrip("/")
        qr_url   = f"{base_url}/absen?t={guru['token']}"
        img = qrcode.make(qr_url)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        qr_data_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    return tpl.TemplateResponse(request=request, name="guru_qr.html", context=_ctx(
        request, user=user, guru=guru, qr_data_uri=qr_data_uri
    ))

@app.get("/guru/{gid}", response_class=HTMLResponse)
async def guru_detail(request: Request, gid: int, bulan: str = ""):
    user = require_login(request)
    guru = db.get_guru(gid)
    if not guru:
        return RedirectResponse("/guru", status_code=302)
    now = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")
    rekap         = db.get_rekap_guru(gid, bulan)
    absensi_list  = db.list_absensi(guru_id=gid)
    absensi_bulan = [a for a in absensi_list if a["tanggal"].startswith(bulan)]
    jadwal_guru   = db.list_jadwal(guru_id=gid)
    return tpl.TemplateResponse(request=request, name="guru_detail.html", context=_ctx(
        request, user=user, guru=guru, rekap=rekap,
        absensi_list=absensi_bulan, bulan=bulan, jadwal_guru=jadwal_guru
    ))

# ── Jadwal Mengajar ────────────────────────────────────────────────────────────

HARI_LIST = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu"]

@app.get("/jadwal", response_class=HTMLResponse)
async def jadwal_page(request: Request, guru_id: int = None, hari: str = ""):
    user      = require_login(request)
    guru_list = db.list_guru()
    jadwal    = db.list_jadwal(guru_id=guru_id or None, hari=hari or None)
    return tpl.TemplateResponse(request=request, name="jadwal.html", context=_ctx(
        request, user=user, jadwal=jadwal, guru_list=guru_list,
        hari_list=HARI_LIST, filter_guru=guru_id or 0, filter_hari=hari
    ))

@app.post("/jadwal/tambah")
async def jadwal_tambah(request: Request,
    guru_id: int = Form(...), hari: str = Form(...),
    jam_mulai: str = Form(...), jam_selesai: str = Form(...),
    mapel: str = Form(...), kelas: str = Form(...)):
    require_login(request)
    db.create_jadwal(guru_id, hari, jam_mulai, jam_selesai, mapel, kelas)
    return RedirectResponse("/jadwal", status_code=302)

@app.post("/jadwal/{jid}/edit")
async def jadwal_edit(request: Request, jid: int,
    guru_id: int = Form(...), hari: str = Form(...),
    jam_mulai: str = Form(...), jam_selesai: str = Form(...),
    mapel: str = Form(...), kelas: str = Form(...)):
    require_login(request)
    db.update_jadwal(jid, guru_id, hari, jam_mulai, jam_selesai, mapel, kelas)
    return RedirectResponse("/jadwal", status_code=302)

@app.post("/jadwal/{jid}/hapus")
async def jadwal_hapus(request: Request, jid: int):
    require_login(request)
    db.delete_jadwal(jid)
    return RedirectResponse("/jadwal", status_code=302)

# ── Laporan ────────────────────────────────────────────────────────────────────

@app.get("/laporan", response_class=HTMLResponse)
async def laporan_page(request: Request, bulan: str = ""):
    user = require_login(request)
    now = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")
    guru_list = db.list_guru()
    laporan   = []
    for guru in guru_list:
        rekap = db.get_rekap_guru(guru["id"], bulan)
        laporan.append({"guru": guru, "rekap": rekap})
    laporan.sort(key=lambda x: x["rekap"]["persentase"], reverse=True)
    return tpl.TemplateResponse(request=request, name="laporan.html", context=_ctx(
        request, user=user, laporan=laporan, bulan=bulan
    ))

# D: Export Excel
@app.get("/laporan/export")
async def laporan_export(request: Request, bulan: str = ""):
    require_login(request)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    now = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")

    guru_list = db.list_guru()
    laporan   = []
    for guru in guru_list:
        rekap = db.get_rekap_guru(guru["id"], bulan)
        laporan.append({"guru": guru, "rekap": rekap})
    laporan.sort(key=lambda x: x["rekap"]["persentase"], reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = f"Laporan {bulan}"

    # Header sekolah
    ws.merge_cells("A1:I1")
    ws["A1"] = "SMK AL-INAYAH — LAPORAN KEHADIRAN GURU"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:I2")
    ws["A2"] = f"Bulan: {bulan}"
    ws["A2"].alignment = Alignment(horizontal="center")

    # Header kolom
    headers = ["No", "NIP", "Nama Guru", "Jurusan", "Hadir", "Izin/Sakit", "Alpha", "Terlambat", "% Hadir"]
    header_fill = PatternFill("solid", fgColor="064e3b")
    header_font = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
        cell.border = border

    # Data
    for i, item in enumerate(laporan, 1):
        g, r = item["guru"], item["rekap"]
        row = [
            i,
            g.get("nip") or "-",
            g["nama"],
            g.get("jurusan_kode") or "-",
            r["hadir"],
            r["izin"],
            r["alpha"],
            r["terlambat"],
            f"{r['persentase']}%",
        ]
        for col, val in enumerate(row, 1):
            cell = ws.cell(row=4 + i, column=col, value=val)
            cell.alignment = Alignment(horizontal="center" if col not in (3,) else "left")
            cell.border = border
            if col == 9:  # % hadir coloring
                pct = r["persentase"]
                if pct >= 90:
                    cell.fill = PatternFill("solid", fgColor="d1fae5")
                elif pct >= 75:
                    cell.fill = PatternFill("solid", fgColor="fef3c7")
                elif pct > 0:
                    cell.fill = PatternFill("solid", fgColor="fee2e2")

    # Auto column width
    from openpyxl.utils import get_column_letter
    col_widths = [5, 18, 30, 12, 8, 12, 8, 12, 10]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"laporan_kehadiran_{bulan}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

# ── Pengaturan WA ──────────────────────────────────────────────────────────────

@app.get("/pengaturan", response_class=HTMLResponse)
async def pengaturan_page(request: Request, ok: str = "", err: str = ""):
    user = require_login(request)
    cfg  = _load_cfg()
    return tpl.TemplateResponse(request=request, name="pengaturan.html", context=_ctx(
        request, user=user, cfg=cfg, ok=ok, err=err
    ))

@app.post("/pengaturan")
async def pengaturan_save(request: Request,
    wa_url: str = Form(""), wa_token: str = Form(""),
    kepala_sekolah_wa: str = Form("")):
    require_login(request)
    cfg = _load_cfg()
    cfg["wa_url"]            = wa_url.strip()
    cfg["wa_token"]          = wa_token.strip()
    cfg["kepala_sekolah_wa"] = kepala_sekolah_wa.strip()
    _save_cfg(cfg)
    return RedirectResponse("/pengaturan?ok=Pengaturan+disimpan", status_code=302)

# ── Bantuan ────────────────────────────────────────────────────────────────────

@app.get("/bantuan", response_class=HTMLResponse)
async def bantuan_page(request: Request):
    user = require_login(request)
    return tpl.TemplateResponse(request=request, name="bantuan.html", context=_ctx(request, user=user))

# C: Kirim rekap harian ke kepala sekolah
@app.post("/rekap-wa")
async def rekap_wa(request: Request, tanggal: str = Form("")):
    require_login(request)
    if not tanggal:
        tanggal = datetime.now().strftime("%Y-%m-%d")
    cfg  = _load_cfg()
    ks_wa = cfg.get("kepala_sekolah_wa", "")
    if not ks_wa:
        return RedirectResponse("/dashboard?err=Nomor+WA+Kepala+Sekolah+belum+diatur", status_code=302)

    stats = db.get_dashboard_stats(tanggal)
    pesan = (
        f"📊 *Rekap Kehadiran Guru*\n"
        f"🏫 SMK Al-Inayah\n"
        f"📅 Tanggal: {tanggal}\n\n"
        f"🟢 Hadir     : {stats['hadir']}\n"
        f"🟠 Terlambat : {stats['terlambat']}\n"
        f"🟡 Izin/Sakit: {stats['izin']}\n"
        f"🔴 Alpha     : {stats['alpha']}\n"
        f"⚪ Belum absen: {stats['belum_absen']}\n"
        f"👥 Total guru : {stats['total_guru']}"
    )
    ok, err = send_wa(ks_wa, pesan)
    if ok:
        return RedirectResponse("/dashboard?ok=Rekap+WA+terkirim", status_code=302)
    return RedirectResponse(f"/dashboard?err=Gagal+kirim+WA:+{err}", status_code=302)


# ══════════════════════════════════════════════════════════════════════════════
# ABSEN KELAS SISWA
# ══════════════════════════════════════════════════════════════════════════════

# Halaman guru: pilih jadwal → buka sesi (akses via token QR guru)
@app.get("/absen-kelas", response_class=HTMLResponse)
async def absen_kelas_page(request: Request, t: str = "", ok: str = "", err: str = ""):
    now   = datetime.now()
    hari  = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu","Minggu"][now.weekday()]
    tanggal = now.strftime("%Y-%m-%d")
    guru  = db.get_guru_by_token(t) if t else None
    if not guru:
        return tpl.TemplateResponse(request=request, name="absen_kelas.html",
            context=_ctx(request, guru=None, token=t, ok=ok, err=err,
                         jadwal=[], sesi_list=[], tanggal=tanggal))
    jadwal     = db.get_jadwal_guru_hari(guru["id"], hari)
    sesi_list  = db.get_sesi_aktif_guru(guru["id"], tanggal)
    sesi_by_jadwal = {s["jadwal_id"]: s for s in sesi_list}
    return tpl.TemplateResponse(request=request, name="absen_kelas.html", context=_ctx(
        request, guru=guru, token=t, ok=ok, err=err,
        jadwal=jadwal, sesi_list=sesi_list, sesi_by_jadwal=sesi_by_jadwal,
        tanggal=tanggal, hari=hari
    ))


@app.post("/absen-kelas/buka")
async def absen_kelas_buka(request: Request,
    token: str = Form(...),
    jadwal_id: int = Form(...),
    kelas: str = Form(...),
    mapel: str = Form(...)):
    guru = db.get_guru_by_token(token)
    if not guru:
        return RedirectResponse(f"/absen-kelas?t={token}&err=Token+tidak+valid", status_code=302)
    now     = datetime.now()
    tanggal = now.strftime("%Y-%m-%d")
    sesi_id = db.buka_sesi(jadwal_id, guru["id"], tanggal, kelas, mapel)
    return RedirectResponse(f"/absen-kelas/{sesi_id}/scan?t={token}", status_code=302)


@app.get("/absen-kelas/{sesi_id}/scan", response_class=HTMLResponse)
async def absen_kelas_scan(request: Request, sesi_id: int, t: str = ""):
    sesi  = db.get_sesi(sesi_id)
    if not sesi:
        return RedirectResponse(f"/absen-kelas?t={t}&err=Sesi+tidak+ditemukan", status_code=302)
    guru  = db.get_guru_by_token(t) if t else None
    hadir = db.list_absensi_siswa_sesi(sesi_id)
    total_siswa = len(db.list_siswa(kelas=sesi["kelas"]))
    return tpl.TemplateResponse(request=request, name="absen_kelas_scan.html", context=_ctx(
        request, sesi=sesi, guru=guru, token=t,
        hadir=hadir, total_siswa=total_siswa
    ))


@app.post("/absen-kelas/{sesi_id}/scan", response_class=JSONResponse)
async def absen_kelas_scan_post(request: Request, sesi_id: int):
    body    = await request.json()
    token_siswa = body.get("token", "").strip()
    if not token_siswa:
        return JSONResponse({"ok": False, "msg": "Token kosong"})
    siswa = db.get_siswa_by_token(token_siswa)
    if not siswa:
        return JSONResponse({"ok": False, "msg": "QR tidak dikenal"})
    sesi  = db.get_sesi(sesi_id)
    tanggal = sesi["tanggal"] if sesi else datetime.now().strftime("%Y-%m-%d")
    result  = db.scan_siswa(sesi_id, siswa["id"], tanggal)
    jumlah  = len([a for a in db.list_absensi_siswa_sesi(sesi_id) if a["status"] == "hadir"])
    result["jumlah_hadir"] = jumlah
    return JSONResponse(result)


@app.post("/absen-kelas/{sesi_id}/tutup", response_class=JSONResponse)
async def absen_kelas_tutup(request: Request, sesi_id: int):
    db.tutup_sesi(sesi_id)
    return JSONResponse({"ok": True, "msg": "Sesi ditutup. Siswa yang belum scan = Alpha."})


# ── Admin: Manajemen Siswa ────────────────────────────────────────────────────

@app.get("/siswa", response_class=HTMLResponse)
async def siswa_page(request: Request, kelas: str = "", jurusan_id: str = ""):
    user = require_login(request)
    jid  = int(jurusan_id) if jurusan_id.isdigit() else None
    siswa_list   = db.list_siswa(kelas=kelas, jurusan_id=jid)
    jurusan_list = db.list_jurusan()
    kelas_list   = db.list_kelas()
    return tpl.TemplateResponse(request=request, name="siswa.html", context=_ctx(
        request, user=user, siswa_list=siswa_list, jurusan_list=jurusan_list,
        kelas_list=kelas_list, filter_kelas=kelas, filter_jurusan=jid or ""
    ))


@app.post("/siswa/tambah")
async def siswa_tambah(request: Request,
    nis: str = Form(""), nama: str = Form(...),
    kelas: str = Form(...), jurusan_id: int = Form(...)):
    require_login(request)
    db.create_siswa(nis.strip(), nama.strip(), kelas.strip(), jurusan_id)
    return RedirectResponse("/siswa", status_code=302)


@app.post("/siswa/{sid}/edit")
async def siswa_edit(request: Request, sid: int,
    nis: str = Form(""), nama: str = Form(...),
    kelas: str = Form(...), jurusan_id: int = Form(...),
    status: str = Form("aktif")):
    require_login(request)
    db.update_siswa(sid, nis.strip(), nama.strip(), kelas.strip(), jurusan_id, status)
    return RedirectResponse("/siswa", status_code=302)


@app.post("/siswa/{sid}/hapus")
async def siswa_hapus(request: Request, sid: int):
    require_login(request)
    db.delete_siswa(sid)
    return RedirectResponse("/siswa", status_code=302)


@app.get("/siswa/{sid}/qr", response_class=HTMLResponse)
async def siswa_qr(request: Request, sid: int):
    user  = require_login(request)
    siswa = db.get_siswa(sid)
    if not siswa:
        return RedirectResponse("/siswa", status_code=302)
    if not siswa.get("token"):
        db.regenerate_siswa_token(sid)
        siswa = db.get_siswa(sid)
    base_url = str(request.base_url).rstrip("/")
    qr_url   = f"{base_url}/absen-kelas/scan-token/{siswa['token']}"
    import qrcode as _qr
    img = _qr.make(qr_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_data_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return tpl.TemplateResponse(request=request, name="siswa_qr.html", context=_ctx(
        request, user=user, siswa=siswa, qr_data_uri=qr_data_uri
    ))


# ── Admin: Rekap Absensi Siswa ────────────────────────────────────────────────

@app.get("/rekap-siswa", response_class=HTMLResponse)
async def rekap_siswa_page(request: Request, kelas: str = "", bulan: str = ""):
    user = require_login(request)
    now  = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")
    kelas_list = db.list_kelas()
    rekap      = db.get_rekap_siswa(kelas, bulan) if kelas else []
    sesi_list  = []
    if kelas:
        con = db._conn()
        rows = con.execute("""
            SELECT s.*, g.nama as guru_nama
            FROM sesi_absen_kelas s JOIN guru g ON s.guru_id=g.id
            WHERE s.kelas=? AND s.tanggal LIKE ? ORDER BY s.tanggal DESC, s.jam_buka DESC
            LIMIT 50
        """, (kelas, f"{bulan}%")).fetchall()
        con.close()
        sesi_list = [dict(r) for r in rows]
    return tpl.TemplateResponse(request=request, name="rekap_siswa.html", context=_ctx(
        request, user=user, kelas_list=kelas_list, rekap=rekap,
        sesi_list=sesi_list, filter_kelas=kelas, bulan=bulan
    ))


@app.get("/rekap-siswa/sesi/{sesi_id}", response_class=HTMLResponse)
async def rekap_sesi_detail(request: Request, sesi_id: int):
    user  = require_login(request)
    sesi  = db.get_sesi(sesi_id)
    if not sesi:
        return RedirectResponse("/rekap-siswa", status_code=302)
    absen = db.list_absensi_siswa_sesi(sesi_id)
    # Siswa di kelas yang tidak ada di absensi (jika sesi masih open)
    semua = db.list_siswa(kelas=sesi["kelas"])
    hadir_ids = {a["siswa_id"] for a in absen}
    belum = [s for s in semua if s["id"] not in hadir_ids] if sesi["status"] == "open" else []
    return tpl.TemplateResponse(request=request, name="rekap_sesi.html", context=_ctx(
        request, user=user, sesi=sesi, absen=absen, belum=belum
    ))


@app.post("/siswa/{sid}/regen-token")
async def siswa_regen_token(request: Request, sid: int):
    require_login(request)
    db.regenerate_siswa_token(sid)
    return RedirectResponse(f"/siswa/{sid}/qr", status_code=302)
