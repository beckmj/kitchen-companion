from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)
webview_data, webview_binaries, webview_imports = collect_all("webview")

analysis = Analysis(
    [str(root / "desktop_launcher.py")],
    pathex=[str(root / "src")],
    datas=webview_data + [
        (str(root / "src" / "mealplanner" / "desktop_ui"), "mealplanner/desktop_ui"),
        (str(root / "src" / "mealplanner" / "agents" / "agent_planner.md"), "mealplanner/agents"),
    ],
    binaries=webview_binaries,
    hiddenimports=webview_imports,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [], exclude_binaries=True,
    name="MealPlanner", console=False,
)
collection = COLLECT(
    exe, analysis.binaries, analysis.datas,
    name="MealPlanner",
)
