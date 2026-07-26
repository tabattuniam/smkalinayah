"""Database layer untuk sistem absensi SMK Al-Inayah."""
from __future__ import annotations
import sqlite3
import time
import hashlib
from pathlib import Path

class Storage:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()
    
    def _conn(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        return con
    
    def _init_db(self):
        con = self._conn()
        
        # Tabel jurusan
        con.execute("""
        CREATE TABLE IF NOT EXISTS jurusan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kode TEXT UNIQUE NOT NULL,
            nama TEXT NOT NULL,
            kepala_jurusan_id INTEGER,
            created_at INTEGER
        )""")
        
        # Tabel guru
        con.execute("""
        CREATE TABLE IF NOT EXISTS guru (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nip TEXT UNIQUE,
            nama TEXT NOT NULL,
            email TEXT,
            no_hp TEXT,
            jurusan_id INTEGER,
            status TEXT DEFAULT 'aktif',
            foto TEXT,
            created_at INTEGER,
            FOREIGN KEY (jurusan_id) REFERENCES jurusan(id)
        )""")
        
        # Tabel absensi
        con.execute("""
        CREATE TABLE IF NOT EXISTS absensi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guru_id INTEGER NOT NULL,
            tanggal TEXT NOT NULL,
            jam_masuk TEXT,
            jam_keluar TEXT,
            status TEXT NOT NULL,
            keterangan TEXT,
            created_at INTEGER,
            FOREIGN KEY (guru_id) REFERENCES guru(id),
            UNIQUE(guru_id, tanggal)
        )""")
        
        # Tabel izin
        con.execute("""
        CREATE TABLE IF NOT EXISTS izin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guru_id INTEGER NOT NULL,
            tanggal_mulai TEXT NOT NULL,
            tanggal_selesai TEXT NOT NULL,
            jenis TEXT NOT NULL,
            alasan TEXT,
            dokumen TEXT,
            status_approval TEXT DEFAULT 'pending',
            approved_by INTEGER,
            created_at INTEGER,
            FOREIGN KEY (guru_id) REFERENCES guru(id)
        )""")
        
        # Tabel users
        con.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            guru_id INTEGER,
            created_at INTEGER,
            FOREIGN KEY (guru_id) REFERENCES guru(id)
        )""")

        # Tabel jadwal mengajar
        con.execute("""
        CREATE TABLE IF NOT EXISTS jadwal (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            guru_id     INTEGER NOT NULL,
            hari        TEXT NOT NULL,
            jam_mulai   TEXT NOT NULL,
            jam_selesai TEXT NOT NULL,
            mapel       TEXT NOT NULL,
            kelas       TEXT NOT NULL,
            FOREIGN KEY (guru_id) REFERENCES guru(id)
        )""")
        
        con.commit()
        
        # Seed data jurusan
        jurusan_list = [
            ('TSM', 'Teknik Sepeda Motor'),
            ('DKV', 'Desain Komunikasi Visual'),
            ('AK', 'Akuntansi & Keuangan'),
            ('BDP', 'Bisnis & Pemasaran'),
        ]
        for kode, nama in jurusan_list:
            try:
                con.execute("INSERT INTO jurusan (kode, nama, created_at) VALUES (?,?,?)",
                           (kode, nama, int(time.time())))
            except sqlite3.IntegrityError:
                pass
        
        # Seed admin user
        try:
            pw_hash = hashlib.sha256(b"admin123").hexdigest()
            con.execute("INSERT INTO users (username, password, role, created_at) VALUES (?,?,?,?)",
                       ("admin", pw_hash, "admin", int(time.time())))
        except sqlite3.IntegrityError:
            pass

        # Tabel siswa
        con.execute("""
        CREATE TABLE IF NOT EXISTS siswa (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            nis        TEXT UNIQUE,
            nama       TEXT NOT NULL,
            kelas      TEXT NOT NULL,
            jurusan_id INTEGER,
            token      TEXT DEFAULT '',
            status     TEXT DEFAULT 'aktif',
            created_at INTEGER,
            FOREIGN KEY (jurusan_id) REFERENCES jurusan(id)
        )""")

        # Sesi absen kelas (dibuka guru per jam pelajaran)
        con.execute("""
        CREATE TABLE IF NOT EXISTS sesi_absen_kelas (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            jadwal_id  INTEGER,
            guru_id    INTEGER NOT NULL,
            tanggal    TEXT NOT NULL,
            kelas      TEXT NOT NULL,
            mapel      TEXT NOT NULL,
            jam_buka   TEXT,
            jam_tutup  TEXT,
            status     TEXT DEFAULT 'open',
            created_at INTEGER,
            FOREIGN KEY (guru_id) REFERENCES guru(id)
        )""")

        # Absensi siswa per sesi
        con.execute("""
        CREATE TABLE IF NOT EXISTS absensi_siswa (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            sesi_id    INTEGER NOT NULL,
            siswa_id   INTEGER NOT NULL,
            tanggal    TEXT NOT NULL,
            jam_scan   TEXT,
            status     TEXT DEFAULT 'alpha',
            keterangan TEXT DEFAULT '',
            created_at INTEGER,
            UNIQUE(sesi_id, siswa_id),
            FOREIGN KEY (sesi_id) REFERENCES sesi_absen_kelas(id),
            FOREIGN KEY (siswa_id) REFERENCES siswa(id)
        )""")

        con.commit()

        # Migrasi: tambah kolom pin dan token ke guru
        for col, default in [("pin", "''"), ("token", "''")]:
            try:
                con.execute(f"ALTER TABLE guru ADD COLUMN {col} TEXT DEFAULT {default}")
                con.commit()
            except Exception:
                pass

        # Migrasi: tambah kolom foto ke absensi
        try:
            con.execute("ALTER TABLE absensi ADD COLUMN foto TEXT DEFAULT ''")
            con.commit()
        except Exception:
            pass

        con.close()
    
    # ── Auth ──────────────────────────────────────────────────────────────────
    
    def login(self, username: str, password: str) -> dict | None:
        pw_hash = hashlib.sha256(password.encode()).hexdigest()
        con = self._conn()
        row = con.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (username, pw_hash)
        ).fetchone()
        con.close()
        return dict(row) if row else None
    
    # ── Jurusan ───────────────────────────────────────────────────────────────
    
    def list_jurusan(self) -> list[dict]:
        con = self._conn()
        rows = con.execute("SELECT * FROM jurusan ORDER BY kode").fetchall()
        con.close()
        return [dict(r) for r in rows]
    
    def get_jurusan(self, jid: int) -> dict | None:
        con = self._conn()
        row = con.execute("SELECT * FROM jurusan WHERE id=?", (jid,)).fetchone()
        con.close()
        return dict(row) if row else None
    
    # ── Guru ──────────────────────────────────────────────────────────────────
    
    def list_guru(self, jurusan_id: int = None, status: str = "aktif") -> list[dict]:
        con = self._conn()
        query = """
        SELECT g.*, j.kode as jurusan_kode, j.nama as jurusan_nama
        FROM guru g
        LEFT JOIN jurusan j ON g.jurusan_id = j.id
        WHERE 1=1
        """
        params = []
        if jurusan_id:
            query += " AND g.jurusan_id=?"
            params.append(jurusan_id)
        if status:
            query += " AND g.status=?"
            params.append(status)
        query += " ORDER BY g.nama"
        rows = con.execute(query, params).fetchall()
        con.close()
        return [dict(r) for r in rows]
    
    def get_guru(self, gid: int) -> dict | None:
        con = self._conn()
        row = con.execute("""
        SELECT g.*, j.kode as jurusan_kode, j.nama as jurusan_nama
        FROM guru g
        LEFT JOIN jurusan j ON g.jurusan_id = j.id
        WHERE g.id=?
        """, (gid,)).fetchone()
        con.close()
        return dict(row) if row else None
    
    def create_guru(self, nip: str, nama: str, email: str, no_hp: str, jurusan_id: int):
        con = self._conn()
        con.execute("""
        INSERT INTO guru (nip, nama, email, no_hp, jurusan_id, status, created_at)
        VALUES (?,?,?,?,?,?,?)
        """, (nip, nama, email, no_hp, jurusan_id, 'aktif', int(time.time())))
        con.commit()
        con.close()
    
    def update_guru(self, gid: int, nip: str, nama: str, email: str, no_hp: str, jurusan_id: int, status: str):
        con = self._conn()
        con.execute("""
        UPDATE guru SET nip=?, nama=?, email=?, no_hp=?, jurusan_id=?, status=?
        WHERE id=?
        """, (nip, nama, email, no_hp, jurusan_id, status, gid))
        con.commit()
        con.close()
    
    def delete_guru(self, gid: int):
        con = self._conn()
        con.execute("DELETE FROM guru WHERE id=?", (gid,))
        con.commit()
        con.close()

    def set_guru_pin(self, gid: int, pin: str):
        con = self._conn()
        con.execute("UPDATE guru SET pin=? WHERE id=?", (pin, gid))
        con.commit()
        con.close()

    def set_guru_token(self, gid: int, token: str):
        con = self._conn()
        con.execute("UPDATE guru SET token=? WHERE id=?", (token, gid))
        con.commit()
        con.close()

    def get_guru_by_token(self, token: str) -> dict | None:
        con = self._conn()
        row = con.execute("""
        SELECT g.*, j.kode as jurusan_kode, j.nama as jurusan_nama
        FROM guru g
        LEFT JOIN jurusan j ON g.jurusan_id = j.id
        WHERE g.token=? AND g.status='aktif'
        """, (token,)).fetchone()
        con.close()
        return dict(row) if row else None

    def get_guru_by_pin(self, pin: str) -> dict | None:
        con = self._conn()
        row = con.execute("""
        SELECT g.*, j.kode as jurusan_kode, j.nama as jurusan_nama
        FROM guru g
        LEFT JOIN jurusan j ON g.jurusan_id = j.id
        WHERE g.pin=? AND g.status='aktif'
        """, (pin,)).fetchone()
        con.close()
        return dict(row) if row else None
    
    # ── Absensi ───────────────────────────────────────────────────────────────
    
    def list_absensi(self, tanggal: str = "", guru_id: int = None) -> list[dict]:
        con = self._conn()
        query = """
        SELECT a.*, g.nama as guru_nama, g.nip, j.kode as jurusan_kode
        FROM absensi a
        JOIN guru g ON a.guru_id = g.id
        LEFT JOIN jurusan j ON g.jurusan_id = j.id
        WHERE 1=1
        """
        params = []
        if tanggal:
            query += " AND a.tanggal=?"
            params.append(tanggal)
        if guru_id:
            query += " AND a.guru_id=?"
            params.append(guru_id)
        query += " ORDER BY a.tanggal DESC, g.nama"
        rows = con.execute(query, params).fetchall()
        con.close()
        return [dict(r) for r in rows]
    
    def save_absensi(self, guru_id: int, tanggal: str, jam_masuk: str, jam_keluar: str,
                     status: str, keterangan: str = "", foto: str = ""):
        con = self._conn()
        try:
            con.execute("""
            INSERT INTO absensi (guru_id, tanggal, jam_masuk, jam_keluar, status, keterangan, foto, created_at)
            VALUES (?,?,?,?,?,?,?,?)
            """, (guru_id, tanggal, jam_masuk, jam_keluar, status, keterangan, foto, int(time.time())))
        except sqlite3.IntegrityError:
            # Update jika sudah ada (foto hanya diupdate kalau ada yang baru)
            if foto:
                con.execute("""
                UPDATE absensi SET jam_masuk=?, jam_keluar=?, status=?, keterangan=?, foto=?
                WHERE guru_id=? AND tanggal=?
                """, (jam_masuk, jam_keluar, status, keterangan, foto, guru_id, tanggal))
            else:
                con.execute("""
                UPDATE absensi SET jam_masuk=?, jam_keluar=?, status=?, keterangan=?
                WHERE guru_id=? AND tanggal=?
                """, (jam_masuk, jam_keluar, status, keterangan, guru_id, tanggal))
        con.commit()
        con.close()
    
    def delete_absensi(self, aid: int):
        con = self._conn()
        con.execute("DELETE FROM absensi WHERE id=?", (aid,))
        con.commit()
        con.close()
    
    # ── Dashboard Stats ───────────────────────────────────────────────────────
    
    def get_dashboard_stats(self, tanggal: str) -> dict:
        con = self._conn()
        
        # Total guru aktif
        total_guru = con.execute("SELECT COUNT(*) as c FROM guru WHERE status='aktif'").fetchone()['c']
        
        # Absensi hari ini
        hadir = con.execute("SELECT COUNT(*) as c FROM absensi WHERE tanggal=? AND status='hadir'", (tanggal,)).fetchone()['c']
        izin = con.execute("SELECT COUNT(*) as c FROM absensi WHERE tanggal=? AND status IN ('izin','sakit')", (tanggal,)).fetchone()['c']
        alpha = con.execute("SELECT COUNT(*) as c FROM absensi WHERE tanggal=? AND status='alpha'", (tanggal,)).fetchone()['c']
        terlambat = con.execute("SELECT COUNT(*) as c FROM absensi WHERE tanggal=? AND status='terlambat'", (tanggal,)).fetchone()['c']
        
        belum_absen = total_guru - (hadir + izin + alpha + terlambat)
        
        con.close()
        
        return {
            "total_guru": total_guru,
            "hadir": hadir,
            "izin": izin,
            "alpha": alpha,
            "terlambat": terlambat,
            "belum_absen": belum_absen,
        }
    
    # ── Jadwal Mengajar ───────────────────────────────────────────────────────

    HARI_ORDER = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu"]

    def list_jadwal(self, guru_id: int = None, hari: str = None) -> list[dict]:
        con = self._conn()
        q = """
        SELECT j.*, g.nama as guru_nama, g.nip, ju.kode as jurusan_kode
        FROM jadwal j
        JOIN guru g ON j.guru_id = g.id
        LEFT JOIN jurusan ju ON g.jurusan_id = ju.id
        WHERE 1=1
        """
        params = []
        if guru_id:
            q += " AND j.guru_id=?"
            params.append(guru_id)
        if hari:
            q += " AND j.hari=?"
            params.append(hari)
        rows = con.execute(q, params).fetchall()
        con.close()
        result = [dict(r) for r in rows]
        result.sort(key=lambda x: (
            self.HARI_ORDER.index(x["hari"]) if x["hari"] in self.HARI_ORDER else 99,
            x["jam_mulai"]
        ))
        return result

    def get_jadwal_guru_hari(self, guru_id: int, hari: str) -> list[dict]:
        """Jadwal guru pada hari tertentu, urut jam_mulai."""
        con = self._conn()
        rows = con.execute(
            "SELECT * FROM jadwal WHERE guru_id=? AND hari=? ORDER BY jam_mulai",
            (guru_id, hari)
        ).fetchall()
        con.close()
        return [dict(r) for r in rows]

    def get_jadwal_hari(self, hari: str) -> list[dict]:
        """Semua jadwal hari tertentu + info absensi tanggal tertentu."""
        return self.list_jadwal(hari=hari)

    def create_jadwal(self, guru_id: int, hari: str, jam_mulai: str,
                      jam_selesai: str, mapel: str, kelas: str):
        con = self._conn()
        con.execute(
            "INSERT INTO jadwal (guru_id,hari,jam_mulai,jam_selesai,mapel,kelas) VALUES (?,?,?,?,?,?)",
            (guru_id, hari, jam_mulai, jam_selesai, mapel, kelas)
        )
        con.commit()
        con.close()

    def update_jadwal(self, jid: int, guru_id: int, hari: str, jam_mulai: str,
                      jam_selesai: str, mapel: str, kelas: str):
        con = self._conn()
        con.execute(
            "UPDATE jadwal SET guru_id=?,hari=?,jam_mulai=?,jam_selesai=?,mapel=?,kelas=? WHERE id=?",
            (guru_id, hari, jam_mulai, jam_selesai, mapel, kelas, jid)
        )
        con.commit()
        con.close()

    def delete_jadwal(self, jid: int):
        con = self._conn()
        con.execute("DELETE FROM jadwal WHERE id=?", (jid,))
        con.commit()
        con.close()

    def get_dashboard_jadwal(self, tanggal: str) -> list[dict]:
        """Jadwal hari ini + status absensi tiap guru yang mengajar."""
        from datetime import datetime
        try:
            dt = datetime.strptime(tanggal, "%Y-%m-%d")
            hari = ["Senin","Selasa","Rabu","Kamis","Jumat","Sabtu","Minggu"][dt.weekday()]
        except Exception:
            return []
        con = self._conn()
        rows = con.execute("""
            SELECT j.*, g.nama as guru_nama, g.nip, ju.kode as jurusan_kode,
                   a.status as absen_status, a.jam_masuk
            FROM jadwal j
            JOIN guru g ON j.guru_id = g.id
            LEFT JOIN jurusan ju ON g.jurusan_id = ju.id
            LEFT JOIN absensi a ON a.guru_id = j.guru_id AND a.tanggal = ?
            WHERE j.hari = ? AND g.status = 'aktif'
            ORDER BY j.jam_mulai, g.nama
        """, (tanggal, hari)).fetchall()
        con.close()
        return [dict(r) for r in rows]

    def get_jam_pertama_guru(self, guru_id: int, hari: str) -> str | None:
        """Jam mulai kelas pertama guru pada hari tersebut."""
        con = self._conn()
        row = con.execute(
            "SELECT jam_mulai FROM jadwal WHERE guru_id=? AND hari=? ORDER BY jam_mulai LIMIT 1",
            (guru_id, hari)
        ).fetchone()
        con.close()
        return row["jam_mulai"] if row else None

    # ── Siswa ─────────────────────────────────────────────────────────────────

    def list_siswa(self, kelas: str = "", jurusan_id: int = None, status: str = "aktif") -> list[dict]:
        con = self._conn()
        q = """SELECT s.*, j.kode as jurusan_kode, j.nama as jurusan_nama
               FROM siswa s LEFT JOIN jurusan j ON s.jurusan_id = j.id WHERE 1=1"""
        params = []
        if kelas:
            q += " AND s.kelas=?"; params.append(kelas)
        if jurusan_id:
            q += " AND s.jurusan_id=?"; params.append(jurusan_id)
        if status:
            q += " AND s.status=?"; params.append(status)
        q += " ORDER BY s.kelas, s.nama"
        rows = con.execute(q, params).fetchall()
        con.close()
        return [dict(r) for r in rows]

    def get_siswa(self, sid: int) -> dict | None:
        con = self._conn()
        row = con.execute("""SELECT s.*, j.kode as jurusan_kode FROM siswa s
               LEFT JOIN jurusan j ON s.jurusan_id=j.id WHERE s.id=?""", (sid,)).fetchone()
        con.close()
        return dict(row) if row else None

    def get_siswa_by_token(self, token: str) -> dict | None:
        con = self._conn()
        row = con.execute("""SELECT s.*, j.kode as jurusan_kode FROM siswa s
               LEFT JOIN jurusan j ON s.jurusan_id=j.id
               WHERE s.token=? AND s.status='aktif'""", (token,)).fetchone()
        con.close()
        return dict(row) if row else None

    def create_siswa(self, nis: str, nama: str, kelas: str, jurusan_id: int) -> int:
        token = __import__('uuid').uuid4().hex
        con = self._conn()
        cur = con.execute(
            "INSERT INTO siswa (nis,nama,kelas,jurusan_id,token,status,created_at) VALUES (?,?,?,?,?,?,?)",
            (nis, nama, kelas, jurusan_id, token, 'aktif', int(time.time()))
        )
        sid = cur.lastrowid
        con.commit(); con.close()
        return sid

    def update_siswa(self, sid: int, nis: str, nama: str, kelas: str, jurusan_id: int, status: str):
        con = self._conn()
        con.execute("UPDATE siswa SET nis=?,nama=?,kelas=?,jurusan_id=?,status=? WHERE id=?",
                    (nis, nama, kelas, jurusan_id, status, sid))
        con.commit(); con.close()

    def delete_siswa(self, sid: int):
        con = self._conn()
        con.execute("DELETE FROM siswa WHERE id=?", (sid,))
        con.commit(); con.close()

    def regenerate_siswa_token(self, sid: int) -> str:
        token = __import__('uuid').uuid4().hex
        con = self._conn()
        con.execute("UPDATE siswa SET token=? WHERE id=?", (token, sid))
        con.commit(); con.close()
        return token

    def list_kelas(self) -> list[str]:
        con = self._conn()
        rows = con.execute("SELECT DISTINCT kelas FROM siswa ORDER BY kelas").fetchall()
        con.close()
        return [r["kelas"] for r in rows]

    # ── Sesi Absen Kelas ──────────────────────────────────────────────────────

    def buka_sesi(self, jadwal_id: int, guru_id: int, tanggal: str, kelas: str, mapel: str) -> int:
        jam = __import__('datetime').datetime.now().strftime("%H:%M")
        con = self._conn()
        # Cek sudah ada sesi open untuk jadwal+tanggal ini
        existing = con.execute(
            "SELECT id FROM sesi_absen_kelas WHERE jadwal_id=? AND tanggal=? AND status='open'",
            (jadwal_id, tanggal)
        ).fetchone()
        if existing:
            con.close()
            return existing["id"]
        cur = con.execute(
            "INSERT INTO sesi_absen_kelas (jadwal_id,guru_id,tanggal,kelas,mapel,jam_buka,status,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (jadwal_id, guru_id, tanggal, kelas, mapel, jam, 'open', int(time.time()))
        )
        sesi_id = cur.lastrowid
        con.commit(); con.close()
        return sesi_id

    def get_sesi(self, sesi_id: int) -> dict | None:
        con = self._conn()
        row = con.execute("""
            SELECT s.*, g.nama as guru_nama
            FROM sesi_absen_kelas s JOIN guru g ON s.guru_id=g.id
            WHERE s.id=?""", (sesi_id,)).fetchone()
        con.close()
        return dict(row) if row else None

    def get_sesi_aktif_guru(self, guru_id: int, tanggal: str) -> list[dict]:
        con = self._conn()
        rows = con.execute(
            "SELECT * FROM sesi_absen_kelas WHERE guru_id=? AND tanggal=? ORDER BY jam_buka DESC",
            (guru_id, tanggal)
        ).fetchall()
        con.close()
        return [dict(r) for r in rows]

    def tutup_sesi(self, sesi_id: int):
        """Tutup sesi dan otomatis mark siswa belum scan = alpha."""
        jam = __import__('datetime').datetime.now().strftime("%H:%M")
        con = self._conn()
        sesi = con.execute("SELECT * FROM sesi_absen_kelas WHERE id=?", (sesi_id,)).fetchone()
        if not sesi:
            con.close(); return
        # Ambil semua siswa di kelas
        siswa_kelas = con.execute(
            "SELECT id FROM siswa WHERE kelas=? AND status='aktif'", (sesi["kelas"],)
        ).fetchall()
        tanggal = sesi["tanggal"]
        for s in siswa_kelas:
            try:
                con.execute(
                    "INSERT OR IGNORE INTO absensi_siswa (sesi_id,siswa_id,tanggal,status,created_at) VALUES (?,?,?,?,?)",
                    (sesi_id, s["id"], tanggal, 'alpha', int(time.time()))
                )
            except Exception:
                pass
        con.execute("UPDATE sesi_absen_kelas SET status='closed', jam_tutup=? WHERE id=?", (jam, sesi_id))
        con.commit(); con.close()

    def scan_siswa(self, sesi_id: int, siswa_id: int, tanggal: str) -> dict:
        """Tandai siswa hadir. Return {'ok': bool, 'msg': str, 'siswa': dict|None}"""
        siswa = self.get_siswa(siswa_id)
        if not siswa:
            return {"ok": False, "msg": "Siswa tidak ditemukan"}
        sesi = self.get_sesi(sesi_id)
        if not sesi or sesi["status"] != "open":
            return {"ok": False, "msg": "Sesi sudah ditutup"}
        if siswa["kelas"] != sesi["kelas"]:
            return {"ok": False, "msg": f"{siswa['nama']} bukan dari kelas {sesi['kelas']}"}
        jam = __import__('datetime').datetime.now().strftime("%H:%M")
        con = self._conn()
        existing = con.execute(
            "SELECT * FROM absensi_siswa WHERE sesi_id=? AND siswa_id=?", (sesi_id, siswa_id)
        ).fetchone()
        if existing and existing["status"] == "hadir":
            con.close()
            return {"ok": False, "msg": f"{siswa['nama']} sudah absen", "siswa": siswa}
        try:
            con.execute(
                "INSERT OR REPLACE INTO absensi_siswa (sesi_id,siswa_id,tanggal,jam_scan,status,created_at) VALUES (?,?,?,?,?,?)",
                (sesi_id, siswa_id, tanggal, jam, 'hadir', int(time.time()))
            )
            con.commit()
        except Exception as e:
            con.close()
            return {"ok": False, "msg": str(e)}
        con.close()
        return {"ok": True, "msg": f"✅ {siswa['nama']} — Hadir ({jam})", "siswa": siswa}

    def list_absensi_siswa_sesi(self, sesi_id: int) -> list[dict]:
        con = self._conn()
        rows = con.execute("""
            SELECT ab.*, s.nama as siswa_nama, s.nis, s.kelas
            FROM absensi_siswa ab JOIN siswa s ON ab.siswa_id=s.id
            WHERE ab.sesi_id=? ORDER BY ab.jam_scan DESC, s.nama
        """, (sesi_id,)).fetchall()
        con.close()
        return [dict(r) for r in rows]

    def get_rekap_siswa(self, kelas: str, bulan: str) -> list[dict]:
        con = self._conn()
        siswa_list = con.execute(
            "SELECT * FROM siswa WHERE kelas=? AND status='aktif' ORDER BY nama", (kelas,)
        ).fetchall()
        result = []
        for s in siswa_list:
            hadir = con.execute(
                "SELECT COUNT(*) as c FROM absensi_siswa WHERE siswa_id=? AND tanggal LIKE ? AND status='hadir'",
                (s["id"], f"{bulan}%")
            ).fetchone()["c"]
            alpha = con.execute(
                "SELECT COUNT(*) as c FROM absensi_siswa WHERE siswa_id=? AND tanggal LIKE ? AND status='alpha'",
                (s["id"], f"{bulan}%")
            ).fetchone()["c"]
            izin = con.execute(
                "SELECT COUNT(*) as c FROM absensi_siswa WHERE siswa_id=? AND tanggal LIKE ? AND status='izin'",
                (s["id"], f"{bulan}%")
            ).fetchone()["c"]
            total = hadir + alpha + izin
            result.append({**dict(s), "hadir": hadir, "alpha": alpha, "izin": izin,
                           "total": total, "persen": round(hadir/total*100 if total else 0, 1)})
        con.close()
        return result

    def get_rekap_guru(self, guru_id: int, bulan: str) -> dict:
        """Rekap absensi guru per bulan (format bulan: YYYY-MM)"""
        con = self._conn()
        
        hadir = con.execute(
            "SELECT COUNT(*) as c FROM absensi WHERE guru_id=? AND tanggal LIKE ? AND status='hadir'",
            (guru_id, f"{bulan}%")
        ).fetchone()['c']
        
        izin = con.execute(
            "SELECT COUNT(*) as c FROM absensi WHERE guru_id=? AND tanggal LIKE ? AND status IN ('izin','sakit')",
            (guru_id, f"{bulan}%")
        ).fetchone()['c']
        
        alpha = con.execute(
            "SELECT COUNT(*) as c FROM absensi WHERE guru_id=? AND tanggal LIKE ? AND status='alpha'",
            (guru_id, f"{bulan}%")
        ).fetchone()['c']
        
        terlambat = con.execute(
            "SELECT COUNT(*) as c FROM absensi WHERE guru_id=? AND tanggal LIKE ? AND status='terlambat'",
            (guru_id, f"{bulan}%")
        ).fetchone()['c']
        
        con.close()
        
        total = hadir + izin + alpha + terlambat
        persentase = round((hadir / total * 100) if total > 0 else 0, 1)
        
        return {
            "hadir": hadir,
            "izin": izin,
            "alpha": alpha,
            "terlambat": terlambat,
            "total": total,
            "persentase": persentase,
        }
