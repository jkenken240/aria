# PyInstaller spec for the ARIA engine sidecar (one folder build).
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hidden = (collect_submodules("engine") + collect_submodules("brain") + collect_submodules("uvicorn")
          + ["anthropic", "yaml", "httpx", "pypdf", "openpyxl", "ezdxf", "dotenv", "multipart", "cryptography"])
hidden = [h for h in hidden if ".tests" not in h]
datas = [
    ("engine/codes/profiles/*.json", "engine/codes/profiles"),
    ("engine/playbook/*.yaml", "engine/playbook"),
    ("sample_data/*", "sample_data"),
    ("knowledge/sources.json", "knowledge"),
] + collect_data_files("ezdxf")

a = Analysis(["engine_entry.py"], pathex=["."], hiddenimports=hidden, datas=datas,
             excludes=["tkinter", "matplotlib", "pytest", "IPython", "PIL"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="aria-engine", console=False, debug=False,
          upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="aria-engine")
