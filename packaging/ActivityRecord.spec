# PyInstaller 설정: launcher.py 를 시작점으로, 파이썬까지 통째로 넣은 폴더(dist/ActivityRecord)를 만든다.
#   pyinstaller packaging/ActivityRecord.spec --noconfirm
# static 폴더(로고 · 곰 그림 · 글꼴 서울남산체)를 모두 넣는다. 글꼴을 빼려면 EXCLUDE_FONTS=1 로 빌드한다
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).parent
include_fonts = os.getenv("EXCLUDE_FONTS") != "1"

datas = []
for path in (ROOT / "static").rglob("*"):
    if path.is_file() and (include_fonts or "fonts" not in path.parts):
        datas.append((str(path), str(path.parent.relative_to(ROOT))))
binaries, hiddenimports = [], ["app", "setup_wizard", "extract_keywords", "share", "segno", "olefile", "pystray._win32"]
for pkg in ("kiwipiepy", "kiwipiepy_model", "pypdfium2", "pypdfium2_raw"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
datas += collect_data_files("docx")
datas += collect_data_files("pptx")

a = Analysis([str(ROOT / "launcher.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports,
             excludes=["torch", "easyocr", "sentence_transformers", "transformers", "tkinter", "matplotlib"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ActivityRecord", console=False,
          icon=str(ROOT / "packaging" / "app.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="ActivityRecord")
