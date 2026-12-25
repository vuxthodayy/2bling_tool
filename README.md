# 2Bling tool

pyRevit extension for **Revit 2026 (.NET 8, CPython 3)** — GPLv3.

Includes:
- **CAD to Elements Pro** — 11 modes (`Walls` + `WallThicknessPicker` & `Join Wall`, `Doors` + `DoorPlacementPicker`, `Windows` + `WindowPlacementPicker`, `Floors`, `Ceilings`, `Rooms`, `Columns`, `Beams`, `Grids`, `Lines`, `MEP Runs`).
- **Room to Object** — single Undo step (`Floor`, `3D Model Text`, `Finish Wall`, `Ceiling`, `Skirting` by Wall / Railing).

## Install (any drive — works for multiple users)

### Option 1: Git (recommended for updates)
1. Install **Revit 2026**, **pyRevit 7.x**, and **Git for Windows**.
2. Clone to any folder:
   ```powershell
   git clone https://github.com/vuxthodayy/2bling_tool.git "C:\2bling_tool"
   ```
3. Register the extension folder with pyRevit:
   ```powershell
   pyrevit extensions paths add "C:\2bling_tool\pyrevit_ext"
   ```
4. Open/restart Revit 2026 (or click **pyRevit → Reload**).

### Option 2: Direct copy (no Git needed)
Copy `pyrevit_ext\2Bling_tool.extension` directly into:
```text
%APPDATA%\pyRevit\Extensions\2Bling_tool.extension
```
pyRevit loads it automatically on startup.

## Update
```powershell
git pull
```
Then restart Revit 2026 (or **pyRevit → Reload**).

> Logs are written dynamically to `<parent_of_extension>\logs\` when writable, otherwise `%LOCALAPPDATA%\2Bling\logs\`.
