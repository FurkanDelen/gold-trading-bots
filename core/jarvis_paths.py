"""
JARVIS CORE v2.3-FINAL (Hardened) - Central Path Configuration
Tum JARVIS path'leri tek kaynaktan. Kullaniciya ozel hard-code YOK.
"""
import sys
import platform
from pathlib import Path

# ── MINIMUM PYTHON VERSION ───────────────────────────────────────────
MIN_PYTHON = (3, 11)

# ── JARVIS ROOT — bu dosyadan iki seviye yukarı (core/ → JARVIS/) ───
JARVIS_ROOT   = Path(__file__).parent.parent.resolve()

# ── KULLANICI HOME — Path.home() ile dinamik ─────────────────────────
USER_HOME     = Path.home().resolve()
USER_DESKTOP  = USER_HOME / "Desktop"
USER_DOCS     = USER_HOME / "Documents"

# ── JARVIS ALT DİZİNLERİ ─────────────────────────────────────────────
CORE_DIR      = JARVIS_ROOT / "core"
AGENTS_DIR    = JARVIS_ROOT / "agents"
MEMORY_DIR    = JARVIS_ROOT / "memory"
PROJECTS_DIR  = JARVIS_ROOT / "projects"
COMMANDS_DIR  = JARVIS_ROOT / "commands"
LOGS_DIR      = JARVIS_ROOT / "logs"
CONFIG_DIR    = JARVIS_ROOT / "config"
WORKSPACE_DIR = JARVIS_ROOT / "workspace"

# ── MEMORY FILE ──────────────────────────────────────────────────────
MEMORY_FILE   = MEMORY_DIR / "memory.json"

# ── PROJECT INDEX ─────────────────────────────────────────────────────
PROJECT_INDEX = PROJECTS_DIR / "PROJECT_INDEX.md"

# ── REQUIRED DIRS — startup'ta kontrol edilecek ──────────────────────
REQUIRED_DIRS = [
    CORE_DIR, MEMORY_DIR, PROJECTS_DIR,
    LOGS_DIR, CONFIG_DIR, WORKSPACE_DIR,
]


def check_python_version() -> tuple[bool, str]:
    """Python surumu yeterli mi?"""
    v = sys.version_info
    if (v.major, v.minor) < MIN_PYTHON:
        return False, (
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ gerekli. "
            f"Mevcut: {v.major}.{v.minor}.{v.micro}"
        )
    return True, f"Python {v.major}.{v.minor}.{v.micro} OK"


def ensure_dirs() -> list[str]:
    """
    Gerekli dizinleri kontrol et, eksik olanları olustur.
    Olusturulan dizinlerin listesini dondur.
    """
    created = []
    for d in REQUIRED_DIRS:
        if not d.exists():
            try:
                d.mkdir(parents=True, exist_ok=True)
                created.append(str(d))
            except OSError as e:
                raise RuntimeError(
                    f"JARVIS dizini olusturulamadi: {d.name} — {e}"
                ) from e
    return created


def validate_startup() -> dict:
    """
    JARVIS startup validation.
    Dondurulan dict: {ok, errors, warnings, created_dirs}
    Secret, kullanici adi veya tam path loglanmaz.
    """
    errors   = []
    warnings = []
    created  = []

    # 1. Python surumu
    py_ok, py_msg = check_python_version()
    if not py_ok:
        errors.append(py_msg)

    # 2. JARVIS root var mi?
    if not JARVIS_ROOT.exists():
        errors.append("JARVIS_ROOT bulunamadi")

    # 3. Gerekli dizinleri olustur
    try:
        created = ensure_dirs()
    except RuntimeError as e:
        errors.append(str(e))

    # 4. PROJECT_INDEX uyarisi (hata degil)
    if not PROJECT_INDEX.exists():
        warnings.append(
            "projects/PROJECT_INDEX.md bulunamadi — "
            "/scan komutu ile yeniden olusturulabilir"
        )

    # 5. memory.json eksikse uyari (memory modulu zaten init eder)
    if not MEMORY_FILE.exists():
        warnings.append("memory/memory.json bulunamadi — ilk calistirimda otomatik olusturulur")

    return {
        "ok":           len(errors) == 0,
        "python":       py_msg if py_ok else f"HATA: {py_msg}",
        "jarvis_root":  JARVIS_ROOT.name,     # sadece klasor adi, tam path degil
        "errors":       errors,
        "warnings":     warnings,
        "created_dirs": [Path(d).name for d in created],  # sadece klasor adlari
    }