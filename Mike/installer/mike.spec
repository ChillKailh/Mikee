# -*- mode: python ; coding: utf-8 -*-
import os

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
MIKE_SRC = os.path.join(ROOT, "mike")

a = Analysis(
    [os.path.join(MIKE_SRC, "mike.py")],
    pathex=[MIKE_SRC],
    binaries=[],
    datas=[
        (os.path.join(MIKE_SRC, "ui.html"), "."),
        (os.path.join(MIKE_SRC, "overlay.html"), "."),
        (os.path.join(MIKE_SRC, "quick.html"), "."),
        (os.path.join(ROOT, "installer", "mike_setup.py"), "installer"),
    ],
    hiddenimports=[
        "workspace_store",
        "workspace_bridge",
        "attachments",
        "checkpoints",
        "performance",
        "hooks",
        "activity",
        "multi_agent",
        "computer_control",
        "chrome_control",
        "vision",
        "agent_orchestrator",
        "study_engine",
        "mike_helpers",
        "catalog_presets",
        "issue_watcher",
        "pc_modes",
        "hotkey_ptt",
        "calendar_store",
        "recording_studio", "office_tools", "code_patcher", "mike_tg_photo", "mike_doc_ops", "git_worktree", "study_cards",
        "pattern_learner",
        "telegram_bridge",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Mike",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    name="Mike",
)
