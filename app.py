"""SMK Alinayah — Sistem Absensi Guru & Portal Sekolah."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request, Form, Cookie
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from storage import Storage

class NeedLogin(Exception):
    pass

DB_PATH = str(Path(__file__).parent / "data" / "smkalinayah.db")
db = Storage(DB_PATH)

app = FastAPI(title="SMK Al-Inayah")
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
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
        {
            "nama": "Teknik Sepeda Motor",
            "singkat": "TSM",
            "logo": "/static/img/tsm.png",
            "desc": "Menguasai teknologi otomotif sepeda motor modern, mulai dari mesin konvensional hingga kendaraan bermotor terkini.",
        },
        {
            "nama": "Desain Komunikasi Visual",
            "singkat": "DKV",
            "logo": "/static/img/dkv.png",
            "desc": "Mengembangkan kreativitas di bidang desain grafis, fotografi, videografi, dan komunikasi visual digital.",
        },
        {
            "nama": "Akuntansi & Keuangan",
            "singkat": "AK",
            "logo": "/static/img/ak.png",
            "desc": "Mempersiapkan ahli keuangan yang kompeten di bidang akuntansi, perpajakan, dan laporan keuangan.",
        },
        {
            "nama": "Bisnis & Pemasaran",
            "singkat": "BDP",
            "logo": "/static/img/pemasaran.png",
            "desc": "Mengembangkan jiwa wirausaha dan kemampuan pemasaran digital di era ekonomi modern.",
        },
    ],
    "fasilitas": [
        {"nama": "Perpustakaan Digital", "icon": "📚"},
        {"nama": "Bengkel Sepeda Motor", "icon": "🔧"},
        {"nama": "Studio DKV", "icon": "🎨"},
        {"nama": "Lab Akuntansi", "icon": "💻"},
        {"nama": "Lapangan Olahraga", "icon": "⚽"},
        {"nama": "Musholla", "icon": "🕌"},
        {"nama": "Aula Serbaguna", "icon": "🏛️"},
        {"nama": "Kantin Sekolah", "icon": "🍽️"},
    ],
}

SESSIONS: dict[str, dict] = {}

STATUS_LABEL = {
    "hadir": ("🟢", "Hadir", "bg-green-100 text-green-800"),
    "izin": ("🟡", "Izin", "bg-yellow-100 text-yellow-800"),
    "sakit": ("🔵", "Sakit", "bg-blue-100 text-blue-800"),
    "alpha": ("🔴", "Alpha", "bg-red-100 text-red-800"),
    "terlambat": ("🟠", "Terlambat", "bg-orange-100 text-orange-800"),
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

# ── Landing Page ───────────────────────────────────────────────────────────────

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
    import secrets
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
    
    stats = db.get_dashboard_stats(tanggal)
    absensi_list = db.list_absensi(tanggal)
    jurusan_list = db.list_jurusan()
    
    return tpl.TemplateResponse(request=request, name="dashboard.html", context=_ctx(
        request, user=user, stats=stats, absensi_list=absensi_list,
        jurusan_list=jurusan_list, tanggal=tanggal
    ))

# ── Absensi ────────────────────────────────────────────────────────────────────

@app.get("/absensi", response_class=HTMLResponse)
async def absensi_page(request: Request, tanggal: str = ""):
    user = require_login(request)
    now = datetime.now()
    if not tanggal:
        tanggal = now.strftime("%Y-%m-%d")
    
    absensi_list = db.list_absensi(tanggal)
    guru_list = db.list_guru()
    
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

# ── Guru ───────────────────────────────────────────────────────────────────────

@app.get("/guru", response_class=HTMLResponse)
async def guru_page(request: Request, jurusan_id: int = None):
    user = require_login(request)
    guru_list = db.list_guru(jurusan_id)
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

@app.get("/guru/{gid}", response_class=HTMLResponse)
async def guru_detail(request: Request, gid: int, bulan: str = ""):
    user = require_login(request)
    guru = db.get_guru(gid)
    if not guru:
        return RedirectResponse("/guru", status_code=302)
    
    now = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")
    
    rekap = db.get_rekap_guru(gid, bulan)
    absensi_list = db.list_absensi(guru_id=gid)
    absensi_bulan = [a for a in absensi_list if a["tanggal"].startswith(bulan)]
    
    return tpl.TemplateResponse(request=request, name="guru_detail.html", context=_ctx(
        request, user=user, guru=guru, rekap=rekap,
        absensi_list=absensi_bulan, bulan=bulan
    ))

# ── Laporan ────────────────────────────────────────────────────────────────────

@app.get("/laporan", response_class=HTMLResponse)
async def laporan_page(request: Request, bulan: str = ""):
    user = require_login(request)
    now = datetime.now()
    if not bulan:
        bulan = now.strftime("%Y-%m")
    
    guru_list = db.list_guru()
    laporan = []
    
    for guru in guru_list:
        rekap = db.get_rekap_guru(guru["id"], bulan)
        laporan.append({
            "guru": guru,
            "rekap": rekap,
        })
    
    # Sort by persentase kehadiran
    laporan.sort(key=lambda x: x["rekap"]["persentase"], reverse=True)
    
    return tpl.TemplateResponse(request=request, name="laporan.html", context=_ctx(
        request, user=user, laporan=laporan, bulan=bulan
    ))
