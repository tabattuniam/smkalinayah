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
        
        con.commit()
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
    
    def save_absensi(self, guru_id: int, tanggal: str, jam_masuk: str, jam_keluar: str, status: str, keterangan: str = ""):
        con = self._conn()
        try:
            con.execute("""
            INSERT INTO absensi (guru_id, tanggal, jam_masuk, jam_keluar, status, keterangan, created_at)
            VALUES (?,?,?,?,?,?,?)
            """, (guru_id, tanggal, jam_masuk, jam_keluar, status, keterangan, int(time.time())))
        except sqlite3.IntegrityError:
            # Update jika sudah ada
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
