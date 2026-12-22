# T3Lab Lite — Danh mục & Phân tích Công cụ Chi tiết

> **Nguồn đọc (chỉ đọc):** `C:\Users\vu_truongtho\AppData\Roaming\pyRevit\Extensions\T3LabLite.extension` (bản cục bộ sẵn có, không cần clone tạm)  
> **Phạm vi quét:** `README.md`, `docs/features.md`, toàn bộ `6` panel và **`51` pushbutton** trong `T3Lab.tab/`, kèm phân tích sâu mã nguồn & XAML của 6 công cụ `Views & Sheets`.  
> **An toàn:** Không chỉnh sửa `E:\CAD_to_Revit_WF\pyrevit_ext\T3Lab_Pro.extension\` và không chạm vào `C:\T3Lab`.

---

## 1. Bảng tổng quan toàn bộ 51 công cụ theo từng Panel

| Panel | Tên Tool | Tóm tắt 1 dòng | Cần AI/MCP hay thuần local | Độ hữu ích cho mô hình & bản vẽ |
| :--- | :--- | :--- | :--- | :--- |
| **Views & Sheets** | **SheetGen** | Tạo hàng loạt Floor Plan, Ceiling Plan, Interior Elevation và dàn lên Sheet từ danh sách Room | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Views & Sheets** | **ManaSheets** | Quản lý Sheet tập trung: lọc, đồng bộ Excel, xếp View lên Sheet, ViewSheet Sets, đổi số hàng loạt | Thuần local *(có AI badge tùy chọn)* | ⭐⭐⭐⭐⭐ Rất cao |
| **Views & Sheets** | **ManaViews** | Quản lý View & View Template: lọc, duplicate, xóa view thừa, đổi tên hàng loạt, xuất/nhập Excel | Thuần local *(có AI badge tùy chọn)* | ⭐⭐⭐⭐⭐ Rất cao |
| **Views & Sheets** | **CropSync** | Đồng bộ hình dạng Crop Region (kể cả sketch không chữ nhật), trạng thái bật/tắt & Annotation Crop giữa các View | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Views & Sheets** | **BatchOut** | Xuất hàng loạt Sheet/View ra PDF, DWG, DWF, DGN, NWC/NWD, IFC, IMG kèm Profile & báo cáo Excel/CSV | Thuần local *(kết nối AI optional)* | ⭐⭐⭐⭐⭐ Rất cao |
| **Views & Sheets** | **PDF Import** | Nạp từng trang PDF vào danh sách View theo thứ tự (1 trang/view hoặc tất cả vào 1 view), chọn DPI | Thuần local | ⭐⭐⭐⭐ Cao |
| **Model & Datum** | **CAD to Elements** | *Đã có trong `2Bling tool` (đã nâng cấp thêm WallThicknessPicker, Join Wall, Doors, Windows)* | Thuần local | ✅ Đã có |
| **Model & Datum** | **Room To Floor** | *Đã có trong `2Bling tool` (đã nâng cấp thành Room to Object: Floor, 3D Text, Finish Wall, Ceiling, Skirting)* | Thuần local | ✅ Đã có |
| **Model & Datum** | **DatumSync** | Đồng bộ 2D extents, ẩn/hiện bubble và leader của Grid & Level từ Active View sang các View khác | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Model & Datum** | **Door Threshold** | Tạo sàn ngưỡng cửa (threshold floor) dưới chân cửa đi theo đúng bề rộng lỗ mở & bề dày tường chủ | Thuần local | ⭐⭐⭐⭐ Cao |
| **Model & Datum** | **Tile Layout** | Wizard 3 bước lát gạch theo biên sàn: trích biên → chọn mẫu gạch → chọn phương án bố trí | Thuần local | ⭐⭐⭐ Trung bình |
| **Model & Datum** | **Auto Join** | Tự động Join Geometry hàng loạt theo bảng quy tắc ưu tiên cắt giữa các Category (Shift+Click chạy nhanh) | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Model & Datum** | **Split Elements** | Cắt Wall, Column, Floor theo các Level đã chọn, giữ nguyên tham số | Thuần local | ⭐⭐⭐⭐ Cao |
| **Model & Datum** | **Wall Cut Profile** | Đục lỗ mở tường tự động tại vị trí ống gió, ống nước, máng cáp, dầm, cột (cả model hiện tại lẫn Link) | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Model & Datum** | **Auto Adj Base Offset** | Tự tính lại Base/Top Offset khi đổi Level Constraint để giữ nguyên cao độ 3D tuyệt đối | Thuần local | ⭐⭐⭐⭐ Cao |
| **Model & Datum** | **Point Cloud to Model** | Wizard Scan-to-BIM tự nhận diện tường, sàn, trần, cửa, cột, cầu thang, mái từ Point Cloud | Thuần local | ⭐⭐⭐ Tùy dự án |
| **Model & Datum** | **Image to Drafting** | Tạo Drafting View và chèn ảnh từ ổ cứng / Clipboard (Ctrl+V), chuyển ảnh/PDF sang detail lines | Thuần local | ⭐⭐⭐ Trung bình |
| **Model & Datum** | **Property Line** | Vẽ ranh đất từ tọa độ / địa chỉ (gọi dịch vụ bản đồ / Lightbox) | Cần mạng *(ngoài Revit)* | ⭐⭐ Thấp (phụ thuộc vùng) |
| **Model & Datum** | **Text to Element** | Gán nội dung Text Note vào tham số đối tượng bị chồng BoundingBox trên Active View | Thuần local | ⭐⭐⭐⭐ Cao |
| **Annotation & Data** | **Auto Dimension** | Tự động kéo chuỗi Dimension cho tường, cột, cửa, thang máy, lưới trục trên view đang mở hoặc chọn | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Annotation & Data** | **ManaAnno** | Tìm, lọc, xóa, đổi tên hàng loạt Dimension & Text Note; chỉnh prefix/suffix/above/below/override Dim | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Annotation & Data** | **ManaDWG** | Liệt kê, đổi tên, xóa các CAD Import / CAD Link từ 1 bảng duy nhất | Thuần local | ⭐⭐⭐⭐ Cao |
| **Annotation & Data** | **ManaSelect** | Cây đếm toàn bộ đối tượng (Category > Family > Type): tick để Select, Zoom, Isolate, Hide, Export CSV, Delete | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Annotation & Data** | **ManaSched** | Đồng bộ 2 chiều Excel / Google Sheets ↔ Schedule / Drafting View / Legend | Thuần local *(GSheet cần mạng)* | ⭐⭐⭐⭐⭐ Rất cao |
| **Annotation & Data** | **ManaPara** | Chuyển Project/Shared Parameter giữa file, copy giá trị tham số theo quy tắc, Text Note → Param | Thuần local | ⭐⭐⭐⭐ Cao |
| **Annotation & Data** | **ManaContains** | Tìm đối tượng nằm trong Room/Area/Space/Zone/Mass/Scope Box để gán hoặc tổng hợp tham số | Thuần local | ⭐⭐⭐⭐ Cao |
| **Annotation & Data** | **Make Pattern** | Studio vẽ hatch vector trực quan (Model/Drafting), preview lát mặt rộng, tạo Fill Pattern / xuất `.pat` | Thuần local | ⭐⭐⭐⭐ Cao |
| **Annotation & Data** | **IFC-SG Suite** | Gán Subtype IFC-SG từ Excel và kiểm tra tuân thủ tham số theo chuẩn CORENET X | Thuần local | ⭐⭐⭐ Theo dự án SG |
| **Standards & Families** | **Model Auditor** | Kiểm tra sức khỏe mô hình (17 chỉ số), Smart Purge, quản lý Warnings, In-Place Models, Material List | Thuần local | ⭐⭐⭐⭐⭐ Rất cao |
| **Standards & Families** | **ManaFami** | Đổi tên hàng loạt Family / System Type / Group / Assembly (tìm-thay, prefix/suffix, case) + Family Loader | Thuần local | ⭐⭐⭐⭐ Cao |
| **Standards & Families** | **Family Transfer** | Copy Family & Type giữa 2 dự án đang mở hoặc từ Revit Link (không cần mở file link) | Thuần local | ⭐⭐⭐⭐ Cao |
| **Standards & Families** | **FamiGen** | Studio chat AI tạo Family `.rfa` 3D (hoặc Shift+Click: chế độ classic từ CAD block / JSON) | Cần AI (Claude/MCP) | ⭐⭐⭐ Nâng cao |
| **Standards & Families** | **ManaStyles** | Quản lý Fill Pattern, Line Style, Line Pattern + Color Splasher + sửa tọa độ XYZ đối tượng | Thuần local | ⭐⭐⭐⭐ Cao |
| **Standards & Families** | **ManaWorkset** | Bật Worksharing, tạo/xóa Workset, gán đối tượng vào Workset theo quy tắc, tạo View Filter | Thuần local | ⭐⭐⭐⭐ Cao |
| **Standards & Families** | **ManaGroup** | Đổi tên Model/Detail Group, đặt Workset, purge type thừa, xem vị trí instance trên mặt bằng | Thuần local | ⭐⭐⭐ Trung bình |
| **Standards & Families** | **ManaLoca** | Cửa sổ modeless liệt kê và chỉnh tọa độ XYZ đối tượng theo Active View / Level | Thuần local | ⭐⭐⭐ Trung bình |
| **Standards & Families** | **BatchLink** | Quản lý Revit Link (reload/unload/pin/remove/cloud), link hàng loạt, đặt Workset & hiển thị theo View | Thuần local | ⭐⭐⭐⭐ Cao |
| **Rebar & Assembly** | **Cast Unit Manager** | Tạo Assembly kèm thép hàng loạt cho dầm/cột/móng, sync thép, đánh Mark hàng loạt, gán Partition | Thuần local | ⭐⭐⭐⭐ Kết cấu / Precast |
| **Rebar & Assembly** | **Clone Drawing** | Nhân bản bản vẽ hoàn chỉnh của 1 Assembly (view, sheet, tag, dim) sang các Assembly tương tự | Thuần local | ⭐⭐⭐⭐⭐ Kết cấu / Precast |
| **Rebar & Assembly** | **Rebar Check** | Kiểm tra lỗi dữ liệu thép (mất host, thiếu trong Assembly, trùng số hiệu, nằm ngoài host) + Fix | Thuần local | ⭐⭐⭐⭐ Kết cấu |
| **Rebar & Assembly** | **BVBS Export** | Xuất file `.abs` (BVBS BF2D) cho máy uốn thép từ thép shape-driven, có kiểm chứng checksum | Thuần local | ⭐⭐⭐ Gia công thép |
| **Rebar & Assembly** | **Rebar Wizard** | Bố trí thép tự động theo preset cho dầm, cột, móng đơn chữ nhật | Thuần local | ⭐⭐⭐⭐ Kết cấu |
| **Support** | **T3Lab Assistant** | Trợ lý AI hội thoại (VI/EN) dạng dock pane, 33 skills, RAG, gọi tool Revit trực tiếp | Cần AI (LLM/MCP) | ⭐⭐⭐ Tùy nhu cầu |
| **Support** | **MCP Control** | Bật/tắt MCP Server cục bộ (port `48884–48894`), kết nối Claude/Codex/Antigravity tới Revit & app Autodesk | Cần AI / MCP | ⭐⭐⭐ Tùy nhu cầu |
| **Support** | **LLMs Setting** | Cấu hình nhà cung cấp LLM (Claude, OpenAI, Gemini, DeepSeek, Ollama...), API key, Knowledge & Skills | Cần AI | ⭐⭐ Hạ tầng AI |
| **Support** | **Agent Cursors** | Lớp phủ con trỏ live hiển thị AI đang đọc/tạo/sửa/xóa đối tượng nào trong Revit | Cần AI / MCP | ⭐⭐ Trực quan AI |
| **Support** | **ManaTabs** | Ẩn/hiện các tab trên thanh Ribbon Revit cho gọn | Thuần local | ⭐⭐⭐ Tiện ích |
| **Support** | **Ribbon Names** | Rút gọn hoặc khôi phục tên hiển thị các tab trên Ribbon Revit | Thuần local | ⭐⭐⭐ Tiện ích |
| **Support** | **BG Theme** | Chỉnh màu nền vùng vẽ Revit (HSV picker, gradient Sky/Horizon/Ground, preset; Shift+Click đổi nhanh) | Thuần local | ⭐⭐ Tiện ích |
| **Support** | **Check Update** | Kiểm tra & tự cập nhật T3Lab từ GitHub (`git pull` hoặc tải zip) | Cần mạng | ⭐⭐ Riêng T3Lab |
| **Support** | **Feedback** | Gửi góp ý qua email tới đội ngũ T3Lab | Cần mạng | ⭐ Riêng T3Lab |

---

## 2. Phân tích sâu ưu tiên — Nhóm Dàn trang (`Views & Sheets`)

### 2.1. `SheetGen` (Create Room Plan)
- **Giải quyết vấn đề gì:** Khi triển khai bản vẽ chi tiết từng phòng (phòng tắm, bếp, phòng ngủ, mặt bằng + mặt đứng nội thất), tạo tay từng Floor Plan, RCP, 4 Elevation, áp View Template, cắt Crop Box rồi xếp từng cái lên Sheet rất tốn thời gian và dễ lệch tên/số.
- **Tính năng chi tiết (từ `SheetGen.xaml`, `1100 × 720`, 2 tab `Rooms` / `Layout`):**
  - **Tab `Rooms`:** Tìm kiếm & lọc danh sách Room (`Select All`, `Select None`), hiển thị sẵn số lượng floor plan đang khớp hậu tố `(#Number)`.
  - **Tab `Layout`:**
    - Chọn loại view cần tạo: `Floor Plan`, `Ceiling Plan`, `Interior Elevations`, `Show Crop Box`, `Place views on sheets`.
    - Chọn View Template riêng cho từng loại (`cmb_plan_template`, `cmb_rcp_template`, `cmb_elev_template`) và tự đọc tỷ lệ (`Scale`) từ template.
    - Chọn TitleBlock (`cmb_titleblock`), vị trí dải xếp view (`cmb_strip_side`).
    - 2 chế độ xếp Sheet: **`Combined (Plan + Elevations)`** (chung 1 sheet) hoặc **`Separate Sheets`** (tách sheet riêng).
    - Nút `Open Selected Sheet` để nhảy ngay tới Sheet vừa tạo qua `cmb_generated_sheets`.
- **Luồng thao tác:** Mở tool → Tick các Room cần triển khai → Chuyển tab `Layout` chọn template, titleblock, chế độ Combined/Separate → Bấm **`Create Plans`** → Kiểm tra & bấm `Open Selected Sheet`.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/SheetGenDialog.py` (1002 dòng), `lib/GUI/Tools/SheetGen.xaml`, phụ thuộc nhẹ: `ProgressPauseMixin.py` (349 dòng), `WPF_Base.py`, `Snippets/_host.py`, `Snippets/_units.py`.
  - **`.IntegerValue`:** **`0`** (sạch 100% cho Revit 2026 / .NET 8!).
  - **Không dính AI/MCP.**
  - **Độ khó port:** **`Dễ`**.

### 2.2. `ManaSheets` (Sheet Manager)
- **Giải quyết vấn đề gì:** Quản lý hàng trăm Sheet thủ công trên Project Browser rất chậm: khó tìm lọc, không sửa được hàng loạt tham số kiểu Excel, khó đánh lại số hiệu Sheet theo thứ tự không bị trùng số giữa chừng, và xếp view lên sheet lặp đi lặp lại.
- **Tính năng chi tiết (từ `ManaSheets.xaml`, `1200 × 720`):**
  - Bảng Sheet lọc theo bộ lọc `sheets_filter_combo` + cột filter kiểu Excel (`DataGridColumnFilter`), chỉnh sửa trực tiếp dạng staged changes rồi bấm **`Apply Changes`** 1 lần.
  - Công cụ phụ mở popup ngay trong cửa sổ: **`ViewSheet Sets...`**, **`Place Views...`**, **`Custom Parameters...`**.
  - **`Excel Export/Import`:** Xuất bảng Sheet ra Excel để sửa rồi nạp ngược lại vào Revit.
  - **Khu vực Renumbering:** `Refresh Sheets` → `Preview Changes` → `Renumber Selected` (tránh lỗi trùng số hiệu khi đảo thứ tự).
- **Luồng thao tác:** Mở tool → Lọc & chọn nhóm Sheet → Sửa thông số trực tiếp / qua Excel / `Place Views...` / `Renumber` → Preview → Bấm **`Apply Changes`**.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/ManaSheetsDialog.py` (864 dòng), `lib/GUI/Tools/ManaSheets.xaml`, `DataGridColumnFilter.py`, và 9 file trong `lib/Services/SheetManager/` (`custom_parameters_*`, `excel_service.py`, `place_views_*`, `sheet_core/*`, `viewsheet_sets_*`).
  - **`.IntegerValue`:** Cần kiểm tra/thay **`2`** chỗ trong `place_views_dialog.py`, **`1`** chỗ trong `viewsheet_sets_service.py`, và **`2`** chỗ fallback trong `_compat.py` (nếu dùng `t3pro._compat.eid_value` thì sạch).
  - **Độ khó port:** **`Trung bình`** (nhiều file con trong `Services/SheetManager/`, nhưng cấu trúc rất rõ ràng, không dính AI).

### 2.3. `CropSync` (Crop Region Synchronizer)
- **Giải quyết vấn đề gì:** Khi có nhiều mặt bằng cùng khu vực (kiến trúc, kết cấu, trần, MEP), nếu Crop Region lệch nhau dù chỉ vài mm thì khi chồng Sheet hoặc in PDF các view sẽ nhảy vị trí rất xấu.
- **Tính năng chi tiết (từ `CropSync.xaml`, `880 × 580`):**
  - Chọn View nguồn (`cmb_source_view` hoặc bấm nhanh **`Active View`**).
  - Lọc danh sách View đích theo loại (`cmb_type_filter`), `Select All` / `Select None`.
  - 4 tùy chọn đồng bộ độc lập: **`Apply Crop Boundary Shape`** (hỗ trợ cả sketch đa giác không chữ nhật), **`Enable Crop Region (Active)`**, **`Sync Crop Box Visibility`**, **`Sync Annotation Crop`**.
- **Luồng thao tác:** Chọn View nguồn (mẫu chuẩn) → Tick các View đích → Tick 4 tùy chọn cần đồng bộ → Bấm **`Apply Crop`**.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/CropSyncDialog.py` (293 dòng), `lib/GUI/Tools/CropSync.xaml`, `lib/Snippets/crop_sync.py` (142 dòng).
  - **`.IntegerValue`:** **`0`** trong cả Dialog lẫn `crop_sync.py`.
  - **Độ khó port:** **`Dễ`** (siêu gọn, chỉ ~435 dòng code Python!).

### 2.4. `ManaViews` (View & View Template Manager)
- **Giải quyết vấn đề gì:** Dự án lớn thường có hàng trăm view rác (`Copy of...`), View Template không dùng tới hoặc gán nhầm, và việc đổi tên theo quy chuẩn ISO mất rất nhiều công.
- **Tính năng chi tiết (từ `ManaViews.xaml`, `1280 × 720`):**
  - **Khu vực Views:** Lọc theo loại (`views_type_combo`), template (`views_template_combo`), trạng thái đã đặt lên Sheet (`views_sheets_combo`); các nút `Excel Export/Import`, `Duplicate Views`, `Delete Views`, `Batch Rename`, `Apply Changes`.
  - **Khu vực View Templates:** Lọc theo mức độ sử dụng (`tmpl_usage_combo`, `Unused templates only`), loại (`tmpl_type_combo`), **`Select Unused`**, `Rename`, `Batch Rename`, `Duplicate Templates`, `Delete Unused`, `Apply Changes`.
- **Luồng thao tác:** Chọn nhóm View hoặc Template → Sửa/đổi tên/nhân bản/xóa (mọi thay đổi ở trạng thái tạm) → Bấm **`Apply Changes`**.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/ManaViewsDialog.py` (1145 dòng), `lib/GUI/Tools/ManaViews.xaml`, `AdvancedViewManagerDialog.py` (1159 dòng), `lib/core/advanced_view_manager.py` (1395 dòng), `mana_views.py`, `view_template.py`.
  - **`.IntegerValue`:** **`2`** chỗ trong `advanced_view_manager.py` và **`2`** chỗ trong `view_template.py` (cần chuyển sang `eid_value`).
  - **Độ khó port:** **`Trung bình`** (gọn hơn `BatchOut`, hơi nhiều dòng vì gộp cả `AdvancedViewManager`).

### 2.5. `BatchOut` (Batch Export Sheets & Views)
- **Giải quyết vấn đề gì:** Xuất hồ sơ phát hành (PDF gộp/tách + DWG sạch không dính file logo rời + IFC + NWC + báo cáo kiểm soát hồ sơ) thủ công trong Revit cực kỳ tốn thời gian và dễ sai tên file.
- **Tính năng chi tiết (từ `ExportManager.xaml`, `1280 × 780`, 3 tab `Selection` / `Format` / `Queue`):**
  - **Tab `Selection`:** Chọn chế độ **`Sheets`** hoặc **`Views`**, lọc theo `view_type_filter`, lưu nhanh **`Save V/S Set`**.
  - **Tab `Format`:**
    - **PDF:** Auto-detect khổ giấy từ Title Block, `Landscape`/`Portrait`, `Fit to Page`/`Custom Zoom (100%)`, ẩn reference/scope/crop/unreferenced tags, `View links in blue`, **`Combine all sheets into single PDF`**.
    - **DWG:** Chọn `dwg_version`, `cad_export_setup`, `Export views on sheets`, `Export links as external references`, **`Match Revit display (colors, line weights)`**, **`Skip image reference files`** (tránh rác logo PNG cạnh file DWG).
    - Định dạng khác: **DGN**, **DWF**, **NWC**, **IFC** (`ifc_version`), **IMG** (chọn format shaded/non-shaded & DPI).
    - Đặt tên file động (`Edit` pattern), `Reverse order`, chia thư mục **`Same folder` / `Split by format`**.
    - Lưu/nạp **Profile** (`Import` / `Save As` dùng chung cho cả team) và xuất **Export Report** (`.xlsx`/`.csv`).
  - **Tab `Queue`:** Theo dõi tiến độ từng dòng Sheet × Format với màu trạng thái trực quan.
- **Luồng thao tác:** Tab `Selection` chọn Sheet/View → Tab `Format` tích định dạng & quy tắc đặt tên (hoặc nạp Profile) → Bấm xuất → Theo dõi trên tab `Queue` & mở báo cáo `BatchOut_Report_*.xlsx`.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/BatchOutDialog.py` (**5051 dòng**!), `lib/GUI/Tools/ExportManager.xaml`, `InputLock.py`, `ParameterSelectorDialog.py`, `t3_code_ui.py`, `Services/batchout_*`, `Services/sheet_export.py`, `Intelligence/api_learner.py`.
  - **`.IntegerValue`:** **`1`** chỗ trong `viewsheet_sets_service.py`, **`1`** chỗ trong `sheet_export.py`, **`2`** chỗ fallback trong `_compat.py`.
  - **Độ khó port:** **`Khó`** (khối lượng lớn nhất trong toàn bộ extension, phụ thuộc cả `api_learner`, `batchout_*`, `sheet_export`).

### 2.6. `PDF Import`
- **Giải quyết vấn đề gì:** Nạp bộ bản vẽ PDF nhiều trang (VD: hồ sơ kiến trúc 20 trang) vào 20 Drafting View hoặc Plan View theo đúng thứ tự, thay vì phải kéo-thả từng trang một.
- **Tính năng chi tiết (từ `PDFImport.xaml`, `1080 × 720`):**
  - `Browse` chọn file PDF.
  - 2 chế độ: **`Sequential — 1 page per view`** (trang 1 → view 1, trang 2 → view 2...) hoặc **`All pages → one view`**.
  - Chọn độ phân giải (`cmb_resolution`: 150 / 300 / 600 DPI).
  - Lọc và sắp xếp danh sách View đích (`cmb_filter`, `cmb_sort`, `Select All`, `Select None`).
- **Luồng thao tác:** Chọn file PDF → Chọn chế độ & DPI → Tick các View đích → Bấm **`Import PDF`**.
- **Cấu trúc code & Khả năng port sang `2Bling tool`:**
  - File chính: `lib/GUI/PDFImportDialog.py` (707 dòng), `lib/GUI/Tools/PDFImport.xaml`, `Snippets/_host.py`.
  - **`.IntegerValue`:** **`0`**.
  - **Độ khó port:** **`Dễ`** (gọn, độc lập, không dính AI hay Services phức tạp).

---

## 3. Chi tiết các công cụ ở 5 Panel còn lại

### 3.1. `Model & Datum`
- **DatumSync:**
  - *Công dụng:* Đồng bộ hiển thị lưới trục (Grid) và cao độ (Level) trên hàng loạt mặt bằng/mặt cắt.
  - *Tùy chọn:* Copy 2D extents, trạng thái bubble đầu/cuối, và leader từ Active View sang các View đã chọn.
  - *Luồng:* Căn chuẩn 1 view → Mở tool → Tick view đích → Apply.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Door Threshold:**
  - *Công dụng:* Tạo sàn ngưỡng cửa (da cửa) dưới chân cửa đi khớp đúng kích thước lỗ mở và tường chủ.
  - *Tùy chọn:* Chọn cửa lẻ hoặc toàn bộ Level; tự đo bề rộng cửa & bề dày tường chủ.
  - *Luồng:* Chọn cửa/Level → Chọn Floor Type & offset → Run.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Tile Layout:**
  - *Công dụng:* Tính và bố trí lưới gạch lát sàn hạn chế cắt gạch vụn.
  - *Tùy chọn:* Wizard 3 bước: trích biên sàn → chọn mẫu gạch → sinh nhiều phương án bố trí để người dùng chọn.
  - *Luồng:* Chọn sàn → Chọn quy cách gạch → Chọn phương án đẹp nhất → Tạo trên bản vẽ.
  - *Port:* Thuần local · Độ khó **`Trung bình`**.
- **Auto Join:**
  - *Công dụng:* Tự động Join Geometry hàng loạt các cấu kiện giao nhau (Tường, Sàn, Cột, Dầm...).
  - *Tùy chọn:* Thiết lập thứ tự ưu tiên cắt giữa các Category; hỗ trợ `Shift+Click` chạy nhanh mặc định.
  - *Luồng:* Chọn quy tắc ưu tiên cắt → Chọn phạm vi → Run.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Split Elements:**
  - *Công dụng:* Cắt đôi Wall, Column, Floor băng qua nhiều tầng tại các cao độ Level đã chọn.
  - *Tùy chọn:* Giữ nguyên tham số đối tượng gốc sau khi tách.
  - *Luồng:* Chọn cấu kiện → Tick Level cắt → Run.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Wall Cut Profile:**
  - *Công dụng:* Đục lỗ mở tường tự động tại vị trí MEP (ống gió, ống nước, máng cáp) hoặc kết cấu (dầm, cột) xuyên qua, hỗ trợ cả **file Link**.
  - *Tùy chọn:* Chọn file Link nguồn, chọn Category giao cắt, đặt khe hở (clearance).
  - *Luồng:* Quét giao cắt → Duyệt danh sách → Tạo lỗ mở.
  - *Port:* Thuần local · Độ khó **`Trung bình`**.
- **Auto Adj Base Offset:**
  - *Công dụng:* Đổi Base Constraint sang tầng khác mà vẫn giữ nguyên cao độ 3D thực của Wall/Floor/Column/Beam.
  - *Tùy chọn:* Tự động bù trừ Base/Top Offset.
  - *Luồng:* Chọn đối tượng → Chọn Level mới → Apply.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Point Cloud to Model:**
  - *Công dụng:* Wizard 2 bước Scan-to-BIM tự trích lát cắt đám mây điểm để dựng tường, cột, sàn, mái, lỗ mở.
  - *Tùy chọn:* Chọn Point Cloud, mật độ lấy mẫu, phân tích & dựng.
  - *Luồng:* Chọn Point Cloud → Analyze → Generate elements.
  - *Port:* Thuần local · Độ khó **`Khó`** (nặng về xử lý dữ liệu điểm & phụ thuộc `Services/point_cloud_*`).
- **Image to Drafting:**
  - *Công dụng:* Tạo Drafting View và chèn ảnh (PNG/JPG/BMP/TIFF) hoặc PDF từ file / Clipboard (`Ctrl+V`).
  - *Tùy chọn:* Chế độ chuyển sang Detail Lines.
  - *Luồng:* Chọn ảnh / dán Clipboard → Đặt tên View → Import.
  - *Port:* Thuần local · Độ khó **`Dễ`**.
- **Property Line:**
  - *Công dụng:* Vẽ ranh đất theo địa chỉ hoặc tọa độ kinh/vĩ độ (tích hợp Lightbox).
  - *Tùy chọn:* Tìm theo địa chỉ, tọa độ, metes-and-bounds.
  - *Luồng:* Nhập tọa độ/địa chỉ → Search → Create Property Line.
  - *Port:* Cần mạng/API ngoài · Độ khó **`Trung bình`**.
- **Text to Element:**
  - *Công dụng:* Đọc nội dung `TextNote` và gán vào tham số đối tượng nằm chồng BoundingBox trên Active View.
  - *Tùy chọn:* Chọn Category đích và tham số đích.
  - *Luồng:* Chọn cặp TextNote ↔ Category/Param → Preview → Apply.
  - *Port:* Thuần local · Độ khó **`Dễ`**.

### 3.2. `Annotation & Data`
- **Auto Dimension:** Tạo chuỗi Dim tự động cho tường, cột, cửa, thang máy, lưới trục trên view đang mở hoặc chọn. Thuần local · Độ khó **`Trung bình`**.
- **ManaAnno:** Quản lý tập trung Dimension & Text Note — tìm/lọc, nhảy tới view, xóa dim rác, đổi tên type tự động, chỉnh hàng loạt `Prefix/Suffix/Above/Below/Override`. Thuần local · Độ khó **`Dễ–Trung bình`**.
- **ManaDWG:** Liệt kê, đổi tên, xóa toàn bộ CAD Import và CAD Link trong 1 bảng. Thuần local · Độ khó **`Dễ`**.
- **ManaSelect:** Cây đếm mọi đối tượng (`Category > Family > Type`) kèm lọc nhanh: Select, Add to Selection, Zoom, Isolate, Hide, Export CSV, Delete. Thuần local · Độ khó **`Trung bình`**.
- **ManaSched:** Liên kết 2 chiều Excel / Google Sheets với Schedule / Drafting View / Legend; sửa bảng trên Excel rồi đồng bộ ngược lại Revit. Thuần local (GSheet cần mạng) · Độ khó **`Trung bình–Khó`**.
- **ManaPara:** Quản lý tham số — chuyển Project/Shared Parameter từ file khác (hoặc link/rvt), copy giá trị theo quy tắc, lấy giá trị từ Text Note/Filled Region. Thuần local · Độ khó **`Trung bình`**.
- **ManaContains:** Tìm đối tượng nằm bên trong `Room/Area/Space/Zone/Mass/Scope Box` để ghi tham số ngược lại hoặc tổng hợp dữ liệu vào không gian chứa. Thuần local · Độ khó **`Trung bình`**.
- **Make Pattern:** Studio vẽ Hatch vector trực quan (Model/Drafting), preview lát mặt rộng, tạo Fill Pattern trong Revit hoặc xuất `.pat`. Thuần local · Độ khó **`Trung bình`**.
- **IFC-SG Suite:** Gán Subtype IFC-SG từ Excel và kiểm tra tuân thủ CORENET X. Thuần local · Độ khó **`Trung bình`**.

### 3.3. `Standards & Families`
- **Model Auditor:** Quét sức khỏe mô hình (17 chỉ số chấm điểm), Smart Purge, quản lý Warnings, In-Place Models, Material List. Thuần local · Độ khó **`Trung bình–Khó`**.
- **ManaFami:** Đổi tên hàng loạt Family, System Type, Model Group, Assembly (tìm-thay, prefix/suffix, case) + Family Loader. Thuần local · Độ khó **`Trung bình`**.
- **Family Transfer:** Copy Family & từng Type chọn lọc giữa các project đang mở hoặc từ Revit Link mà không cần mở file link. Thuần local · Độ khó **`Dễ–Trung bình`**.
- **FamiGen:** Tạo Family `.rfa` 3D bằng chat AI (Claude/MCP) hoặc chế độ classic từ CAD block / JSON. Dính AI/MCP · Độ khó **`Khó`**.
- **ManaStyles:** Quản lý Fill Pattern, Line Style, Line Pattern + Color Splasher + sửa tọa độ XYZ. Thuần local · Độ khó **`Trung bình`**.
- **ManaWorkset:** Bật Worksharing, tạo/xóa Workset, gán đối tượng vào Workset theo quy tắc, tạo View Filter từ Workset. Thuần local · Độ khó **`Dễ–Trung bình`**.
- **ManaGroup:** Đổi tên Model/Detail Group, đặt Workset, purge type thừa, xem vị trí instance trên mặt bằng. Thuần local · Độ khó **`Dễ`**.
- **ManaLoca:** Cửa sổ modeless chỉnh tọa độ XYZ đối tượng theo Active View / Level. Thuần local · Độ khó **`Dễ`**.
- **BatchLink:** Quản lý Revit Link (reload, unload, pin, remove, Switch to Cloud), link hàng loạt, gán Workset & hiển thị theo View. Thuần local · Độ khó **`Trung bình`**.

### 3.4. `Rebar & Assembly`
- **Cast Unit Manager:** Tạo Assembly kèm thép hàng loạt cho dầm/cột/móng, sync thép lẻ vào Assembly, đánh số Mark nối tiếp, gán Partition theo quy tắc. Thuần local · Độ khó **`Trung bình`**.
- **Clone Drawing:** Nhân bản toàn bộ bản vẽ của 1 Assembly mẫu (views, sheet, tag, dim, spot elevation) sang các Assembly tương tự. Thuần local · Độ khó **`Khó`**.
- **Rebar Check:** Quét lỗi dữ liệu thép (mất host, chưa nằm trong Assembly, trùng số hiệu, bar nằm ngoài host) + nút Fix. Thuần local · Độ khó **`Dễ–Trung bình`**.
- **BVBS Export:** Xuất file `.abs` (BVBS BF2D) cho máy uốn thép từ thép shape-driven, có kiểm chứng checksum. Thuần local · Độ khó **`Trung bình`**.
- **Rebar Wizard:** Rải thép tự động theo preset cho dầm, cột, móng đơn chữ nhật. Thuần local · Độ khó **`Trung bình`**.

### 3.5. `Support`
- **T3Lab Assistant / MCP Control / LLMs Setting / Agent Cursors:** Hệ sinh thái AI/MCP của riêng T3Lab (cần API key/MCP server, không phù hợp tách lẻ vào `2Bling tool` gọn nhẹ). Độ khó **`Khó`**.
- **ManaTabs / Ribbon Names / BG Theme:** Tiện ích tùy biến giao diện Revit (ẩn/rút gọn tab Ribbon, đổi màu nền vùng vẽ). Thuần local · Độ khó **`Dễ`**.
- **Check Update / Feedback:** Tiện ích cập nhật & gửi phản hồi riêng cho repo T3LabLite. Không cần port.

---

## 4. Gợi ý Top 5 công cụ đáng port tiếp theo cho `2Bling tool`

| Ưu tiên | Công cụ | Lý do nên port tiếp | Độ khó |
| :---: | :--- | :--- | :---: |
| **1** | **CropSync** | Rất hay dùng khi dàn trang mặt bằng/mặt cắt/MEP đồng bộ; chỉ ~435 dòng code Python, **`0` `.IntegerValue`**, không dính AI hay Services phức tạp. | **Dễ** |
| **2** | **SheetGen** | Nối tiếp trực tiếp luồng dựng hình của `2Bling tool` (`CAD` → `Room` → `Plan/RCP/Elevation` → `Sheet`); **`0` `.IntegerValue`**, độc lập hoàn toàn. | **Dễ** |
| **3** | **DatumSync** | Giải quyết nỗi đau căn chỉnh lưới trục & cao độ trên toàn bộ bộ bản vẽ chỉ bằng 1 click; cực gọn và an toàn trên Revit 2026. | **Dễ** |
| **4** | **Auto Join** | Bổ sung hoàn hảo ngay sau khi dựng Wall/Floor/Column/Beam từ CAD và Finish Wall từ Room; có sẵn bảng quy tắc ưu tiên cắt. | **Dễ** |
| **5** | **ManaSheets** | Mảnh ghép trung tâm cho triển khai bản vẽ (đồng bộ Excel, đổi số hàng loạt, xếp view, ViewSheet Sets); chỉ cần đổi 3 vị trí `.IntegerValue` sang `eid_value`. | **Trung bình** |

*(Ghi chú thêm: Nếu cần xuất hồ sơ hàng loạt PDF/DWG sạch thì **`BatchOut`** là công cụ cực mạnh, nên lên kế hoạch tách riêng 1 đợt sau vì codebase khá lớn — 5,051 dòng.)*
