# AGENTS.md — 2Bling_tool.extension Repository Standards

## Official Extension Path
- **ONLY** modify code inside: `E:\CAD_to_Revit_WF\pyrevit_ext\2Bling_tool.extension\`
- **NEVER** touch `C:\T3Lab` or `T3LabLite.extension`.
- Repository root: `E:\CAD_to_Revit_WF\`

## UI Theme Standard (`2BlingTheme.xaml`)
Every existing tool migrated/updated and every **new tool** in `2Bling_tool.extension` MUST follow these rules:

1. **Shared Theme (`2BlingTheme.xaml`)**
   - Single source of truth: `lib/t3pro/GUI/Themes/2BlingTheme.xaml`.
   - Do **not** copy-paste inline `<ResourceDictionary>` style blocks into tool XAML files.
   - Load the theme via the absolute-path helper in `lib/t3pro/GUI/WPF_Base.py` to avoid relative pack URI failures on pyRevit CPython 3 (.NET 8):
     - In tool XAML, place the marker inside `<Window.Resources>`:
       ```xml
       <Window.Resources>
           <ResourceDictionary>
               <ResourceDictionary.MergedDictionaries>
                   <!-- 2BlingTheme -->
               </ResourceDictionary.MergedDictionaries>
           </ResourceDictionary>
       </Window.Resources>
       ```
       (`WPF_Base.py` resolves this marker—or relative `Themes/2BlingTheme.xaml` URIs—to an absolute `file:///` URI before `XamlReader.Parse`, so `{StaticResource ...}`, `BasedOn`, and `DataGridColumn` styles all resolve cleanly.)
     - For Python-constructed windows or dynamic merging, call `merge_theme(window)` (uses `load_theme_dictionary()` with `XamlReader.Load` and merges into `window.Resources.MergedDictionaries`).

2. **Branding (`2Bling`)**
   - Visible UI headers, titles, and footer copyright MUST use **`2Bling`** / **`© 2Bling`** (via `T3.Copyright`).
   - Do **not** leave `T3Lab` or `© Copyright by T3Lab` display strings in tool XAML.
   - Keep `x:Name="logo_image"` intact so `WPF_Base.setup_window_logo` binds the logo cleanly.

3. **DataGrid Selected-Row Contrast**
   - Selected rows (`IsSelected=True`, focused or unfocused, hovered or not) MUST use dark text **`#111827`** (`T3.RowSelected.Fg`) on soft slate-blue background **`#E8EEF7`** (`T3.RowSelected.Bg`).
   - Never allow white `SystemColors.HighlightTextBrush` text to appear on a light selection fill.

4. **Verification**
   - Keep all tool `x:Name` attributes and event handler signatures intact when refactoring XAML.
   - Run `compileall` across `2Bling_tool.extension` and run all unit tests in `E:\CAD_to_Revit_WF\tests\` before committing.
   - Never commit `__pycache__/`, `*.pyc`, `logs/`, `*.log`, or temporary analysis markdown files.
