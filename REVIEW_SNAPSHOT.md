# 2Bling tool (`T3Lab_Pro.extension`) — Review Snapshot

> **Ngày tạo:** 2026-12-21 · **Phạm vi:** Chỉ đọc (`E:\CAD_to_Revit_WF\pyrevit_ext\T3Lab_Pro.extension\` & `E:\CAD_to_Revit_WF\tests\`)  
> **Mục tiêu:** Tổng hợp kiến trúc, luồng thao tác, thuật toán/ngưỡng mặc định, bản đồ XAML/UI, kết quả unit test và các điểm cần lưu ý để review tổng thể.  
> **An toàn:** Không chỉnh sửa bất kỳ file mã nguồn, XAML hay test nào; `C:\T3Lab` không tồn tại trên máy.

---

## 1. Tổng quan cấu trúc & Danh sách công cụ

### 1.1. Cây thư mục `T3Lab_Pro.extension`
```text
T3Lab_Pro.extension/
├── extension.json                          # "2Bling tool" (Revit 2026, GPLv3)
├── LICENSE                                 # GPLv3
├── 2Bling tool.tab/
│   ├── Model & Datum.panel/
│   │   └── CADToElementsPro.pushbutton/    # script.py (33 dòng), bundle.yaml (v2.1.0), icon(.dark).png/svg
│   └── Room to Object.panel/
│       └── RoomToObject.pushbutton/        # script.py (85 dòng), bundle.yaml (v3.0.0), icon(.dark).png/svg
└── lib/
    ├── t3pro/                              # Namespace cô lập cho CAD to Elements Pro & Room Ceiling/Skirting
    │   ├── _cpython_bootstrap.py
    │   ├── Snippets/
    │   │   ├── _cad_geometry.py            # 1912 dòng — Thuật toán 2D thuần Python + MODES + Join Wall + Doors
    │   │   ├── _cad_plan.py                # 941 dòng  — Gom nhóm, lọc, lập kế hoạch & mô tả xác nhận
    │   │   ├── _cad_revit.py               # 1894 dòng — Revit API 2026 (.NET 8), Transaction/Warning/Log
    │   │   ├── _room_geometry.py           # 196 dòng  — Thuật toán 2D biên phòng thuần Python (Ceiling/Skirting)
    │   │   ├── _room_revit.py              # 633 dòng  — Revit API 2026 tạo Ceiling & Skirting (Wall/Railing)
    │   │   └── _compat.py, _units.py, ...  # Shims ElementId (.Value), disposing, net_list, units
    │   └── GUI/
    │       ├── CADToElementsDialog.py      # 1487 dòng
    │       ├── WallThicknessPickerDialog.py# 125 dòng
    │       ├── GapLayerPickerDialog.py     # 237 dòng
    │       ├── DoorPlacementPickerDialog.py# 120 dòng
    │       ├── WPF_Base.py, T3Dialog.py
    │       └── Tools/
    │           ├── CADToElements.xaml      # 2694 dòng (1020×680)
    │           ├── WallThicknessPicker.xaml# 1836 dòng (700×480)
    │           ├── GapLayerPicker.xaml     # 1848 dòng (740×500)
    │           └── DoorPlacementPicker.xaml# 1837 dòng (760×490)
    └── bh_*/                               # Namespace cô lập cho Room to Object (Floor / 3D Text / Finish Wall)
        ├── bh_GUI/
        │   ├── RoomToFloorDialog.py        # 648 dòng
        │   └── Tools/RoomToFloor.xaml      # 2074 dòng (940×700)
        └── bh_Snippets/
            ├── finish_floors.py            # 463 dòng
            ├── finish_walls.py             # 345 dòng
            └── room_model_text.py          # 311 dòng
```
*(Ghi chú: `lib/t3pro/` vẫn còn nhiều module kế thừa từ fork T3Lab gốc như `FamilyGen/`, `Intelligence/`, `Services/`, `Pattern/`, `Selection/`, `tracking/` không được 2 nút trên gọi trực tiếp.)*

### 1.2. Bảng tổng hợp công cụ

| Công cụ | Vị trí Ribbon | Namespace | Phiên bản | Số mode / tính năng chính |
| :--- | :--- | :--- | :--- | :--- |
| **CAD to Elements Pro** | `2Bling tool` → `Model & Datum` | `t3pro.*` | `2.1.0` | **10 mode**: `Walls` (+ `WallThicknessPicker` & `Join Wall` + `GapLayerPicker`), `Doors` (+ `DoorPlacementPicker`), `Floors`, `Ceilings`, `Rooms`, `Columns`, `Beams`, `Grids`, `Lines`, `MEP Runs` (`Duct`, `Pipe`, `Cable Tray`, `Conduit`) |
| **Room to Object** | `2Bling tool` → `Room to Object` | `bh_*` + `t3pro.Snippets._room_*` | `3.0.0` | **5 khối tính năng**: `1. Create Floor`, `2. 3D Model Text (Room Name)`, `3. Finish Wall` (+ Join priority với Floor), `4. Ceiling` (+ tùy chọn độ dày), `5. Skirting` (`By Wall` / `By Railing`, trừ cửa) |

---

## 2. Chi tiết Tính năng & Luồng hoạt động (User Workflow)

### 2.1. Sơ đồ luồng tổng thể
```mermaid
flowchart LR
    A["Mở CAD to Elements Pro"] --> B["Chọn CAD Link & Level"]
    B --> C["Chọn mode trên Rail trái"]
    C --> D["Tick CAD Layer bên phải"]
    D --> E{"Mode?"}
    E -->|"Walls"| F["WallThicknessPicker"] --> G["Tạo Wall + (Tùy chọn) Join Wall"]
    E -->|"Doors"| H["DoorPlacementPicker"] --> I["Đặt cửa + 3-pass Facing/Hand + Debug JSON"]
    E -->|"Khác (8 modes)"| J["Confirm dialog"] --> K["1 Transaction tạo element"]
    G --> L["1 Ctrl+Z (TransactionGroup)"]
    I --> L
    K --> L
```

### 2.2. Walls + `WallThicknessPicker`
- **Luồng thao tác:** Chọn CAD & Level → mode `Walls` → chỉnh `MIN/MAX THICKNESS`, `TOP LEVEL` / `HEIGHT` / `BASE OFFSET`, `THICKNESS SNAP`, `Same layer only` → tick layer tường → bấm **`Create Walls`** → mở **`WallThicknessPicker`** (chọn `Select All` / `Clear` / `Standard Only` hoặc tick từng dòng bề dày) → bấm **`Create Z Walls`** → Revit tạo tường (và nối nếu bật `Join Wall after create`) → `Ctrl+Z` 1 lần.
- **Ngưỡng thuật toán (`_cad_geometry.py`):**
  - `TOL = 0.01 ft` (~3 mm), `MERGE_TOL = 0.15 ft` (~46 mm), `perp_tol = 5 mm` (chặn gộp nét trát 15–20 mm).
  - Góc song song mặc định: `angle_deg = 1.0°` (`cos(1°) ≈ 0.99985`).
  - `find_parallel_pairs`: lọc theo vùng **INTERSECTION**, đẩy phần dư vào `leftovers`, lặp `max_passes = 3`, hỗ trợ `same_layer = True`, tách đúng tường đổi bề dày (VD: 200 → 100 mm).
  - `snap_thickness_mm`: mốc chuẩn `[100, 110, 150, 200, 220, 250, 300]` trong `±15 mm`; ngoài vùng làm tròn theo `step_mm` (`10 mm` / `5 mm` / `1 mm`).
  - Mặc định UI: `HEIGHT = 3000 mm`, `BASE OFFSET = 0`, `MIN THICKNESS = 60 mm`, `MAX THICKNESS = 450 mm`, `UNPAIRED THICKNESS = 200 mm`, `Same layer only = True`.
- **Xử lý lỗi / edge case:** Kiểm tra bề dày `WallType` trùng tên lệch `> 1 mm` thì tạo tên mới (không tái dùng nhầm); cảnh báo nếu tổng lớp ngoài của `base_type` lớn hơn `thickness_mm`; ẩn warning qua `CADToElementsWarnings` và báo top 3 mô tả warning.

### 2.3. Join Wall + `GapLayerPicker`
- **2 chế độ chạy:**
  1. **Tự nối sau khi dựng (`chk_wall_auto_join`):** Bọc `create_walls` + `execute_wall_joins` trong **1 `TransactionGroup("T3Lab Pro: CAD to Walls + Join")`** gọi `Assimilate()`.
  2. **Chạy độc lập (`btn_join_existing_walls`):** Ưu tiên tường đang quét chọn trên màn hình; nếu không chọn thì lấy toàn bộ Basic Wall thẳng trên `LEVEL` đang chọn. Ở Smart mode sẽ mở **`GapLayerPicker(mode="run")`** hiển thị số khe chạm thực tế (`inline + corner`) từng layer và nút **`Join X Gaps`** tính lại theo từng cú click.
- **Ngưỡng thuật toán:**
  - `min_gap = 450 mm`, `max_gap = 2500 mm`, `perp_tol = 20 mm`, song song `cos(1.5°)`.
  - `_edges_hit_gap`: chấp nhận cung `ARC` (bán kính `[300 mm, max(1.35*L, 1600 mm)]`), đoạn thẳng nằm lọt trong khe (`<= L + 800 mm` để chặn đường trục dài 20 m đâm ngang), hoặc đoạn ôm dọc khe (chồng `>= min(0.4*L, 300 mm)`).
  - `corner_gaps` chỉ chạy ở chế độ `gap_layers` (Smart) khi bật `Extend corner / T-gaps`, không chạy ở chế độ `any_gap`.
- **Xử lý lỗi / edge case:** Bảo vệ tường đã gắn cửa (`has_inserts`): nếu cả 2 tường có cửa → bỏ qua (`skipped_has_inserts`); nếu 1 tường có cửa → giữ làm `master_id`. Tắt `DisallowWallJoinAtEnd` trước khi xóa tường thừa và kéo dài `master.Location.Curve`, rồi bật lại `AllowWallJoinAtEnd`.

### 2.4. Doors + `DoorPlacementPicker`
- **Luồng thao tác:** Chọn mode `Doors` → chọn riêng **Single**, **Double**, và **Sliding Door Family Type** (khi bật `Also detect sliding doors`) → tick layer cửa → bấm **`Place Doors`** → mở **`DoorPlacementPicker`** (hiển thị loại cửa, bề rộng, raw range, status và số cụm cửa sổ đã lọc bỏ) → bấm **`Place Z Doors`**.
- **Ngưỡng thuật toán:**
  - `MIN LEAF = 450 mm`, `MAX LEAF = 1450 mm`, `max_wall_dist = 200 mm`, `DOOR HEIGHT = 2200 mm`, `SILL = 0 mm`.
  - Cung mở cánh hợp lệ: `55° <= sweep_deg <= 120°`. Khử trùng cung kép trong khoảng cách bản lề `<= 80 mm` & chênh bán kính `<= 80 mm`.
  - Cửa 2 cánh: 2 đầu đóng `p_latch` cách nhau `<= 150 mm`, `dot(hand1, hand2) < -0.5` (hỗ trợ cả 2 cánh lệch như `900+300`).
  - Cửa lùa (`detect_sliding=True`): `min_sliding_mm = 1100`, `max_sliding_mm = 3600`; phân biệt bằng 2 cánh trượt so le (`|perp1 - perp2| >= 15 mm`, dài `35%–70%`) hoặc mũi tên trượt; cụm nét song song chạy suốt `>= 85%` bề rộng bị loại là `possible_window`.
  - `snap_door_width_mm`: `step50` (mặc định), `step10`, `exact`.
  - `facing` và `hand` bất biến qua phép xoay 90° (đã test 16/16 tổ hợp).
- **Xử lý lỗi / edge case:**
  - Tách riêng `sliding_sym`; nếu `None` thì báo `"Skipped (no sliding family)"`, tuyệt đối không fallback sang `single_sym`.
  - **Pre-flight Type validation** với `T3ProSilentRollbackOnError`: thử duplicate/gán kích thước trong transaction ngắn riêng; lỗi (`Can't make type`) sẽ rollback âm thầm, không bật bảng 30 Errors.
  - **3 pha `doc.Regenerate()`:** Đặt toàn bộ cửa → Regen → lật `FacingOrientation` → Regen → lật `HandOrientation` → Regen cuối.
  - **Debug log tự động:** Luôn ghi `E:\CAD_to_Revit_WF\logs\door_run_debug.json` (tọa độ, `wall_dir`, target/actual facing & hand, `mirrored`, `failed_types`, `rejected_arcs`, `skipped_windows`).
  - Bọc trong `TransactionGroup("T3Lab Pro: CAD to Doors")`: `Assimilate()` nếu `created > 0`, ngược lại `RollBack()`.

### 2.5. Room to Object (Floor, 3D Text, Finish Wall, Ceiling & Skirting)
- **Luồng thao tác:** Chọn các Room trong DataGrid (hỗ trợ tìm kiếm / `Select All` / `Select None`) → tick 1 hoặc nhiều khối `1. CREATE FLOOR`, `2. 3D MODEL TEXT`, `3. FINISH WALL`, `4. CEILING`, `5. SKIRTING` → bấm **`Create Objects`** → Revit tạo tuần tự, chọn toàn bộ đối tượng mới trên màn hình và hiện `TaskDialog` tóm tắt.
- **Thông số mặc định:**
  - Floor: `HEIGHT OFFSET = 0 mm`, `Structural = False`, `Use Room Finish Location = True`.
  - 3D Model Text: `HOST OFFSET = 0 mm`, `TEXT SIZE = 300 mm`, `DEPTH = 30 mm`.
  - Finish Wall: `BASE OFFSET = 0 mm`, `TOP CONSTRAINT = Unconnected`, `HEIGHT = 3000 mm`, `TOP OFFSET = 0 mm`, `JOIN PRIORITY = Floor cuts Wall`.
  - Ceiling: `CEILING OFFSET = 2700 mm`, `Apply thickness = False`, `THICKNESS = 100 mm`.
  - Skirting: `By Wall` (`HEIGHT = 100 mm`, `BASE OFFSET = 0 mm`, `Join with host wall = False`) hoặc `By Railing` (`BASE OFFSET = 0 mm`); dùng chung `Skip door openings = True`.
- **Xử lý lỗi / edge case:**
  - **Trừ cửa (`_room_geometry.py`):** Chiếu tâm/bề rộng `OST_Doors` trên tường chủ vào đoạn biên phòng (`max_perp = wall.Width/2 + 350 mm`), cắt bỏ phần cửa và loại đoạn vụn `< 30 mm`.
  - **Offset vào trong lòng phòng:** Dùng `offset_segment_inward` theo chiều vòng biên và **xác minh lại bằng `room.IsPointInRoom`** (an toàn cả với lỗ cột/hộp kỹ thuật CW bên trong Room).
  - **Không làm thay đổi diện tích Room:** Mọi tường Skirting đều đặt `WALL_ATTR_ROOM_BOUNDING = 0`.
  - **TransactionGroup:** Ceiling + Skirting bọc chung trong `DB.TransactionGroup(doc, "T3Lab Pro: Room to Elements")` với `Assimilate()` (`Ctrl+Z` 1 lần).
  - **Độ dày trần:** Nếu `apply_thickness=True`, tự tìm/duplicate `CeilingType`, chỉnh `CompoundStructure.SetLayerWidth` dưới `T3ProRoomSilentRollback`. Nếu lỗi sẽ rollback âm thầm, giữ Type gốc và ghi chú ở báo cáo cuối.

### 2.6. Các mode khác trong `CAD to Elements Pro`
- **Floors / Ceilings:** Nối cạnh kín (`chain_loops`, hỗ trợ cung `ARC` qua `_circumcenter`), lồng lỗ (`nest_loops`), hỗ trợ `Parts (DirectShape)`. Mặc định: Floor offset `0`, part thickness `200`; Ceiling offset `2700`, part thickness `25`.
- **Rooms:** Gộp/khử trùng đoạn trước khi vẽ Room Separation Lines (`plan_room`), tạo Room tại tâm vùng kín, mặc định tên `"Room"`, bỏ qua vùng đã có Room.
- **Columns:** Đọc hình chữ nhật & tròn (`100–3000 mm`), hỗ trợ `Keep inner core (smallest)` để bỏ lớp trát bọc cột, xoay theo CAD, tùy chọn `Top Level` / `HEIGHT = 3000`.
- **Beams:** Ghép cặp song song (`MIN WIDTH = 50`, `MAX WIDTH = 1500`), `TOP OFFSET = -50`, tra chiều cao chuẩn `beam_height_for_width`.
- **Grids:** Gộp trục rời, đánh số `1,2,3` (dọc, trái→phải) và `A,B,C` (ngang, dưới→trên, bỏ I/O), `EXTEND ENDS = 0`, `MIN LENGTH = 1000`.
- **Lines:** Sao chép nét sang Model Lines hoặc Detail Lines theo Line Style.
- **MEP Runs:** 4 loại (`Duct` 300×250 @2800, `Pipe` Ø100 @2600, `Cable Tray` 300×100 @2700, `Conduit` Ø25 @2700), hỗ trợ `Auto elbow fittings`.

---

## 3. Bản đồ Giao diện (UI/UX & XAML Breakdown)

### 3.1. Các cửa sổ XAML

| Cửa sổ | File XAML | Kích thước (`Min`) | Bố cục chính |
| :--- | :--- | :--- | :--- |
| **CAD to Elements Pro** | `t3pro/GUI/Tools/CADToElements.xaml` | `1020 × 680` (`1000 × 640`) | TitleBar → Rail trái (10 mode) + Cột giữa (CAD/Level + Card Options có `ScrollViewer`) + Cột phải (`grid_layers` + Search + `Hide empty` + AI Select) → Footer (ProgressBar, `Rescan`, `btn_run`) |
| **WallThicknessPicker** | `t3pro/GUI/Tools/WallThicknessPicker.xaml` | `700 × 480` (`640 × 420`) | Header tóm tắt → Toolbar (`Select All`, `Clear`, `Standard Only`) → DataGrid 5 cột → Footer (`Cancel`, `Create Z Walls`) |
| **GapLayerPicker** | `t3pro/GUI/Tools/GapLayerPicker.xaml` | `740 × 500` (`660 × 420`) | Header tóm tắt → Toolbar (`txt_search`, `chk_only_in_gaps`, `Select All`, `Clear`, `Auto (Doors/Win)`) → DataGrid 5 cột → Footer (`Cancel`, `Apply Selection` / `Join X Gaps`) |
| **DoorPlacementPicker** | `t3pro/GUI/Tools/DoorPlacementPicker.xaml` | `760 × 490` (`660 × 420`) | Header tóm tắt (có `skipped_windows`) → Toolbar (`Select All`, `Clear`, `Valid Families Only`) → DataGrid 5 cột → Footer (`Cancel`, `Place Z Doors`) |
| **Room to Object** | `bh_GUI/Tools/RoomToFloor.xaml` | `940 × 700` (`780 × 540`) | TitleBar → Thanh Search + `Select All/None` → Trái: `room_datagrid` · Phải (rộng `300 px`): `ScrollViewer` chứa 5 Card (`1..5`) + nút `Create Objects` → Footer (Copyright, Status, ProgressBar/Pause/Stop) |

### 3.2. Danh sách control chính & Quy tắc động (`IsEnabled` / `Visibility`)
- **`CADToElements.xaml`:**
  - Chuyển mode trên Rail → đổi `Visibility` của `opt_<key>` (`opt_wall`, `opt_door`, `opt_floor`, `opt_ceiling`, `opt_room`, `opt_column`, `opt_beam`, `opt_grid`, `opt_lines`, `opt_mep`).
  - `Walls`: `rb_wall_part_mode` chuyển sang DirectShape (`cmb_wall_part_category`); `cmb_wall_top_level` != `Unconnected` đổi nhãn ô `lbl_wall_height` thành `TOP OFFSET`; `chk_wall_join_corners` chỉ bật ở chế độ `gap_layers` (Smart).
  - `Doors`: `cmb_door_sliding_type` chỉ bật `IsEnabled` khi `chk_door_detect_sliding` được tick.
  - `MEP Runs`: 4 RadioButton (`rb_mep_duct/pipe/tray/conduit`) cập nhật nhãn `lbl_mep_type`, `lbl_mep_width`, `lbl_mep_height`, `btn_run`.
- **`RoomToFloor.xaml`:**
  - `cmb_wall_top_constraint`: khi `Unconnected` → bật `txt_wall_height`, khóa `txt_wall_top_offset`; khi chọn Level → đảo ngược.
  - `chk_ceiling_apply_thickness`: bật/tắt `txt_ceiling_thickness`.
  - `rb_skirting_wall` / `rb_skirting_railing`: ẩn/hiện mượt giữa `pnl_skirting_wall` và `pnl_skirting_railing`.
- **Picker dialogs (`WallThicknessPicker`, `GapLayerPicker`, `DoorPlacementPicker`):** Nút chính tự cập nhật số lượng (`Create Z Walls`, `Join X Gaps`, `Place Z Doors`) và tự disable khi số lượng chọn `== 0`.

### 3.3. Nhận xét UI/UX (chỗ chật chội / cần cuộn / lặp)
1. **Cột phải của `RoomToFloor.xaml` rộng `300 px` khá chật** khi nhét đủ 5 card (`Floor`, `3D Text`, `Finish Wall`, `Ceiling`, `Skirting`) → người dùng phải cuộn dọc khá nhiều; card `3D Model Text` đặt 3 TextBox cạnh nhau trên `300 px` khiến nhãn `"HOST OFFSET (MM)"` có thể bị chật.
2. **Nhãn đơn vị hardcode `(MM)` trong `RoomToFloor.xaml`**: chỉ `lbl_offset` của Floor đổi theo `project_length_unit`, còn các nhãn của Wall/Ceiling/Skirting/3D Text ghi cứng `(MM)` dù dự án có thể là imperial (`ft-in`).
3. **Thao tác lặp ở `RoomToObject`:** `chk_room_finish` nằm trong card `1. CREATE FLOOR` nhưng lại chi phối ngầm cả `3. FINISH WALL` và `5. SKIRTING` (dễ gây hiểu nhầm nếu tắt `Create Floor`).
4. **Card `opt_wall` trong `CADToElements.xaml`** gộp cả thông số tạo tường lẫn khối `Join Wall` nên cần cuộn nội bộ ở kích thước mặc định `1020×680`.

---

## 4. Tình trạng đồng bộ & Chất lượng kỹ thuật

### 4.1. Kết quả Unit Test (`CPY3123\python.exe`)
- `E:\CAD_to_Revit_WF\tests\test_t3pro_room_to_elements.py`: **6/6 PASS** (`0.059s`, exit `0`)
  - `test_1_subtract_openings_from_segments`, `test_2_offset_segment_inward`, `test_3_chain_segments_to_polylines`, `test_4_namespace_isolation`, `test_5_xaml_and_dialog_bindings`, `test_6_no_integer_value_in_room_revit`.
- `E:\CAD_to_Revit_WF\tests\test_t3pro_cad_to_elements.py`: **24/24 PASS** (`0.158s`, exit `0`)
  - Bao phủ namespace isolation, nét trát 20 mm, `same_side`, `perp_tol=5 mm`, `INTERSECTION` + `leftovers`, `same_layer`, `snap_thickness_mm`, `WallThicknessPicker`, `analyze_layers_in_gaps` + chặn đường trục 20 m, `has_inserts`, nối dây chuyền 3 tường + góc L/T, `Doors` 1/2 cánh + dedupe, bất biến 16 tổ hợp `facing`/`hand`, lọc cửa sổ vs cửa lùa so le, không fallback `sliding_sym`.
- **Tổng cộng: 30/30 PASS.**

### 4.2. Kiểm tra rủi ro kỹ thuật (Static Scan)

| File | Số dòng | `.IntegerValue` | Đường dẫn hardcode | `except:` trần | `except Exception` | Bare import (`GUI`/`Snippets`...) |
| :--- | ---: | :--- | :--- | ---: | ---: | :--- |
| `_cad_geometry.py` | 1912 | `[]` | `[]` | 0 | 0 | `[]` |
| `_cad_plan.py` | 941 | `[]` | `[]` | 0 | 9 | `[]` |
| `_cad_revit.py` | 1894 | `[]` | `E:\CAD_to_Revit_WF\logs\door_run_debug.json` | 0 | 83 | `[]` |
| `_room_geometry.py` | 196 | `[]` | `[]` | 0 | 0 | `[]` |
| `_room_revit.py` | 633 | `[]` | `[]` | 0 | 41 | `[]` |
| `CADToElementsDialog.py` | 1487 | `[]` | `[]` | 0 | 17 | `[]` |
| `RoomToFloorDialog.py` | 648 | `[]` | `[]` | 0 | 22 | `[]` |
| `finish_floors.py` | 463 | `[]` | `[]` | 0 | 9 | `[]` |
| `finish_walls.py` | 345 | `[]` | `[]` | 0 | 12 | `[]` |
| `room_model_text.py` | 311 | `[]` | `E:\CAD_to_Revit_WF\projects\room_text_debug.log` | 0 | 9 | `[]` |

- **Revit 2026 (.NET 8):** 0 vị trí dùng `.IntegerValue` trong toàn bộ module hoạt động.
- **Cô lập namespace:** 0 bare import trong các module hoạt động; `t3pro.*` và `bh_*` không làm bẩn `sys.modules`.

---

## 5. Danh sách điểm bất hợp lý / hạn chế tự phát hiện

1. **Đường dẫn debug log bị hardcode ổ `E:\`:** `_cad_revit.py` ghi `E:\CAD_to_Revit_WF\logs\door_run_debug.json` và `room_model_text.py` ghi `E:\CAD_to_Revit_WF\projects\room_text_debug.log`. Trên máy 2 nếu ổ `E:` không tồn tại sẽ không xuất được log (hoặc lỗi bị nuốt).
2. **`bundle.yaml` của `Room to Object` chưa cập nhật mô tả:** vẫn ghi `"Create 3 objects from Rooms"` dù đã có 5 tính năng (thiếu Ceiling & Skirting).
3. **`RoomToFloor.xaml` không đồng nhất đơn vị:** chỉ `Floor` dùng `project_length_unit`, còn `Finish Wall`, `Ceiling`, `Skirting`, `3D Text` đều parse `float(...)` trực tiếp theo mm và ghi cứng `(MM)`.
4. **`chk_room_finish` đặt trong card Floor nhưng dùng chung cho Wall & Skirting:** nếu người dùng tắt Floor để chỉ chạy Skirting, khó biết checkbox này vẫn đang ảnh hưởng tới biên phòng.
5. **Số lượng `except Exception:` nuốt lỗi khá cao:** `_cad_revit.py` (83), `_room_revit.py` (41), `RoomToFloorDialog.py` (22) — có thể che mất nguyên nhân gốc khi debug trong Revit live.
6. **Không có `TransactionGroup` chung cho toàn bộ `RoomToObject`:** `Floor` + `Finish Wall` + `3D Model Text` chạy qua generator riêng (`bh_Snippets`), trong khi `Ceiling` + `Skirting` chạy trong 1 `TransactionGroup` riêng (`_room_revit.py`). Nếu bật cả 5 tính năng, người dùng sẽ phải `Ctrl+Z` nhiều hơn 1 lần để hoàn tác hết.
7. **Thư mục `lib/t3pro/` mang theo nhiều mã nguồn thừa từ fork T3Lab gốc** (`FamilyGen/`, `Intelligence/`, `Services/`, `Pattern/`, `Selection/`, `tracking/`) làm nặng repo Git và khó rà soát phạm vi thực sự đang chạy.
8. **Chưa có live Revit integration test:** 30/30 test hiện tại kiểm chứng thuật toán thuần Python, cô lập namespace và XAML; hành vi thực tế của `Railing.Create`, `CompoundStructure.SetLayerWidth` và `flipFacing`/`flipHand` vẫn cần xác nhận trên model Revit 2026 thật.
9. **Tên `RoomToObject` và `RoomToFloor` chưa đồng bộ hoàn toàn:** file dialog/XAML vẫn mang tên cũ `RoomToFloorDialog.py` / `RoomToFloor.xaml` dù nút ngoài ribbon là `Room to Object`.

---

## 6. Phụ lục: Chữ ký hàm chính

### 6.1. `lib/t3pro/Snippets/_cad_geometry.py` (1912 dòng)
- `def mm(value_mm)` — Millimetres -> feet.
- `def to_mm(value_ft)` — Feet -> millimetres.
- `def merge_collinear(segs, gap_tol=MERGE_TOL, parallel_tol=None, long_gap_tol=None, perp_tol=None, angle_deg=1.0)` — Gộp đoạn thẳng hàng có hở dọc `<= long_gap_tol` và lệch ngang `<= perp_tol`.
- `def snap_thickness_mm(raw_mm, mode='standard', step_mm=10)` — Quy chuẩn bề dày tường về mốc chuẩn/bội số/1 mm.
- `def find_parallel_pairs(segs, max_sep=MAX_WALL_THICKNESS, min_sep=TOL, min_overlap=0.2, same_side_tol=None, same_layer=False, angle_deg=1.0, max_passes=3)` — Ghép cặp nét song song, tách phần dư theo vùng giao (`INTERSECTION`).
- `def chain_loops(edges, tol=TOL)` — Nối cạnh rời `L`/`A` thành vòng biên kín.
- `def nest_loops(polys)` — Phân nhóm vòng ngoài và danh sách lỗ trong.
- `def room_points(polys, min_area=None, min_width=None)` — Tìm điểm đặt Room bên trong từng vùng kín.
- `def filter_footprints(footprints, min_mm=FOOTPRINT_MIN_MM, max_mm=FOOTPRINT_MAX_MM, center_tol=None, keep_mode='largest')` — Lọc tiết diện cột (`largest`/`smallest`).
- `def collapse_axis_lines(segs, min_len=0.0, angle_tol=math.radians(0.5), offset_tol=TOL * 3)` — Gom nét trục đứt đoạn thành 1 trục.
- `def name_grids(lines, start_number=1, start_letter='A')` — Đánh tên lưới trục số/chữ.
- `def find_wall_gap_candidates(walls_data, min_gap=None, max_gap=None, perp_tol=None, extend_corners=True)` — Tìm khe nối thẳng hàng & góc L/T giữa các tường.
- `def analyze_layers_in_gaps(walls_data, layers_edges_map, min_gap=None, max_gap=None, perp_tol=None, extend_corners=True)` — Đếm số khe mỗi CAD layer chạm vào.
- `def plan_wall_joins(walls_data, mode='gap_layers', gap_edges=None, min_gap=None, max_gap=None, perp_tol=None, extend_corners=True)` — Lập kế hoạch gộp dây chuyền & kéo góc tường.
- `def snap_door_width_mm(raw_mm, mode='step50')` — Làm tròn bề rộng cửa (`step50`/`step10`/`exact`).
- `def detect_doors_from_cad(walls_data, door_arcs, door_segments=None, min_leaf_mm=450.0, max_leaf_mm=1450.0, max_wall_dist=None, snap_mode='step50', detect_sliding=False, min_sliding_mm=1100.0, max_sliding_mm=3600.0)` — Nhận diện cửa 1 cánh, 2 cánh, cửa lùa (loại cửa sổ).

### 6.2. `lib/t3pro/Snippets/_cad_plan.py` (941 dòng)
- `def group_wall_items_by_thickness(doc, items, base_type, match, snap_mode='standard', step_mm=10, fmt=mm_text)` — Gom tường theo độ dày sau snap cho `WallThicknessPicker`.
- `def filter_wall_items(groups, selected_keys)` — Lọc tường theo các nhóm đã tick.
- `def auto_detect_gap_layers(all_layers)` — Tự chọn layer cửa/cửa sổ (loại dim/text/hatch).
- `def build_layers_edges_map(layers_dict)` — Chuyển `LayerGeom` thành map edge không rỗng.
- `def collect_gap_edges(layers_dict, selected_layer_names)` — Gộp toàn bộ edge từ các gap layer đã chọn.
- `def group_door_items(doc, candidates, single_sym, double_sym, sliding_sym=None, height_mm=2200, match_width=True, fmt=mm_text)` — Gom cửa theo `(kind, width_mm)` cho `DoorPlacementPicker`.
- `def filter_door_items(groups, selected_keys)` — Lọc cửa theo nhóm đã tick.
- `def plan_wall(...)`, `plan_floor(...)`, `plan_ceiling(...)`, `plan_room(...)`, `plan_column(...)`, `plan_beam(...)`, `plan_grid(...)`, `plan_lines(...)`, `plan_mep(...)` — Lập `Plan` xác nhận & callback thực thi cho từng mode.

### 6.3. `lib/t3pro/Snippets/_cad_revit.py` (1894 dòng)
- `class CADToElementsWarnings(DB.IFailuresPreprocessor)` — Xóa & thống kê warning Revit.
- `class T3ProSilentRollbackOnError(DB.IFailuresPreprocessor)` — Rollback âm thầm khi gặp Error lúc kiểm chứng Family Type cửa.
- `def run_transaction(doc, name, body, result)` — Chạy 1 transaction, rollback nếu `created <= 0`.
- `def scan_cad(doc, cad_instance)` — Đọc hình học 2D theo layer từ CAD Link/Import.
- `def create_walls(doc, items, level, base_type, height_ft, base_offset_ft, structural, match_thickness, progress=None, top_level=None, top_offset_ft=0.0)` — Tạo tường Basic (hỗ trợ `Top Level` & `Top Offset`).
- `def extract_wall_records(doc, walls)` — Trích dict tường thẳng Basic kèm `has_inserts`.
- `def collect_walls_for_join(doc, uidoc, level)` — Lấy tường đang chọn hoặc toàn bộ tường thẳng trên level.
- `def execute_wall_joins(doc, join_plan, progress=None)` — Thực thi gộp & kéo góc tường trong 1 transaction.
- `def create_doors(doc, items, level, single_sym, double_sym, sliding_sym=None, height_ft=None, sill_ft=0.0, match_width=True, auto_flip=True, invert_hand=False, skip_existing=True, progress=None, debug_context=None)` — Đặt cửa với preflight type validation, 3-pass `Regenerate` và xuất `door_run_debug.json`.
- `def create_parts(...)`, `create_floors(...)`, `create_ceilings(...)`, `create_rooms(...)`, `create_columns(...)`, `create_beams(...)`, `create_grids(...)`, `create_lines(...)`, `create_mep_runs(...)` — Thực thi tạo element cho các mode còn lại.

### 6.4. `lib/t3pro/Snippets/_room_geometry.py` (196 dòng)
- `def mm(val_mm)` / `def to_mm(val_ft)` — Đổi đơn vị mm ↔ feet.
- `def loop_signed_area(points)` / `def loop_is_ccw(points)` — Kiểm tra chiều vòng biên 2D.
- `def project_opening_to_segment(p0, p1, center_xy, width_ft, max_perp_ft=2.0)` — Chiếu khoảng cửa lên đoạn biên.
- `def subtract_openings_from_segments(segments, door_intervals, tol_ft=0.05)` — Trừ khoảng cửa khỏi đoạn biên (bỏ đoạn `< 30 mm`).
- `def offset_segment_inward(p0, p1, offset_ft, is_ccw=True)` — Dịch đoạn biên vào trong lòng phòng.
- `def chain_segments_to_polylines(segments, tol_ft=0.01)` — Nối các đoạn sau khi cắt cửa thành polyline liên tục.

### 6.5. `lib/t3pro/Snippets/_room_revit.py` (633 dòng)
- `class T3ProRoomElementWarnings` / `class T3ProRoomSilentRollback` — Xử lý warning & rollback âm thầm khi chỉnh `CeilingType`.
- `def get_ceiling_types(doc)` / `def get_railing_types(doc)` — Thu thập `CeilingType` và `RailingType`.
- `def create_room_ceilings(doc, rooms, ceiling_type, height_offset_ft, thickness_ft=None, apply_thickness=False)` — Tạo trần theo biên Room (có tùy chọn duplicate đổi độ dày).
- `def create_room_skirting_walls(doc, rooms, wall_type, height_ft, base_offset_ft=0.0, skip_doors=True, join_host=False, use_finish=True)` — Tạo len chân tường bằng `Wall` (`WALL_ATTR_ROOM_BOUNDING = 0`).
- `def create_room_skirting_railings(doc, rooms, railing_type, base_offset_ft=0.0, skip_doors=True, use_finish=True)` — Tạo len chân tường bằng `Railing.Create`.
- `def run_room_ceiling_and_skirting(doc, rooms, ceiling_opts=None, skirting_opts=None)` — Bọc Ceiling + Skirting trong 1 `TransactionGroup`.
