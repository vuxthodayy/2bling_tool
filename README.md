# 2Bling tool (CAD to Revit Workflow)

pyRevit extension for **Revit 2026 (.NET 8, CPython 3)** — based on T3Lab (GPLv3).

Includes:
- **CAD to Elements Pro** (upgraded geometry pairing, Wall Thickness Picker, Join Wall + GapLayerPicker, Doors placement + DoorPlacementPicker)
- **Room to Object** (Finish Floor, 3D Model Text, Inward Finish Wall)

## Setup on another PC

1. Clone this repository (e.g. to `E:\CAD_to_Revit_WF` or `C:\CAD_to_Revit_WF`):
   ```powershell
   git clone <YOUR_GITHUB_REPO_URL>
   ```
2. Register the pyRevit extension folder:
   ```powershell
   pyrevit extensions paths add "<REPO_PATH>\pyrevit_ext"
   ```
3. Restart Revit 2026 (do not use `pyRevit > Reload`).

## Daily sync
- Before working: `git pull`
- After finishing: `git add -A && git commit -m "update" && git push`
