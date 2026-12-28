# LitFinder 架构与扩展指南

## 设计目标

1. **干净、很轻**：纯 PySide6 自绘 UI，无 WebView、无前端框架、无数据库、无后台常驻服务。
2. **直连权威来源**：每个数据源直接请求其官方 API，不经过任何中转/代理/第三方服务器。
3. **可扩展**：核心（core）与界面（ui）完全分离，为以后的 AI / Agent 接入预留了稳定的扩展点。

## 分层

```
litfinder/
├── app.py                  QApplication 入口（字体、主题、图标）
├── theme.py                多主题颜色 / 主题化 QSS / 调色板 / 程序绘制的 logo
├── config.py               本地可选 API key / 上次搜索词配置；v1.10 便携 config 在程序目录 config.json（旧 APPDATA 自动迁移）
├── workers.py              后台线程任务（搜索、Zotero 探测/导入、被引聚合 CitationJob、翻译 TranslationJob、未知词 QueryTranslationJob）
├── core/                   ← 纯 Python，不依赖 Qt，可被 CLI / 脚本 / Agent 直接调用
│   ├── models.py           Paper / Author 数据模型
│   ├── textutil.py         清洗 HTML/JATS、重建摘要、DOI/日期/作者名、匿名作者识别；正式DOI/arXiv DOI 区分与优先链接；v1.6 SciEngine landing URL 修复
│   ├── glossary.py         内置中文→英文物理词典（中英混用；保留中文 或/且 运算符；返回未识别词列表）
│   ├── net.py              共享 Session、超时、Retry-After、错误提示
│   ├── errors.py           SourceError / Cancelled
│   ├── query_logic.py      parse_query_plan / matches_query_plan：多词 AND/OR 组内优先级与本地核验
│   ├── advanced.py         AdvancedQuery（标题/摘要/作者/期刊/最低被引）+ matches_advanced 本地核验
│   ├── citations.py        被引文献：OpenAlex（全量分页）、Semantic Scholar、OpenCitations(+Crossref)；fetch_citations_merged 自动并发聚合去重
│   ├── translation.py      微软 Edge 免费翻译端点（标题+摘要批量数组，1800字符分块；v1.8 translate_terms 未知中文→英文）
│   ├── mathtext.py         轻量 TeX→HTML 渲染（v1.9；上下标/符号/常见命令；无第三方/无 MathJax）
│   ├── enrichment.py       v1.11 DOI 定向补全作者单位（OpenAlex 批量主 / Crossref 兜底；可选失败静默）
│   ├── sources/            九个数据源（各一个文件；v1.14 新增 inspire/europepmc/datacite/hal），都实现 Source.search(..., advanced=) → list[Paper]
│   │   ├── openalex.py     (作者匿名修复：display_name=Anonymous 时回退 raw_author_name)
│   │   ├── arxiv.py
│   │   ├── crossref.py
│   │   ├── doaj.py
│   │   └── semantic_scholar.py
│   ├── aggregate.py        DOI / arXiv ID / 标题 去重合并 + 跨源加权排名 + 作者质量优先
│   ├── pipeline.py         LiteraturePipeline：多源并发检索、高级条件、取消、合并排序
│   ├── extensions.py       给未来 AI/Agent 用的 Protocol 定义
│   └── zotero.py           本机 Zotero connector 保存 + 目标目录 get_collections/updateSession + RIS 生成回退
└── ui/
    ├── main_window.py      主窗口：dock（顺序/拖动/自探测 10s）、结果/展开/全部展开收起、Ctrl+F 查找条、Zotero 目标选择
    ├── widgets.py          PaperCard（v1.15.6 翻译内嵌 LaTeX / 紧凑编号作者与单位；v1.3 单位点击/词内高亮；v1.4 可选中文本 + 行内翻译框）、ElidedLabel / ElidedClickableLabel、highlight_text_html
    ├── dialogs.py          设置（Key/超时/主题色，可滚动）、关于（合并的数据来源与隐私，可滚动）、QueryEditDialog、ZoteroTargetDialog（当前目录/其他目录）
    ├── citations_dialog.py 被引自动聚合列表 + 自己的 Ctrl+F 查找条 / 词内高亮 / 自动加载命中
    └── font_zoom.py        应用级 Ctrl+滚轮全窗口字体缩放 FontZoomController（字体角色 QFont，80%–140%）+ 滚轮合并 + 对话框 hfw 自动长高
```

## v1.15.6 翻译内嵌 LaTeX / 紧凑作者与单位

- **翻译富文本**：`PaperCard._set_translation_text()` 统一设置翻译标题/摘要 QLabel：仅当文本含 `mathtext.has_latex()` 命中时改为 `Qt.TextFormat.RichText` 并用 `render_math_text()` 生成安全 HTML；普通译文、加载中提示、失败信息保持 PlainText。`begin_translation()` 也会重置旧格式，避免先前的富文本状态残留到重试提示。
- **作者与单位**：`authors_html(paper, term)` 不再每人一行/限 15 人。它一次遍历全部作者，用 `_affiliation_key()`（NFKC、casefold、去标点空白）给单位按首次出现编号并去重，作者名后输出 `<sup>1,2</sup>` 形式的角标；全部作者以 `, ` 连接成一个可自动换行的段落，其后以 `<br>` 逐行输出 `1. 单位` 列表。作者自身无单位则没有角标；全文不截断单位，查找高亮同时作用于姓名与单位。QLabel 继续使用 RichText、WordWrap、可选择文本。
- **测试**：新增 `tests/test_ui_v1156.py` 7 项（连续作者行与编号、单位逐行和去重、20 位作者全显示、无单位提示、姓名/单位高亮、翻译标题/摘要 LaTeX 与 HTML 转义、纯文本回退/重试/失败）；全套 **109 tests OK**。

## v1.15.5 设置页滚动 / 界面主题 / 设置与关于文案

- **主题系统**：`config.DEFAULTS["theme_color"]="blue"`；`theme.THEMES` 提供蓝（默认）/红/绿/黄/橙/紫六套 `ThemeColors`（各自 accent/hover/pressed/dark/muted/contrast/soft、色相与饱和度系数）。`style_sheet(theme_key)` 以默认蓝色 QSS 为底：非蓝主题把蓝系背景、边框、弱化文字按色相迁移到目标色，主按钮/链接/选中态等显式映射为各主题 accent；`badgeReview`/`badgeProceedings` 等分类徽标保留原色，成功/警告/错误等语义色不变。正文与阅读面保持白底：`paperCard`、`citeCard`、`translationBox` 统一白色（`resultsPanel`、`detailBox`、`dialogCard` 原本即白）。黄色主题主按钮用深色字（`accent_contrast=#2B2100`），忙碌态按钮固定白字，`selection-color` 随主题。`QPalette` 同步 Window/Text/Highlight/HighlightedText/Link/LinkVisited，因此富文本链接会跟随主题。`apply_theme(app, key)` 同时写应用属性、调色板与 QSS，并调用 `FontZoomController.refresh_fonts()`：重新设 QSS 会把角色字体重置为基础字号，必须在之后恢复当前缩放（否则切换主题会悄悄把 120% 变回 100%）。
- **主题选择器**：设置页“主题颜色”卡片提供 6 个 `QPushButton#themeChip` 色块按钮（可选中、组内互斥、彩色圆点图标），`themeKey` 动态属性用于静态 checked 配色，保证当前主题为蓝时点击红色也能立刻显示红色选中样式。`SettingsDialog.values()` 返回 `theme_color`；`MainWindow._open_settings` 保存配置后应用主题，并刷新搜索中状态文字的颜色。`MainWindow.__init__` 在构建界面前应用已保存主题；`app.create_app` 仍以蓝色起步。保存后主窗口及已打开/之后打开的设置、关于、被引、Zotero 目录、修改检索式等窗口统一更新；About 的强调段改为 `QLabel#aboutAccent`（QSS 颜色）而不再写死内联蓝色，因此已打开的 About 也能跟随。
- **设置页滚动**：`SettingsDialog` 与 `AboutDialog` 继承内部 `_ScrollableDialog`：上方标题、底部按钮固定，中间为 `QScrollArea#dialogScroll` + `QWidget#dialogScrollContent`（透明背景、横向滚动关闭）。最小高度设置 320/300px；最大高度 = 屏幕可用高度 × 90%（上限 760/680px）；首次显示按内容 `heightForWidth` 自适应，超过上限即出现纵向滚动条。字体缩放到 140% 或用户把窗口压到最小时，固定标题/按钮仍可用，内容全部可通过滚动到达。
- **设置与关于文案**：设置页移除顶部“可选：填写免费 API Key…”整行、移除独立的“隐私”提示块；OpenAlex 提示删去“（通常需等待约 10–15 秒自动重试）”；Semantic Scholar 删去直接粘贴/整封邮件识别说明及占位提示，改为“留空则使用匿名接口（限流较严）”。两个 Key 标题、超时与主题标题统一为 `QLabel#cardLabel`（12px、600），`dialogLabel` 仍为 13px。关于页把原“隐私”说明与“数据来源”合并为“数据来源与隐私”：列出九个官方接口来源，说明无服务器/统计/广告/遥测/第三方中转、不调用 AI/LLM、API Key 仅存本机。正文 `QLabel#aboutBody` 为 12px，幕后声明 `QLabel#aboutAccent` 为 12px 加粗（颜色走主题），版权行 `QLabel#aboutFine` 为 11px；均随字体缩放。
- **测试**：新增 `tests/test_ui_v1155.py` 10 项：六套预设/未知主题回退、每套 QSS 的角色与白底阅读面/主按钮对比度、调色板对比度、应用主题后保持 120% 字体、保存主题同步主窗口/已打开 About/新对话框、设置滚动与最小高度/140% 时可到达底部、文案清理与 Key 标题字号、主题选择器往返与图标、隐私迁移与关于字号、关于大字体滚动。全套 **102 tests OK**；字体角色由 76 个增至 **81 个**（新增 `cardLabel`、`aboutBody`、`aboutAccent`、`aboutFine`、`themeChip`）。

## v1.15.4 搜索超时 / 直连网络 / 流畅度

- **搜索超时**：`config.DEFAULTS["search_timeout_seconds"]=120`（秒；0 = 不限时，设置允许 0–600）。设置页“搜索超时时间（秒）”保存后立即写 config 并重建 pipeline。`core.pipeline.search_timeout_seconds()` 解析配置；`LiteraturePipeline.search` 以 `deadline = started + timeout` 限整次等待：到点后设置内部 stop_event、停止等待未完成来源（线程仍 daemon 会自行退出），用已完成来源的结果照常 merge/sort；`SearchOutcome.timed_out=True`，未返回的来源写入“超时”warning，跳过 enrichment。`MainWindow._on_search_finished` 在结果计数追加“部分结果（超时）”；用户取消仍返回 `cancelled=True`。
- **检索直连默认**：`core.net.force_direct_connections()` 将 `requests.utils.getproxies` 替换为返回空映射，并在 `core/__init__` 导入时执行；因此所有 requests 会话（九源、被引/补全、翻译、Zotero 本地连接）都忽略 `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` 以及 Windows 系统代理，直接走本机默认网络。此前经系统代理时，Python 会把无协议本地 HTTP 代理端口误当 HTTPS 代理，导致所有源 TLS 握手失败；改为直连后不依赖、不读取、不硬编码任何代理端口（本机其他工具的代理设置只供其自身使用）。
- **resize 流畅度**：`main_window.RESIZE_SETTLE_MS` 100→**180ms**；此前事件循环繁忙时 100ms 去抖会在拖动中提前解冻并反复触发展开卡片的完整重排（实测 20 张展开、font1.2 下出现 426/1726/1149ms 同步停顿、680ms 事件）；180ms 下连续 20 步 resize 无中途解冻，首步约 177ms、其余 15–30ms，停手后一次重排。
- **缩放去抖**：`font_zoom.WHEEL_SETTLE_MS` 70→**150ms**，将连续滚轮刻度合并为一次字体/布局更新（无卡片时 4 个刻度从 4 次 set_scale 合并为 1 次；20 张展开卡片时，间隔 80ms 的 4 个刻度实测合并为 1 次 set_scale，整轮约 1.17 秒，展开卡片的一次排版成本仍在）。
- **测试**：新增 `tests/test_v1154.py`（直连网络/无硬编码代理端口 3 项、pipeline 超时/取消/默认配置 5 项）与 `test_ui_v1153.py` 的搜索超时字段读写 1 项；累计 **92 tests OK**。

## v1.15.3 去个性化示例 / 欢迎页精简 / 发布卫生

- **高级搜索占位符**（`ui/main_window.py`）：标题 `More Is Different`、摘要 `physics`、作者 `Albert Einstein`、期刊/会议 `Nature`；只影响 placeholder，不影响筛选语义。
- **欢迎页**：移除 `EXAMPLES` 常量、`_search_example` 以及 6 个 `exampleChip` 快捷词按钮；欢迎页仅保留 logo、标题与引导说明。
- **设置提示**：S2 限速文案由过期的 1.1 秒同步为 v1.15.2 实际的 **2.5 秒/次**。
- **全角分隔符误报警修复**：`translate_query` 的“是否需要中文翻译”判定改用 `_CJK_RUN_RE`（只看汉字，不看全角标点）；纯英文查询即使含 `，`/`、` 也不会误报“未识别到内置中文关键词”。
- **发布卫生**：README / ARCHITECTURE / SIGNING 清理本机绝对路径与本机自签证书指纹；重拍 `01_welcome.png`、`04_settings.png`、`05_advanced_search.png`、`11_zotero_target_dialog.png`、`18_about_v14.png`。设置截图以相对 `config.json` 展示（该路径在运行时由 `app_config.config_file()` 动态计算）；Zotero 目标列表使用虚构示例分类。
- **测试**：新增 `tests/test_ui_v1153.py` 4 项（offscreen，不联网、不读真实 config）：4 个占位符、欢迎页无按钮/无旧常量、config 路径随运行环境计算、2.5 秒提示；`test_core.py` 加全角分隔符误报警回归 1 项。累计 **83 tests OK**。

## v1.12.0 Zotero 找 PDF / About 文案 / 实际签名构建

- **Zotero Find PDF 证据**：Zotero 10.0.11 安装包内的 `chrome/content/zotero/xpcom/attachments.js`：`getFileResolvers(item)` 只有 DOI (`https://doi.org/<doi>`)、URL (`item.getField('url')`)、OA (仅 DOI → `getOpenAccessPDFURLs(doi)`)、PMCID、custom；全文搜索 `arxiv`/`archiveID` 0 次。`canFindFileForItem` 需要 DOI/URL/Extra DOI/PMCID 之一。官方 PR #6082（新增 arXiv: ArchiveID/Extra arxiv line/arXiv DOI/arxiv URL 源）**closed merged=false**；故不能只依赖 Extra/archiveID。arXiv abs HTML 有 `<meta name="citation_pdf_url" content="https://arxiv.org/pdf/2612.40177">`。
- **修复 `core/zotero.py`**：`_normalized_arxiv_id(paper)`（去 `arXiv:` 前缀；若 paper.arxiv_id 空从 arxiv_abs_url 回退）。`to_zotero_item`：`arxiv_url=arxiv_abs_url(paper)`；`item["url"] = arxiv_url or paper.url`（对 journalArticle 也覆盖，DOI 保留正式 DOI）；preprint archiveID 用 normalized id；Extra 在原有 `Retrieved with LitFinder | sources | Cited by` 后追加 `\narXiv: {id}`；`to_ris` UR 用 `arxiv_abs_url(paper) or paper.url`。`textutil.arxiv_abs_url` 还修了带 `arXiv:` 前缀会生成双前缀 URL（regex strip）。新增 test_journal_article_with_arxiv_uses_arxiv_url_and_extra（journalArticle+arxiv前缀ID+DOI→DOI保留、url arxiv abs、Extra行、RIS UR）。**已导入旧条目要重导/改 URL 才生效**。
- **About 文案**：只替换字句，不增段/长度：“陪需求方改了又改，从‘再加一个小功能’到发布准备…几十个单元测试…”（旧“历经十几轮…40多个…”）；版本不变此处无数字。
- **实际构建**（v1.12.0）：用 `tools/create_local_code_signing_cert.ps1` 创建/信任当前用户自签证书（CN=LitFinder Local Code Signing；CurrentUser My+Root+TrustedPublisher；仅本机有效）。`build_exe.bat` 实跑 PyInstaller 5.5 → 自动 sign_executable → Get-AuthenticodeSignature **Valid** → onedir `dist/LitFinder/LitFinder.exe` + 38MB `dist/LitFinder-portable.zip`（139 entries，exe/README/LICENSE/SIGNING/依赖，无config，无 `_internal`——5.5 onedir依赖散放同目录）。**踩坑**：首版exe启动报 `ModuleNotFoundError: No module named charset_normalizer.md__mypyc`（requests→charset_normalizer 3.3.0 API，PyInstaller 5.5 漏编译扩展；窗口标题 “Unhandled exception in script”，用 Win32读对话框traceback定位）；build_exe.bat 加 `--collect-all charset_normalizer` 重建→smoke via `cmd /c start`+temp `LITFINDER_CONFIG_DIR`：进程存在、窗口标题 “LitFinder · 文献检索 - LitFinder”、Responding=True、关闭正常。**`Start-Process` 在本环境因 NO_PROXY/no_proxy 字典冲突报错，不是 exe 问题**。
- **信任边界**：自签+CurrentUser root 仅本机有效；run.bat 批处理不可 Authenticode，仍可能被 Windows 问；对外分发仍需 CA 代码签名证书/声誉，不能靠本机root。README/SIGNING 更新实际构建状态、去掉 `_internal` 说法、加本机trust细节。67 tests OK、compile OK；version1.12.0。文档/截图/Android包同步中。

---

## v1.11.1 作者单位补全第三层 + 中文姓名顺序

- **残余记录**：`10.1103/ldqg-xtyn`（Fast and robust implementation of three-qubit quantum gates…, arXiv 2612.40177）OpenAlex/Crossref 的5位作者单位全空，v1.11.0 仍“未提供”；OpenAlex/Crossref 已无更多可查。另合并出现6作者：OpenAlex first author `Li Guan-Qiang`，arXiv `Guan-Qiang Li`，旧 `_names_compatible` 只认 last token 为 family，未匹配造成重复。
- **`aggregate._names_compatible` 修**：在常规 `ta[-1]==tb[-1] + 前 tokens initial_ok` 之外，若 `ta[0]==tb[-1]` 且 ta[1:] 与 tb[:-1] initial-compatible（或对称的 ta[-1]==tb[0] 分支）也匹配。即姓在前 ↔ 名在前；不是任意排列。`Li Guan-Qiang`↔`Guan-Qiang Li`，`Guan-Qiang Li`↔`Li Guan-Qiang` 均 True；normal `Ya-Feng Xue` vs `Guan-Qiang Li` False。测试 AuthorUnionTests 新增 `test_author_union_handles_family_name_first_order`（两份各2 authors，合并2个不去重丢单位，aff 保留）。
- **arXiv HTML 第三层**（`core/enrichment.py`）：`_ArxivHtmlAuthors(HTMLParser)` 只对 span classes `ltx_creator`→新 author dict；其 `ltx_personname` 累积 name；`ltx_role_affiliation` 累积 aff text（去掉 `Affiliation:` 前缀，norm_ws，_union_affiliations 去重）；creator 关闭时 append。`_parse_arxiv_html_authors(html_text)` → list[{'name','affiliations'}]。`_arxiv_html_lookup(papers, session, cancel_event)`：只取 `paper.arxiv_id`（strip `arXiv:`，quote safe '/.'），GET `https://arxiv.org/html/{id}` timeout (5,12)，命中 200 → parse；**最多3次尝试** `MAX_ARXIV_HTML_LOOKUPS=3`，失败/无 HTML 静默。`_apply_arxiv_html_authors(paper, parsed)`：若 parsed 与 paper.authors 等长且逐位 `_names_compatible` → 按位 pairs；否则按兼容 name 找已有 author；只并集已有 author.affiliations，**不新增作者**；有变则确保来源含 arXiv，返回 bool。**绝不请求/解析 PDF**。
- **enrichment 流程**：`enrich_missing_affiliations` 在 OA 批量 +（仅 OA 完全失败时）Crossref 后，再 `unresolved=[p for p in unresolved if not any(a.affiliations for a in p.authors)]`；若还有且未取消 → `html_authors=_arxiv_html_lookup(unresolved,...)`；对每个 `_apply...` 成功 → filled+=1。所以已由 OA/Crossref 补到的不会触发 HTML；无 arxiv_id 也不会。 
- **实测**：真实 `quantum computing, neutral atoms`（4源50 latest）：55 条，目标 idx1，sources OpenAlex·arXiv，doi10.1103/ldqg-xtyn，arxiv_id2612.40177，date2026-12-24，authors **5**，affs **5**，每条 affiliation = `School of Physics and Information Science, Shaanxi University of Science and Technology, Xi’an 710021, China`，elapsed 9.66s。真实 HTML parser 得5作者。测试新增 `test_arxiv_html_author_block_is_last_resort_for_affiliations`（fake session：OA results有 authors但0 aff，然后 HTML fake 5 authors，返回1、5 authors、都aff、calls[1] URL ends /2612.40177、len calls=2无Crossref）。总 **66** tests OK。下载的PDF scratch文件已按用户要求删除，从未读PDF。版本1.11.1。截图/文档已更新。
- 后续如有更多缺单位：先 OpenAlex 批量（有 key 时约1s），无响应才 Crossref，仍无且 arxiv_id 才 HTML（≤3）；再没有就留“未提供”，不无限追。

---

## v1.11 DOI 补单位 / 提示与滚轮 / 去覆盖文案 / 缩放持久化

- **为什么仍“未提供”**：`Minimally destructive…` 在宽查询（`computing, neutral atoms`, 4源, limit50, latest）中只被 DOAJ 返回；DOAJ 记录 11 作者 0 单位，而 OpenAlex/Crossref 的 top50 未返回该 DOI，合并无单位可补。窄查询 `Minimally destructive fast imaging` 时多源都命中所以之前正常。**根因是 top-N 搜索切片，不是解析错误**。
- **`core/enrichment.py`（新）**：`_needs_enrichment(p)` = 有 DOI、非 `is_arxiv_doi(doi)`，且 authors 为空或 all affiliations 为空；`MAX_ENRICH_LOOKUPS=90`,`BATCH_SIZE=30`。`enrich_missing_affiliations(papers, config, cancel_event=None, session=None)`：
  * `_openalex_lookup`：一次 GET `https://api.openalex.org/works` 用 `filter=doi:d1|d2...`、`per-page=len(chunk)`、`select=SELECT`（有 key 带 api_key），结果 `_parse_work`，按 lower DOI 映射。失败/非200/ValueError 静默 continue；cancel_event 每批检查。实测29条1请求0.91s。
  * 对候选逐条 `_merge_into(paper, rich)`（复用 v1.9 作者并集/字段合并，因此新增单位并把 OpenAlex 加入 sources，日期精确化）。`filled` 计 any aff 的条目。
  * 只有 `unresolved and not found`（OpenAlex 整次无任何返回/429/网络失败）才 `_crossref_lookup`：`crossref /works` 用 `filter=doi:a,doi:b...`，`rows=len(chunk)`，`select=CROSSREF_SELECT`，`_parse_item`；之后只对仍无 aff 的候选合并。OpenAlex 有返回但个别无单位时不走 Crossref（实测为1条无用记录多3.6s）。
  * 只做 best-effort 补全：网络失败/取消不影响返回；不删/不新增结果条数；仅补作者/单位/日期等可能额外字段。
- **pipeline 接入**：`core/pipeline.py` import 并 `try: enrich_missing_affiliations(merged,self.config,cancel_event)` 放在本地高级/多词过滤之后、`sort_papers` 之前（补到的精确日期参与最新排序）；`except Exception: pass`。取消标志在补全后再检查返回 cancelled。实测 `computing, neutral atoms`：结果仍56，目标第4，`sources ['OpenAlex','DOAJ']`，11作者11单位（Kyoto University），日期 2026-12-17，elapsed 8.66s。`SearchOutcome.source_counts` 仍只统计搜索源。
- **搜索提示**（main_window `hint`）：明确 AND=空格、逗号(, ，)、顿号(、)、分号(; ；)、AND/&/且/并且；OR=OR/|/或/或者；双引号保留短语；中文自动转英文；未收录词微软翻译确认。删除 `gravimeter 可命中 Marine Gravimeter、gravimeters` 例句。
- **ChevronCombo 滚轮禁用**：`widgets.ChevronCombo.wheelEvent` 只 `event.ignore()`；仅 sort_combo/limit_combo 使用 ChevronCombo（grep确认）；click/keyboard 仍可选。GUI QWheelEvent 发到两个 combo：index 不变、currentIndexChanged 0 次。
- **去覆盖方向文案**：`appSubtitle`「物理 · 量子 · 冷原子 · 光镊　——　多源文献检索」→「多源文献检索」；welcome 页 `welcomeHint`「覆盖：…」删除；AboutDialog `<p><b>覆盖领域</b>…` 段删除。数据源 buttons 的 tooltip（来自 Source.description，arXiv 仍含领域说明）保留；EXAMPLES chips/README 数据源说明表未动（v1.15.3 已移除 EXAMPLES chips，欢迎页不再有快捷词按钮）。
- **缩放 footer + 持久化**：footer `zoom_footer_label` = `v{__version__} · 显示比例 100%`（替换 `v… · MIT`；About 的 MIT License 保留）。`FontZoomController.scaleChanged = Signal(float)`；`set_scale(scale, announce=True)` 变化时 emit（启动恢复用 `announce=False` 不弹 tooltip）。config DEFAULTS 增 `font_zoom_scale=1.0`，load/save 增加有限数字类型分支（float round 2）；`MainWindow.__init__` 里 `_build_ui` 后 `_setup_font_zoom_footer()`：从 config 取、clamp 0.8–1.4、connect signal、`controller.set_scale(saved, announce=False)`、`_on_font_zoom_changed` 同步 footer/config/`_font_zoom_dirty`（仅当不等于 `_font_zoom_saved`）。`closeEvent` 若 dirty→`app_config.save_config(self.config)`，except 忽略。GUI 探针：1.2→footer120%；set1.3→footer130/config1.3；close写 temp config；重启 controller 1.3/footer130%。初始保存 1.0 时无信号不会 dirty，所以不会在探针里误写配置。
- **高级 placeholder 灰**：Qt6.3 对 QSS `placeholder-text-color` 报 Unknown property；`showEvent` 调 `_apply_advanced_placeholder_color`，对 `_adv_fields`（标题、摘要、作者、期刊、cites）用 QPalette.PlaceholderText=QColor("#AEB9C9")。实测 show 后 palette #aeb9c9，global #98a2b3。
- 测试：64 tests OK；新增 `AffiliationEnrichmentTests`（OpenAlex 批量摘要字段/作者并集不重复/来源/日期、429→Crossref 兜底、OpenAlex 有响应无单位不走 Crossref、无 DOI/arXiv DOI/已有单位不请求）与 config 数值 roundtrip。GUI 探针 `.scratch/gui_v111_ui_changes.py`。版本 1.11.0；截图已按 v1.11 重拍（顶部副标题/搜索提示/footer缩放/placeholder/About 文案均更新）。
- **注意**：用户真实运行 v1.10 后 `LitFinder/config.json` 已生成（含迁移的 OpenAlex Key 和 `last_search_query` = `quantum computing，optical tweezers OR ...`），这是用户配置，不要删除/覆盖。之后跑截图/探针必须设置临时 `LITFINDER_CONFIG_DIR`，避免 `closeEvent` 的 zoom 保存或 search 保存覆盖真实配置（特别是 zoom probe）。README/ARCHITECTURE 已删顶部覆盖方向简介。

---

## v1.10 记住上次搜索 / 默认最新 / 便携配置 / 签名分发

- **config 便携化**（`config.py`）：`DEFAULTS` 增加 `remember_last_search=True` 与 `last_search_query=""`。`_app_root()` = frozen (`sys.frozen`) → `Path(sys.executable).resolve().parent`（PyInstaller onedir/onefile 均是 exe 所在目录）；否则 `Path(__file__).resolve().parent.parent` = `LitFinder/`（源码运行）。`config_dir()`：先 `LITFINDER_CONFIG_DIR` 覆盖，否则 `_app_root()`。`load_config()`：源换为便携 `config_file()`；只有当 env 覆盖未设且便携 config 不存在时，才看旧 `_legacy_config_dir()/config.json`（`%APPDATA%\LitFinder`），读后 `migrating=True` 并尝试 `save_config(data)` 写一份便携配置（旧文件不删；目录只读则仍可用旧文件）。`save_config` 结构不变（原子 tmp→replace）。`.gitignore` 加 `config.json` / `config.json.tmp`。设置对话框底部路径标签自动显示新 `config_file()`。**注意**：GUI 探针/测试用临时 `LITFINDER_CONFIG_DIR` 或 mock `_app_root`，不要在仓库里用真实 `load_config()` 触发带 key 的迁移。
- **记住上次搜索**：
  * `SettingsDialog` 加 `remember_last_search_check`（objectName settingsCheck；文案「启动时自动恢复上次搜索词（打开时自动检索一次）」，默认 True），`values()` 返回 `remember_last_search`；`_open_settings` 现在 `new_config=dict(self.config); new_config.update(dlg.values())`（否则会丢掉 last_search_query），若新值为假则 `new_config["last_search_query"]=""`，再比较/保存/重建 pipeline。
  * `MainWindow._launch_search` 第一行 `_remember_last_search(raw)`：仅当 remember 为真且 raw.strip() 非空、不同于旧词时写 `self.config["last_search_query"]=query` 并 `app_config.save_config`（except 吞掉只读失败）。仅存搜索框原文最新一条，不存历史/高级条件。
  * `MainWindow.__init__` 增 `_startup_restore_done=False`；`showEvent` 首次显示时启动 `QTimer.singleShot(0, self._auto_restore_last_search)`。`_auto_restore_last_search`：remember 真、last 非空、`_job is None`、`search_input` 为空 → `search_input.setText(last)` 并 `_start_search()`（正常流程：本地词典/中文翻译确认/数据源等）。未 show 前不跑；关闭/空词不跑。
- **默认最新排序**：`sort_combo.addItems(SORT_LABELS)` 后 `setCurrentIndex(1)`（label = 「最新优先」）；不改 `SORT_MODES` 顺序，仍可手动选 relevance/cited；v1.7 切换重搜逻辑不变。旧 v1.7 `gui_v17_sort_flow.py` 的“默认 relevance→切 latest 触发重搜”探针前提已变，不再代表当前默认（核心/源端 sort 单测不受影响）。
- **签名/分发**（本轮未构建 exe）：新增 `docs/SIGNING.md` 与 `tools/{create_local_code_signing_cert,sign_executable,unblock_files}.ps1`；ps1 全 ASCII 以兼容 Windows PowerShell 5.1 的无 BOM 读取；`build_exe.bat` 开头定义 `PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`（绝对路径，避免 PATH 缺 powershell）。构建成功后：若 env `LITFINDER_SIGN_THUMBPRINT` / `LITFINDER_SIGN_PFX`（+密码）或 `tools\local-signing-thumbprint.txt` 存在→调用 sign 脚本，签名失败则 exit；否则打印未签名警告。onedir 分支复制 README/LICENSE/SIGNING 到 dist\LitFinder 并 Compress-Archive 成 `dist\LitFinder-portable.zip`（免安装；解压整个目录）。sign 脚本：证书源 thumbprint/PFX/本地自签名；`Set-AuthenticodeSignature -HashAlgorithm SHA256`+ DigiCert RFC3161 timestamp（失败 warning 后无时间戳重试；有 `-NoTimestamp` 供离线/测试）；随后 `Get-AuthenticodeSignature` 打印状态/签名者。`create_local_code_signing_cert.ps1` 用 `New-SelfSignedCertificate -Type CodeSigningCert` 写入 CurrentUser\My，并把 `.cer` 导入 CurrentUser\Root + TrustedPublisher（**只本机当前用户信任，公开分发无效**；文档说明自签风险/清除方式）。`unblock_files.ps1` 递归 `Unblock-File` 清除 Zone.Identifier（MOTW 导致 run.bat/exe 每次安全警告的常见原因）。文档说明公开分发必须受信任 CA 的 OV/EV Authenticode 证书或开源 signing 服务；证书申请需用户本人/单位，SmartScreen 新证书声誉、时间戳、勿关闭 Defender/UAC。实测：用 csc 编无签名 hello.exe，临时自签证书签名后 `SignatureType=Authenticode`、SignerCertificate 指纹匹配、未信任状态 UnknownError（预期，未导入根）；测试后已删临时证书/exe；未修改系统信任库。build 本轮未实际运行。
- **测试**：ConfigTests 新增 `test_portable_config_migrates_legacy_appdata`（mock `_app_root`、临时 APPDATA；旧 key 迁移、旧文件保留、remember 默认 True、last_search_query ""）；共 **62** tests OK。GUI 探针 `.scratch/gui_v110_remember_settings.py`（临时 `LITFINDER_CONFIG_DIR`）：默认 sort index=1 “最新优先”；remember checkbox 存在/checked True/values；首次 show 且有 last 词时调 `_start_search` 且输入 cold atoms；remember False 或 last 空不调；`_remember_last_search` 写临时 config、关闭后不写。
- 文档版本 1.10.0；README 顶部 v1.10 段、设置/排序/打包/目录树/已知限制已更新；`docs/SIGNING.md` 新增。截图待重拍（设置新复选框、默认排序显示最新；版本 footer 1.10.0）。

---

## v1.9 提示可关 / resize 锚点 / LaTeX / 并集合并 / 收起闪烁

- **notice banner**：`MainWindow._make_results_page` 的 `self.banner` 改为 `self.notice_bar` QFrame（objectName `noticeBar`，布局 `QHBoxLayout`：`banner` QLabel objectName `noticeText` + `notice_close_btn` QPushButton objectName `noticeCloseBtn`，文本 “×”，tooltip “关闭提示”）。`_show_notice_plain/html` 设 `notice_bar` 的 `level` property并 repolish bar+text，显示 bar；`_hide_notice` 隐藏 bar；`_on_input_changed` 查 `notice_bar.isVisible()`；关闭按钮 `clicked→_hide_notice`。QSS：`QFrame#noticeBar`/`[level="info"]`、`QLabel#noticeText`、`QPushButton#noticeCloseBtn`；旧 `QLabel#notice` 移除。点击 x 只是当次隐藏，下一次 `_show_notice*` 仍会出现。
- **resize 锚点**：`MainWindow.__init__` 增 `_view_anchor`（当前顶部可见卡 + 距滚动顶偏移）与 `_resize_anchor`（本次 resize 前冻结的 anchor）。`_make_results_page` 连 scrollbar：`valueChanged→_remember_view_anchor`（O(已加载卡片)：第一个 `card.geometry().bottom() > value` 的卡片）；`rangeChanged→_after_scroll_range_changed` 先 `QTimer.singleShot(0,_remember_view_anchor_after_layout)` 且两回调/`_remember_view_anchor` 在 `_resize_freeze_active` 时 return。**关键**：Qt 在把 Resize 事件送到主窗口前已经把子控件几何改了（首次 `_capture_resize_anchor` 重新用当前几何会记到错卡片）；所以 `_resize_freeze_start` 的 `_capture_resize_anchor` 直接使用 resize 前由滚动记住的 `_view_anchor`（fallback 才 fresh read）。`_finish_resize_freeze` 启用 layout、invalidate、activate 后 `_restore_resize_anchor`：`sb.setValue(clamp(card.geometry().top()+offset))`；valueChanged 更新 `_view_anchor`。`_clear_cards` 清两个 anchor；`_append_cards` 末尾 QTimer0 记忆。实测 1400×900→1000×600 顶部第4卡 offset37 保持，scroll 由 1055 变 1193。拖拽期间不新扫描；仅滚动/range 变化时一个小循环。
- **LaTeX 轻量渲染**：新 `core/mathtext.py`。`has_latex(text)=re.search(r"[$\\]|(?:\^|_)\s?[\w{]",text)`。`render_math_text(text)`：无 TeX 直接 `html.escape(...).replace("\n","<br>")` fast path；有则 `_convert` 递归：
  * 先处理 `\ifmmode...\else...\fi{}`→第一分支；把 `$$…$$` 规整；扫描 `$…$`（找下一个非前导 `\$` 的 `$`）内部递归；
  * `\command`：`_SPACE_COMMANDS` / `_DROP` / `_GREEK` / `_SYMBOLS`；`frac/dfrac/tfrac`→ a/b；`sqrt`→√(a)（可选 [n]）；`_PLAIN_WRAPPERS`（mathrm/textrm/text/mbox/operatorname/ensuremath…）→递归内容；`_BOLD_WRAPPERS`→`<b>`；`_ITALIC_WRAPPERS`→`<i>`；`mathbb`→映射 ℝ/ℤ…；`textsuperscript/subscript`→sup/sub；`phantom/hspace/label/cite/begin/end…` 删参数；`rule` 删两个参数；`left/right` 吞分隔符。未知命令丢名保参数（后续花括号被正常 unwrap）。
  * `^`/`_`→`<sup>/<sub>`（`_read_arg` 支持 `{...}`、单字符、单 command 及其参数：修过 `x_\mathrm{eff}`）；`{...}` unwrap；转义 `&<>`；`~`→space。
  * 全部 HTML-escaped；未知命令不会 raw 输出。单元测试 MathTextTests 4 个：${}^{171}\mathrm{Yb}$、x_\mathrm{eff}、frac/sqrt、ensuremath/ifmmode、HTML 转义、phantom、fragment highlight 保标签。速度：样例 4KB 文本渲染约 0.5ms（纯 Python 正则/扫描，无第三方/无 MathJax/无 WebEngine）。
  * **PaperCard 集成**：`__init__` 算 `_title_has_math/_title_rendered`；`_build` 算 `_abstract_has_math/_abstract_rendered`（仅当 has_latex 时 render，一次缓存）；`_update_title_text(term)` / `_update_abstract_text(term)`：有 math→RichText +（term 时 `highlight_html_fragment(rendered,term)` 否则 rendered）；无 math→原来的 plain / `highlight_text_html`。`_apply_find_highlights` 调这两个 helper；`widgets.highlight_html_fragment` 用 `re.split(r'(<[^>]+>)', fragment)`，非 tag 段 `html.unescape→highlight_text_html→escape`，保留 `<sup>/<sub>/<i>`，`background-color` 只加在文本。现有 find 测试/复制/选中保持。
- **合并逐字段并集**：`aggregate.py` 新增 `_author_tokens`（NFKC、去点、Family,Given→Given Family、`\w+` token）、`_names_compatible`（token 数组相等，或同长度同姓（最后一个 token）且各给定名 token相等/一个为另一个的首字母）、`_preferred_author_name`（匿名→具名；去空格后更长者胜）、`_affiliation_key`（NFKC casefold、破折号归一、去非\w）、`_union_affiliations`（去重并集）、`_merge_authors`（两列表同长度且每对 compatible或匿名占位→按位置合并；否则按可兼容姓名匹配；per-author aff 并集、名字取更完整）。`_merge_into` 用 `dst.authors=_merge_authors(...)` 替换旧的 `_author_quality(src)>...` 整份替换（`_author_quality` 现不再用于 merge，可保留为工具）。其它字段逐个：abstract 取更长；venue 取非 arXiv 正式；kind preprint 可升级；DOI formal 优先；cited max；date 取更完整前缀；url/landing_url/pdf_url/oa_url/arxiv_id/volume/issue/pages/issn 缺则补；ids setdefault 并集；sources 并集。新增 AuthorUnionTests 3 个：Bergonzoni 全名+单位并集、Anonymous→具名保留单位、作者数不一致姓名匹配；旧 anonymous 测试通过；实测 Fault-Tolerant… 6作者 26单位（vs 原 15），Matteo Bergonzoni 全名保留。
- **收起闪烁修复**：`PaperCard.set_expanded` 末尾、`toggle_translation` 末尾 `self.layout().activate()`。探针：修复前 collapse translation 首 tick card h 476/ detail 268 → 下一 tick 376；修复后首 tick 376；collapse card 247/139→104 同样立即。原理：隐藏子控件后不要等下一轮 queued layout 才更新卡片高度（会先绘出空白帧）。`layout.activate()` 只处理本卡，开销小。
- **两篇单位核实**：真实 2026-12-26 API：Minimally destructive fast imaging…（10.1103/yk8d-43rk）OpenAlex 11 作者 11 aff、Crossref 11/11、merged sources OpenAlex+arXiv+Crossref+DOAJ 11 aff（首单位 Kyoto University）；Fault-Tolerant…（10.1103/n1ll-yxtt）OpenAlex 14 aff、Crossref 15 aff、合并后 26 aff（首单位 CNRS / Institut de Science… / Université de Strasbourg）。GUI 实测首单位 label 分别 “第一单位：Kyoto University” / “第一单位：University of Strasbourg”。arXiv 版本无单位（0 aff）且可能没有正式 DOI；DOAJ Fault-Tolerant 记录只有 6 作者 0 aff。若用户当时看到“未提供”，最可能是只得到 arXiv/DOAJ 的记录或 OpenAlex/Crossref 未勾/失效。修复：并集合并 + 推荐重搜，仍不能凭空给 arXiv-only 无 DOI 记录补单位。
- **测试**：`AuthorUnionTests` 3 + `MathTextTests` 4 → 总 **61**（v1.8 的 54 基础）。`compileall` OK。GUI 探针：banner close visible→false；anchor 第4条 offset37 保持；LaTeX 卡片/高亮见上；flicker 首 tick 最终高度。
- 备注：截图 docs 需按 v1.9 重拍（banner 有 ×、版本 footer、新提示）；`mathtext.py` 纯 Python，Android handoff v1.7 快照未同步。

---

## v1.8 未知中文搜索词 → 自动尝试微软翻译（仍弹确认框）

- **目标**：词典没有命中的中文片段，以前只能弹出“有未识别的中文词”并让用户手填英文；现在在点击搜索后自动用微软 Edge 端点（`to=en`）翻译这些短词，再把候选英文检索式放回原 `QueryEditDialog` 确认/编辑，**不自动直接开搜**。
- **`glossary.py`**：
  * `QueryPrep` 新字段 `query_template`：在 `translate_query` 中，对最终 query 里的每个未知中文 run（`_CJK_RUN_RE.findall(out)`）生成带编号占位符 `__LF_UNK_i__` 的模板（`_build_query_template`），再做与普通 query 相同的分隔符空格规范。
  * 未知 run 现在在中文布尔符替换后的 `out` 上识别/编号；因此“全未知中文 + 中文 或/并且”的 `untranslated_terms` 会拆为各中文词，模板保留 `OR/AND`（旧版全未知会原样保留 raw 中文）。现有 `query`/`translated` 语义对旧例子不变。
  * `fill_query_template(prepared, translations)`：按 `untranslated_terms` 顺序把占位符替换为译文（norm_ws），再规范化分隔符，返回最终英文 query；不会把译文当 raw 再走词典，避免二次误替换已翻译部分。
  * 模板例：`冷原子 未知词` → `cold atoms __LF_UNK_0__`；`未知词 或 神秘词` → `__LF_UNK_0__ OR __LF_UNK_1__`；`冷原子、未知词` → `cold atoms、 __LF_UNK_0__`。
- **`core/translation.py`**：`_request_translation(session,texts,to_lang,from_lang="")` 是通用请求；旧 `_post(session,texts)` 仍固定 to=zh-Hans（translate_paper 不变）。新 `translate_terms(terms,to_lang="en")`：strip 输入；空列表直接 ok；用数组向同一 `translatetext` 端点 POST、to=en；429 等1.5s重试一次；解析 `_extract_texts` 并检查数量/空串；返回 `{ok,translations,provider,message}`，网络异常不抛。
- **`workers.QueryTranslationJob(QObject)`**：daemon 线程调用 `translate_terms(self.terms)` → `done.emit(payload)`；由 `MainWindow._query_translation_job` 持有。
- **MainWindow 流程**：
  1. `_start_search()` 顶部 `_query_translation_token += 1`（使旧翻译回调失效）；正常校验（raw/长度/源/年份/高级）。
  2. `prepared = pipeline.prepare_query(raw)`。若 `prepared.untranslated and prepared.untranslated_terms and not _sort_research` → `_translate_unknown_query(...)` 启动 `QueryTranslationJob(prepared.untranslated_terms)`；toast “内置词典未找到中文词，正在自动尝试微软翻译…”，**立即 return**（不阻塞 UI）。
  3. `_on_query_translation_done(token, raw, prepared, payload, adv, src_ids, yf, yt)`：token 不匹配/输入已改 → 忽略；`_query_translation_job=None`。若 payload ok 且 translations 数量匹配且非空 → `fill_query_template`，弹 `QueryEditDialog("已自动翻译未识别的中文词", ...)`，说明显示原词→译文；initial = 填好的 query。否则弹旧 `QueryEditDialog("有未识别的中文词", ...)`，说明保留“已被省略”+ 微软翻译失败原因。
  4. `dlg.exec()` 后：取消 → 清 toast return（旧当前结果/输入保持）；`new_text != raw` → 设 `search_input` 为新文本并 `_start_search()`（revalidate + 把英文送搜）；`new_text == raw` → 沿用原 prepared，调用抽出的 `_launch_search(...)` 直接开搜（旧“按原词搜”行为）。`_clear_toast`。
  5. `_launch_search(raw,prepared,adv,src_ids,yf,yt)` 是从旧 `_start_search` 后半段抽出的原样代码：cancel 旧 `_job`、`_reset_for_new_search`、query_hint（prepared.translated 时）、`SearchOptions(query=raw,...)`、new SearchJob 等。没有改搜索逻辑。
  6. `_cancel_search()`/`closeEvent()` 也 `_query_translation_token += 1`。`_reset_for_new_search` 不改翻译 token（由回调控制）。
- **既有行为保持**：已知词典中文（如 `冷原子`）不进入翻译分支、不调用 `translate_terms`；排序重搜 `_sort_research` 分支仍跳过未知弹窗/翻译；`TranslationJob` 卡片标题摘要翻译完全独立。
- **UI 提示**：搜索 hint 末句改 “中文自动转英文；未收录词会自动尝试微软翻译并弹窗确认。”；tooltip 加“只发送未知短词；结果仍弹窗确认”。对话框成功截图 20_unknown_auto_translate.png。
- **验证**：真实 `to=en` 端点在 0.52s 返回 `奇异词→Strange words` 等；GUI 实测 `冷原子 奇异词` → 成功对话框标题“已自动翻译未识别的中文词”，预填 `cold atoms Strange words`，accept 后 job 启动；mock 500/网络失败时回退旧标题“有未识别的中文词”、预填 `cold atoms`、含失败原因；已知 `冷原子` 调用 translate_terms 次数 0。单测：新增 query_template/fill 3 组断言、translate_terms 成功/顺序/空输入、500 失败 → 总 **54**。
- **注意**：翻译是机器结果（可能术语不标准），必须用户确认；仅未知中文短词发送微软、点击搜索才触发；失败不会阻断原有人工编辑回退；没有缓存翻译结果（不像卡片翻译的 per-paper cache），每次点搜如有未知词会再请求，除非用户已接受英文 query 并回填输入框（后续搜索无中文）。

---

## v1.7 排序切换 = 重新检索（源端排序）

- **问题**：v1.6 前 `SearchOptions.sort` 只在 pipeline 最后 `sort_papers(merged, options.sort)` 用；各源始终按相关度取 top N。`MainWindow._on_sort_changed` 只 `sort_papers(self._papers, mode)` 后重建 cards（不联网）→ 切最新/被引只是把同一批 relevance top N 本地重排，不是真正“该排序的 top N”。
- **管道**：`pipeline.run_one` 调 `src.search(..., advanced=options.advanced, sort=options.sort)`；所有 source 的 `search()` 增加末尾可选 `sort: str = "relevance"`（base.py + 9 个实现；旧调用不传保持原行为）。`SearchOptions.sort` 本来就存在 (`relevance|latest|cited`)。v1.14：INSPIRE-HEP latest→mostrecent / cited→mostcited；Europe PMC latest→`P_PDATE_D desc` / cited→`CITED desc`；DataCite latest→`-created`（cited 尝试 `-citationCount`，400 回退 relevance）；HAL latest→`producedDateY_i desc`，cited 回退 relevance。新源 description 均以“倾向…”写学科提示，由 QPushButton tooltip 显示；Europe PMC/DataCite/HAL 默认关，INSPIRE 默认开。
- **源端映射**（实测 200 + 排序有效）：
  * OpenAlex：latest → `params["sort"]="publication_date:desc"`；cited → `"cited_by_count:desc"`；relevance 不设 sort（默认 search relevance）。**v1.6 摘要补充池仅在 `sort_key=="relevance"` 时启用**（`if not adv_active and sort_key == "relevance":`），否则会打乱源端排序的 top-N 语义。
  * Crossref：latest → `sort=published&order=desc`；cited → `sort=is-referenced-by-count&order=desc`；relevance 默认 score。真实 Crossref latest 返回 2026-12-24、cited top 396。
  * arXiv：latest → `sortBy=submittedDate&sortOrder=descending`；cited 无被引数 → 保持 relevance。`sortBy` 变量 `arxiv_sort`。
  * DOAJ：latest → `params["sort"]="created_date:desc"`（DOAJ 只支持 created_date 近似；不是出版日期；`published_date`/`default` 实测400）；cited 无被引数 → 保持 relevance（`sort` 仅 latest 加）。
  * Semantic Scholar：`/paper/search` 不支持 sort（swagger 只在 `/paper/search/bulk` 定义 sort；bulk 忽略 limit、实测返回 1000 条且匿名常 429），本轮保留原 relevance 取回并参与总排序。`search()` 接受 sort 参数但忽略。
- **UI**：`_on_sort_changed` 不再本地重排；若 `self._job is None and self._last_outcome is None` 则 return（还没搜过），否则 `self._sort_research = True` → `self._start_search()` → finally 清 flag。`_start_search` 会：校验当前输入/年份/高级/来源/上限 → 若有旧 job cancel 并 `_gen+=1` → `_reset_for_new_search` → 用当前 `SORT_MODES[self.sort_combo.currentIndex()]` 构造 SearchOptions → 新 SearchJob。因排序切换重跑 `_start_search`，若查询含之前“接受不改”的未识别中文片段，unknown 弹窗条件加了 `and not getattr(self, "_sort_research", False)`，排序切换不会再弹第二次。`_reset_for_new_search` 清 `_last_outcome`；若搜索进行中改排序，`_job` 非空所以会取消旧 job、用新 sort 重发。sort_combo tooltip 更新说明源端排序 + S2 例外。
- **语义**：每源仍取所选 `limit` 20/50/100（默认50），不是全库；但源端按 selected sort 给 top N，合并（`merge_results` 仍按 source rank 加权 score；`sort_papers` 按日期/被引主排序，score 只作 tie-breaker）再显示。最新排序下全文 just-mention 的新文献（OpenAlex 全文检索）可能排最前，属纯日期排序的预期；想更相关切回 relevance。
- **验证**：真实 gravimeter 4源 limit20：relevance 76 / latest 75 / cited 76；latest `date_sort_key` 序列降序 true；cited `cited_by` 降序 true；top20 与旧 relevance top20 重叠 latest 0、cited 2；GUI 初搜后 setCurrentIndex(1) 触发新 job gen1→2、outcome.options.sort=latest、top 标题换新；改排序时旧 job 取消由 `_start_search` 现有逻辑保证。
- **测试**：新增 2 → 总 **51**：`test_pipeline_passes_sort_mode_to_sources`（FakeSource 记录 query/sort/limit）、`test_openalex_sort_params_and_no_supplement_for_sorted_modes`（mock new_session，latest/cited 参数正确且只发 1 个请求=不补摘要池）。v1.6 阶段的 LinkRepairAndCoverageTests 4 个仍在。
- **注意**：`main_window.py` 不再 import `sort_papers`（已无用）；`pipeline.py` 仍用。`_last_outcome` 在 `_reset_for_new_search` 置 None，`_on_search_finished` 置 `_job=None`。

---

## v1.6 原链修复与摘要覆盖

- **Paper 新字段 `landing_url`**（`core/models.py` 末尾，default ""）：目前只有 Crossref 能可信地推导出“比 DOI 跳转更可靠”的出版社页时才写入；`to_dict` 随 dataclass 自动带上。
- **SciEngine 坏链**（报告案例 DOI `10.3724/j.issn.1000-3045.2026z104098`，Marine Gravimeter）：doi.org 302→`https://www.sciengine.com/doi/…2026Z104098` 200，但 SciEngine 该通用路径渲染为文章不存在；实际文章页为 `https://www.sciengine.com/BCAS_CH/doi/…2026Z104098`（或 bulletin.cas.cn）。Crossref `resource.primary.URL` 只有通用路径，但 `short-container-title = BCAS_CH` 给出期刊代码。
- **修复函数 `textutil.sciengine_landing_url(resource_url, venue_short, doi)`**：严格要求短码符合 `^[A-Z][A-Z0-9_]{1,24}$`（普通缩写如 “Bull. Chin. Acad. Sci.” 被忽略）、host 为 sciengine.com/www.sciengine.com、resource path=^/doi/(.+)$、后缀与 doi 大小写不敏感相等 → 返回 `https://www.sciengine.com/{short}/doi/{原样后缀}`（后缀取自 resource URL，保留 Crossref DOI 小写 z 对应的原 URL 大写 Z）。其他情况返回 ""。
- **Crossref 接入**：`SELECT` 加 `short-container-title,resource`；`_parse_item` 取 `short-container-title[0]`、`resource.primary.URL`、normalize DOI → `landing_url = sciengine_landing_url(...)`；`aggregate._merge_into` 若 dst.landing_url 空则复制 src.landing_url（DOI/标题等合并逻辑不变）。
- **原文选择**：`preferred_article_url(paper)` = 有正式 DOI 时优先 `landing_url`，否则 `https://doi.org/<doi>`；无正式 DOI 时 `landing_url` 或原 `paper.url`。arXiv DataCite DOI 仍不算 formal（旧规则保持）。卡片 `原文` tooltip 若检测到 `primary_url != formal_doi_link(doi)` 则显示“已修正出版社链接：… \n 正式 DOI：… ”，否则仍“通过正式 DOI 打开出版社页面”。被引窗口也走 `preferred_article_url`。真实 gravimeter 搜索中目标记录已带正确 landing_url；无修复线索的其他出版社仍走 DOI，无法保证全部坏链。
- **OpenAlex 摘要补充池**（`core/sources/openalex.py`）：
  * `_simple_single_term(query)` = 去掉两端空白后匹配 `^[A-Za-z0-9][A-Za-z0-9-]{0,63}$` 的单个词；多词/引号/OR/高级条件不走。
  * 主 `search=` 请求与解析成功后，对简单单词追加一次 `filter=abstract.search:{keyword}`（沿用年份 filters 和 api_key，per-page=min(limit,100)，timeout 同 API_TIMEOUT；失败/异常静默忽略）。
  * 过滤：raw id 不与主结果重复；解析的 DOI / title_key 不与已有重复；要求 `keyword` 不在 title 中而在 abstract 中（即 abstract-only）。
  * `_merge_abstract_supplement(main, extras, limit)`：取 `take=min(len(extras), max(1,limit//4))`；保留 main 前 `limit//2` 不动；`rest_budget=limit-head-take`；把 main 的 `head:head+rest_budget` 与 extras 交替插入；丢弃尾部被挤掉的 main。main 空直接 extras[:limit]。始终保持 ≤limit；例如 limit50 时 max 12 条摘要-only 进入（主结果前 25 不变，第 26+ 位交替）。
  * 实测 `gravimeter` limit50：OpenAlex 50(全标题)→**38标题+12摘要-only**；4源合并 177→182 条，摘要-only 27→39。extras 对 pipeline `deduped[:limit]` 后源计数约 49 仍≤50。
- **搜索范围/UI 提示**：`main_window` 搜索框下 hint 改成“搜标题 / 摘要 / 全文（各源略有差异）。英文单词直接输即可：gravimeter 可命中 Marine Gravimeter、gravimeters。多词默认 AND；可用 OR；中文自动转英文。”；tooltip 说明 OpenAlex/arXiv/DOAJ/Crossref 字段差异与“每源只取上限内 top”。不算 universal 全库：OpenAlex `search`=title/abstract/fulltext；arXiv `all:`=all fields；DOAJ=article metadata；Crossref=query.bibliographic 主要题录；Semantic Scholar 需 key（匿名常429）。`_normalize` 去空格标点后子串包含 → `gravimeter` 命中 Marine Gravimeter / gravimeters；作者 keywords 无独立 OpenAlex 检索字段（keywords.search 400 实测）。
- **测试**：`LinkRepairAndCoverageTests` 4 个 → v1.6 阶段总 **49**（v1.7 加 2 个排序测试后总 51；SciEngine helper 的正例+短码/大小写/主机/路径/DOI不匹配反例；Crossref `_parse_item` 真实样 shape 生成 landing_url 与 preferred；merge 保留 landing；补充池 50→38+12/20→15+5、前 25 不动、limit/交替/单词判定）。
- v1.5 图标（补充记录）：`theme.logo_pixmap` 改为白底圆角方块 + 纯黑几何 L + 纯黑镜环/手柄，无渐变/金色；`assets/litfinder.ico`（16–256）、`litfinder_512/256.png` 同步。

---

## v1.4 关键设计（字体/缩放性能/选中/翻译）

- **Times New Roman + 中文回退**：`app.create_app` 的 `_pick_font_families()` 返回 `["Times New Roman", "Microsoft YaHei UI", "Segoe UI", "Arial"]`（按本机可用性），`QFont.setFamilies(...)` 设给 app 字体；`QTextLayout.glyphRuns` 实测中文 glyph→Microsoft YaHei UI、拉丁/数字→Times New Roman。中文仍为原来的微软雅黑；缺失 TNR 时回退 Liberation Serif/Georgia。
- **快速字体缩放（取代 v1.3 的 app.setStyleSheet(scale)）**：`theme.font_roles()` 从原 QSS 解析 `objectName → base px`（每个 font-size 行都有 `#Name`，新增翻译样式共 76 个角色）；`style_sheet_without_font_sizes()` 用正则去掉全部 `font-size` 后作为 `app.setStyleSheet`（启动时只设一次，之后缩放永不再重设）。`FontZoomController` 保存 `_roles` 与 app 基础字体：`_apply_widget_role(w)` 拷贝 `w.font()` 并 `setPixelSize(round(base*scale))`；`set_scale` 只做 `app.setFont(base*scale)`（约 0.2ms）+ `for w in app.allWidgets(): _apply_widget_role(w)`（约 370 个匹配）+ `QTimer` 对话框 hfw fit，不调用 `setStyleSheet`。实测 `set_scale` 2.2s → 26–63ms。
- **新控件的字号**：`FontZoomController` 是 app 级 eventFilter，在 `QEvent.Polish` 时给新 widget 套当前比例的角色字号（新搜索结果卡片、翻译框、新打开的对话框都会自动生效）；`app.setFont` 负责无角色控件的基础字体。字体角色/字号仍支持 80%–140%、步长 10%；`Ctrl+Wheel` 通过 150ms 的 `QTimer` `_pending_scale` 合并连续滚动，`_flush_wheel` 一次 set_scale；Ctrl+=/- 即时，Ctrl+0 reset。
- **窗口 resize 提速**：`MainWindow` 在 `__init__` 里 `installEventFilter(self)`；`eventFilter` 收到 `watched is self && QEvent.Resize && isVisible()` 时调用 `_resize_freeze_start`: `self.layout().setEnabled(False)` 并重启 180ms 单次 `_resize_settle_timer`。连续 resize 期间不重排（原生 resize 调用 6–10ms）；停手后 `_finish_resize_freeze` setEnabled(True)+invalidate()+activate() 一次重排（约 0.3–0.4s）。`closeEvent` 停 timer 并 finish。20 张展开卡时旧逻辑每下 110–160ms；代价是拖动中卡片区短暂保持旧宽度。
- **文字可选中 / 第一单位点击判定**：`PaperCard` 的 title_label、date_label、venue_label（ElidedLabel）、first_unit_label（ElidedClickableLabel）都设 `TextSelectableByMouse`；abstract/authors/DOI/sources 本来就可选中；翻译标题/摘要同样可选中。`ClickableLabel` 重写：mousePressEvent 记录局部位置→mouseReleaseEvent 先调用 QLabel 的默认处理（让选择生效）；仅当 `not hasSelectedText()` 且释放位移 ≤ `QApplication.startDragDistance()` 才 emit clicked()。故在收起的单位上拖动选字不会误展开，纯单击仍 toggle_unit；Ctrl+C 已验证能从选中文本复制到剪贴板。
- **翻译链**：`core/translation.py::translate_paper(paper)` 使用微软 Edge 免 Key 消费端点 `POST https://edge.microsoft.com/translate/translatetext?from=&to=zh-Hans&isEnterpriseClient=false`，headers Content-Type: application/json + 桌面 Chrome UA，body=`json.dumps(["标题", "摘要块1", ...], ensure_ascii=False)`。`_split_chunks` 按1800字符+空白切分；`_extract_texts` 取每项 `translations[0].text`；429 等1.5s重试一次；返回 `{ok,title,abstract,provider,message}`，绝不抛网络异常。隐私：点击卡片翻译只发送该条公开标题/摘要；v1.8 点击搜索遇未知中文短词时额外只发送这些短词（to=en），见 v1.8 节；无 key、无历史信息。
- **翻译 UI/线程**：`workers.TranslationJob(paper)` 后台 daemon 线程 `translate_paper` → `done` signal。MainWindow `__init__` 有 `_translation_jobs: {job: (card, paper)}` 与 `_translation_cache: {id(paper): payload}`；`_append_cards` 连接 `card.translation_requested`；`_translate_card`: `_translating` 忽略；已有 `card._translation` → `toggle_translation()`；有 cache → `set_expanded(True)+apply_translation_result(cached)`；否则 `set_expanded(True)` → `card.begin_translation()`（按钮“翻译中…”禁用，译文框显示“正在联网翻译…”）→ job，`job.done` lambda → `_on_translation_done`（pop 映射，成功才写 cache，再 card.apply_translation_result；捕获 RuntimeError 防排序重建后卡已删）。`_reset_for_new_search` 清 jobs+cache。PaperCard.detail 在 abstract 后插入 QFrame#translationBox（note + translatedTitle + translatedAbstract，均可选中），按钮 `translateBtn` 紧靠 zoteroBtn 后；`set_expanded(False)` 隐藏翻译框并把按钮还原“翻译”（缓存仍在）；translate 成功/失败都会显示框；成功时按钮“收起翻译”；再次点击卡片按钮走 `toggle_translation` 隐藏/显示不再联网。
- **About**：`AboutDialog` 正文含 Ctrl+F、字体缩放说明，以及“一位在 DeepSeek Harness（DSH）里值班的 coding agent，模型 deepseek-flash，历经十几轮‘再加一个小功能’的友好磋商……”的诙谐声明，不含用户名/具体对话/用户信息（v1.4）。
- **测试**：45 个单元测试（新增 `TranslationTests` 的 `_split_chunks` 不丢词/限长、`_extract_texts` 形态校验、mock `_post` 验证数组请求/分块/成功/500 失败、`font_roles` 角色数与 QSS 无 font-size、highlight 安全转义等）。

## v1.3.1 正式 DOI 原文链接

- **DOI 分类（`core/textutil.py`）**：`is_arxiv_doi(doi)` = `arxiv_id_from_doi(doi)` 非空（`^10\.48550/arxiv\.`，即 arXiv DataCite DOI）；`formal_doi(doi)` 仅返回非 arXiv DOI；`formal_doi_link(doi) = doi_link(formal_doi(doi))`；`preferred_article_url(paper)` = 正式 DOI 链接优先，否则回退 `paper.url`；`arxiv_abs_url(paper)` 用 `paper.arxiv_id`（或从 arXiv DOI 解析）拼 `https://arxiv.org/abs/...`。
- **合并优先级（`core/aggregate.py::_merge_into`）**：若 dst.doi 为空→取 src.doi；若 dst.doi 是 arXiv DOI 且 src.doi 非 arXiv → 用正式 DOI 覆盖；正式 DOI 已存在则不被之后来源的 arXiv DOI 覆盖。其余字段合并逻辑不变（url 仍可能保留先到的 arXiv 地址，但 UI 不再依赖它作为正式版链接）。
- **原文链接（`ui/widgets.py::PaperCard`）**：构建 actions 时 `primary_url = preferred_article_url(paper)`；有正式 DOI 时 tooltip 显示「通过正式 DOI 打开出版社页面：https://doi.org/...」；若同时存在 `arxiv_id` 且 arXiv abs URL 与 primary_url 不同，就额外加一个 `arXiv ↗` 按钮（打开 https://arxiv.org/abs/{arxiv_id}）。旧 `paper.url` 仅作无正式 DOI 时的回退。`PDF`/`OA` 对比对象改为 `primary_url`。
- **被引列表行**：`citations_dialog._make_row` 的「原文 ↗」也通过 `preferred_article_url(p)` 取正式 DOI 链接（只有 arXiv DOI 时回退原 url）。
- **实测（关闭 OpenAlex）**：只用 arXiv + Crossref + DOAJ 查 `gray-molasses nanophotonic`，目标 venue=PRX Quantum、原 url=arXiv、pdf=arXiv、doi=10.1103/5l6x-4377（Crossref 补的正式 DOI）；`preferred_article_url` 给出 https://doi.org/10.1103/5l6x-4377，卡片按钮「原文」点击 URL 即 DOI、「arXiv ↗」点击 URL 为 arXiv abs；只有 arXiv DOI 的构造卡片仅 1 个「原文」且回退 arXiv。单测 42 通过。

## v1.3 关键设计

- **卡片交互/布局**：`PaperCard` 的标题、年月、期刊为普通 `QLabel`（不可点、无手型）；只有 `first_unit_label` 是 `ElidedClickableLabel`，`clicked → toggle_unit()`。`_expanded`（详情：摘要/作者/数据来源/DOI）与 `_unit_expanded`（仅第一单位换行全文）独立；有效单位展开 = `_expanded or _unit_expanded`。`toggle_unit()` 在 `_expanded=True` 或无单位时不动作（此时单位已全显/无内容）；`set_expanded(False)` 同时清 `_unit_expanded`；详情展开不依赖单位点击。
- **meta 三元素同行**：同一条 `QHBoxLayout` 放 `ElidedLabel`（期刊，`max_width=260`，匹配查找词时允许换行显示全文）、被引按钮、`ElidedClickableLabel`（单位，stretch=1）。两种 elided 标签会在 `resizeEvent` 和 `QEvent.FontChange` 时重算 `QFontMetrics.elidedText`；单位展开时 `setWordWrap(True)` 在同行内换行。第一单位不再用固定 430px，而是按实时可用宽度省略。
- **词内高亮**：`widgets.highlight_text_html(text, term)` 先按 term 做大小写不敏感的字面匹配、对非标签文本 `html.escape`，再给每个匹配套 `<span style="background-color:#FFE066;color:#172033;">`（不破坏 HTML/实体）。`PaperCard.set_find_term(term)` 更新 title/abstract 标签为 RichText、venue/unit 的 `_term`、`authors_html(paper, term)`（自 v1.15.6 起所有作者始终显示，姓名与单位均高亮）；关闭查找或清空输入会恢复 PlainText。`main_window._recompute_find` 给当前所有 `_cards` set term，`_append_cards` 给新卡 set term；`_navigate_find` 会用 `(idx, field, needs_detail, needs_unit)` 展开详情的摘要/作者并展开单位。`card.set_found()`（橙色边框）保留为“当前命中”额外提示。
- **被引窗口 Ctrl+F**：`CitationsDialog` 在 status 与滚动区之间加 `QFrame#findBar`（与主窗口同 objectName/QSS）和 `QShortcut Ctrl+F`（WindowShortcut，仅活动窗口）；`_rows` 列表保存 `(row, title_label, meta_label, paper)`。`_apply_row_term` 对标题/`_citation_meta` 设置高亮 HTML；`_find_fields` 匹配标题、前 3 位作者（显示的）、日期、期刊、被引数；`_navigate_find` 需要时调用 `_render_rows` 加载下一批 100 条并滚动/标记 `found`。`keyPressEvent` 在 find bar 可见时先关它（Esc 不关对话框）；Shift+Enter 由 `eventFilter` 处理。
- **全局字体缩放（v1.3 初版实现，v1.4 已被快速字体角色方案取代，见上）**：v1.3 曾用 `theme.scaled_style_sheet(scale)` 替换所有 `font-size` 并每次 `app.setStyleSheet` —— 约 2.2 秒/次太慢，v1.4 已移除该函数。仍沿用的部分：`FontZoomController` 的应用级 Ctrl+Wheel/Ctrl+=/-/0 快捷键、80%–140%/步长10%、`_fit_dialog` 的 `layout.heightForWidth(dialog.width())` 对话框自适配。
- **翻译保留分隔符**：`glossary.translate_query` 在 `used` 分支只移除残留汉字（`_CJK_RUN_RE.sub`），不再抹掉全角/半角标点；用 `\s*([,，、;；:：])\s* → \1␠` 规范为符号+空格，并保留 `AND/OR` 与中文 或/或者/且/并且 转换。`QueryPlan` 仍按同样的分隔符解析，所以 `冷原子、光镊` → `cold atoms、 optical tweezers` 仍是全部 AND。
- **停靠文案**：停靠状态 `dock_float_btn="取消停靠"`，点击 `setFloating(True)` 变独立窗口；浮动状态按钮回「停靠」原值，点击 dock 回来；tooltip 同步。
- **关于/README**：关于文字新增当前窗口 Ctrl+F 与被引窗口通用、词高亮、字体缩放快捷键说明。版本 1.3.0。

## v1.2 关键设计（部分交互已在 v1.3 调整，见上）

- **检索词解析** `core/query_logic.py`：`parse_query_plan(text)` 返回 `QueryPlan(groups: list[list[str]], explicit_or)`。空格/英文逗号/顿号/分号等均为 AND，`OR`/`|`/`或`/`或者` 分成 OR 组，`AND`/`&`/`且`/`并且` 是 AND；双引号内为一个短语；AND 优先于 OR。`QueryPlan.variants()` 把每个 OR 组拼成给来源的查询串，`matches_query_plan()` 负责最终本地核验。`glossary.translate_query()` 在翻译前把「或/或者」「且/并且」保留为 OR / AND。
- **pipeline 接法**：`prepared.query` → `parse_query_plan` → 每个来源线程内**按 OR 分支依次**搜索，成功分支按轮转交错合并去重；合并、高级条件复核后，若 `plan.is_multi()` 再做 `matches_query_plan`；最后按排序选项排序。单关键词不额外本地过滤（信任来源）。
- **卡片（v1.2 初版；交互已被 v1.3 取代，见上）**：v1.2 曾让标题/期刊/日期/第一单位都可点击整卡展开，并在 430px 固定截断第一单位。仍沿用的部分：简略面只有 序号 / 标题 / 年月 / 期刊前缀 / 被引按钮 / 第一单位；数据来源只在展开区 `detailSources`；展开区包含摘要、作者单位、DOI，不再重复期刊。
- **默认展开/全部展开**：`config.DEFAULTS["default_expanded"] = True`，`load_config`/`save_config` 对 bool 类型做专门处理。`_append_cards` 用 `_expand_override`（如点过「全部展开/收起」）否则用 config。设置对话框有勾选框 `SettingsDialog.default_expanded_check`，保存后立即应用到当前卡片。
- **页内查找（v1.2 初版；v1.3 已加词内高亮与被引窗口查找，见上）**：`_build_find_bar()` 创建 `QFrame#findBar`；`find_input.textChanged → _recompute_find` 扫描当前 `_papers`（含还没渲染完的）里的标题/摘要/作者/单位/期刊；`_navigate_find` 按需 `_append_cards()`、展开摘要/单位命中的卡、`card.set_found(True)` 标橙色边框并 `ensureWidgetVisible`。Ctrl+F 绑定 `_open_find_bar`，Ctrl+L 为 `_focus_search`，Esc 优先关闭查找条。
- **dock 顺序与拖动**：`_build_tool_dock` 重排为 关键词/检索 → 高级筛选 → 检索式提示 → 年份/排序/每源结果 → 数据源；主体 `dock_body` 宽 300–380（初始 `resizeDocks(...,352)`）。自定义 `dock_header`/`dock_title` 装 `eventFilter`：仅在 `dock.isFloating()` 时鼠标按下记录全局偏移，移动时 `dock.move(...)`（按住标题拖动）。`topLevelChanged` → `dock_body` 动态属性 `dockFloating` + QSS 边框/同配色；按钮文案：停靠态「取消停靠」/ 浮动态「停靠」（v1.3）。
- **Zotero 目标选择**：`core.zotero.get_collections()` = `POST /connector/getSelectedCollection`，整理 `current_id`（`C{id}` 或 `L{libraryID}`）、`current_name`、`targets`。`ZoteroTargetDialog(info, count)`：单选当前目录（附解释）或其他目录（`QListWidget` 层级缩进，手动点选；点列表自动切到“其他目录”）。`save_items(..., target_id, target_name)` 在 `saveItems` 201 后对同一 `sessionID` 调 `/connector/updateSession`（Zotero 的 `session.update` 会移动新建 items 并切换左侧目录）。`ZoteroImportJob` 每 50 条分块都带 target。主窗口每 10 秒 `QTimer` 调 `_probe_zotero`（只读 `/connector/ping`，状态不变时不重绘），不会用 sleep 阻塞 UI。
- **被引三源聚合**：`core.citations.fetch_citations_merged(paper, oa_key, s2_key, limit=25, fetch_all=False)` 用 3 个线程并发：
  * `fetch_citations` / `fetch_all_citations`：OpenAlex `filter=cites:W...`。有 Key 用 `cursor=*`（per-page 200）；无 Key 用 `page=1..50`（前 10,000 条，超出会截断并提示）。`fetch_all_citations` 的 `CITATION_SELECT` 比正常检索轻（无摘要），降低大列表内存。
  * `fetch_semantic_citations`：Graph API `/paper/{DOI:...|ARXIV:...}/citations`，顶层字段 `authors`（该端点不支持 `authors.name` 嵌套）；匿名 429 时温和重试一次并返回可读错误。
  * `fetch_opencitations_citations`：COCI `citations/{doi}` 拿 citing DOI + creation 日期，按创建日期新→旧；取前 limit 或全部，用 Crossref `works?filter=doi:a,doi:b,...` 分批（30）补元数据；Crossref 未命中的条目保留 `DOI: ...` 占位。
  * 各源结果给 `merge_results({"OpenAlex":..., "Semantic Scholar":..., "OpenCitations":...})` 按 DOI/arXiv/标题合并，再 `sort_papers(...,"latest")`；payload 带 `source_counts`、`source_errors`，某源失败只在对话框状态区显示提示。对话框无来源选择控件，初始各源 25 条、合并后一次显示；「抓取全部（3 个来源）」=`fetch_all=True` 对三源全量，再每批 100 条显示更多。
- **关于**：`AboutDialog` 含 Ctrl+F / 字体缩放说明，以及基于真实环境（DeepSeek Harness / DSH、deepseek-flash、coding agent、十几轮迭代）的诙谐声明（不含用户名/具体对话，v1.4）。

## v1.1 基础设计（仍沿用）

- **左侧工具区**：`QDockWidget`（`toolDock`）+ `dock.hide()` / 顶部「显示工具」；`setFloating(True/False)` + 停靠态「取消停靠」/浮动态「停靠」。v1.2 增加了可见头部拖动及 QSS 边框。
- **右侧结果面板**：`QFrame#resultsPanel`（白底圆角）在淡蓝灰窗口背景上，结果卡片 `QFrame#paperCard` 为淡蓝灰底，层级清晰。
- **高级检索**：UI 收集为 `AdvancedQuery` 放入 `SearchOptions.advanced`；各数据源服务器端尽量使用原生过滤字段，最后 pipeline 合并后再 `matches_advanced` 本地核验一次（并集/字段差异兜底）。
- **期刊名**：`Paper.venue` 即发表期刊/预印本平台；简略卡以「期刊 · / 预印本 · / 会议 ·」显示；v1.2 起展开区不再重复。
- **被引弹窗**：见上「被引三源聚合」。
- **作者匿名**：`textutil.is_anonymous_author()`；OpenAlex parser 在 `display_name` 为空/Anonymous 且存在 `raw_author_name` 时使用原始署名；`aggregate` 合并时按“具名作者数、单位数”质量挑选作者列表；若所有来源都只能给 Anonymous，UI 原样显示并标橙提示。

## 一次检索的数据流

```
用户输入 (raw query)
   │  translate_query()  ← 内置词典；中英混用：只替换中文词，英文原样保留；或/且 → OR/AND
   ▼
SearchOptions(query, source_ids, limit, year_from, year_to, sort, advanced)
   │  prepared = translate_query(...); query_plan = parse_query_plan(prepared.query)
   │  variants = query_plan.variants()   ← 每个 OR 分支一个查询串（AND 组内保留空格）
   │  LiteraturePipeline.search()
   ├── 线程 1 OpenAlexSource.search(variants…) -> GET api.openalex.org/works
   ├── 线程 2 ArxivSource.search(variants…)    -> GET export.arxiv.org/api/query
   ├── 线程 3 CrossrefSource.search(variants…) -> GET api.crossref.org/works
   ├── 线程 4 DoajSource.search(variants…)     -> GET doaj.org/api/search/articles/…
   └── 线程 5 SemanticScholarSource.search(variants…) -> GET api.semanticscholar.org/graph/v1/paper/search
   ▼ 每源内按分支依次查、分支结果轮转交错合并；每源完成即 on_source_done → 界面即时更新“检索中”
merge_results()  按 DOI/arXiv ID/标题归一化键合并，补全字段，累计跨源排名分数
matches_advanced()；若 query_plan.is_multi() 再 matches_query_plan() 本地核验
sort_papers()    relevance / latest / cited
   ▼
SearchOutcome(papers, warnings, source_counts, elapsed, options, prepared)
   ▼
MainWindow._on_search_finished() → 渲染 PaperCard（先 20 条，其后“加载更多”）；每张按 default_expanded 或 override 展开
```

所有请求都从本机 Python 进程直接发出，只有 `requests` + `urllib3`；没有第三方 SDK、统计或遥测。

### 数据源要点

| 模块 | API | 关键参数 |
|---|---|---|
| `openalex.py` | `https://api.openalex.org/works` | `search=`、`select=` 精简字段、`publication_year:` 过滤、`api_key`（可选）。匿名 429 时读 `Retry-After`/`retryAfter` 等待后重试一次（上限 30 秒）；v1.6 对单关键词追加 `filter=abstract.search:` 摘要补充池，输出仍 ≤ per-page |
| `arxiv.py` | `https://export.arxiv.org/api/query` | `search_query=all:x AND all:y`、全局 3 秒节流；解析 Atom XML；`journal_ref` 存在时标为 article，否则 preprint |
| `crossref.py` | `https://api.crossref.org/works` | `query.bibliographic=`、`select=`（v1.6 加 `short-container-title,resource`）、`filter=from-pub-date/until-pub-date`；JATS 摘要清洗；v1.6 解析 SciEngine 修复 `landing_url` |
| `doaj.py` | `https://doaj.org/api/search/articles/{query}` | `pageSize`；作者自带 affiliations |
| `semantic_scholar.py` | `https://api.semanticscholar.org/graph/v1/paper/search` | 需 `x-api-key`（强烈建议）；支持 authors.affiliations、externalIds、openAccessPdf |

### 被引查询（`core/citations.py`）

| 函数 | API | 说明 |
|---|---|---|
| `fetch_citations` / `fetch_all_citations` | `https://api.openalex.org/works?filter=cites:W…` | 前者最新 N 条；后者全量。有 Key 用 `cursor=*`（per-page 200），无 Key 用 `page`（前 10,000 条，超出提示）。429 做一次 `_get` 重试。DOI 缺失时先 `works/https://doi.org/...` 解析 OpenAlex ID |
| `fetch_semantic_citations` | `https://api.semanticscholar.org/graph/v1/paper/{DOI:…}/citations` | 初始 limit 返回 `data[].citingPaper`，`next` 存在表示还有更多；`fetch_all=True` 循环 offset（每页 500）。顶层字段 `authors` 可用，嵌套 `authors.name` 该端点不支持 |
| `fetch_opencitations_citations` | `https://opencitations.net/index/coci/api/v1/citations/{doi}` | 返回所有 citing DOI + creation 日期，按日期排序；取前 limit 或全部后，用 `https://api.crossref.org/works?filter=doi:a,doi:b,…` 每批 30 个 DOI 补标题作者期刊等 |
| `fetch_citations_merged` | 上面三者并发 | 三源线程并发 → `merge_results` 按 DOI/arXiv/标题合并 → `sort_papers("latest")`；字段 `source_counts` / `source_errors` 供对话框显示；某源失败只降级警告 |

三源都只使用公开 GET 接口，不加代理/中转；OpenAlex 与 Semantic Scholar 的可选 Key 分别来自现有配置，OpenCitations 不需要 Key。

## AI / Agent 接入扩展点（当前未启用）

### 1. 后处理器（Post-processor）

`LiteraturePipeline.add_post_processor(fn)`：`fn(papers, context) -> list[Paper]`，在合并、去重、排序完成后被调用。可用于：

- 用本地或外部 LLM 做语义重排（返回新的 `Paper` 列表顺序或设置 `score`）
- 自动翻译标题 / 摘要、自动生成一句话概要
- 用摘要里提到的数据集 / 方法填充额外字段
- 导出前做质量筛选

示例（仅示例，v1.0 中没有实际 AI 实现）：

```python
from litfinder.core.pipeline import LiteraturePipeline, SearchOptions

def my_summarizer(papers, context):
    # papers: list[Paper]; context keys: options, prepared, source_counts, raw_query, query
    for p in papers[:5]:
        p.abstract = p.abstract  # 在此接入您自己的模型/接口
    return papers

pipeline = LiteraturePipeline(config)
pipeline.add_post_processor(my_summarizer)

outcome = pipeline.search(SearchOptions(
    query="冷原子 qubit",
    source_ids=["openalex", "arxiv", "crossref", "doaj"],
    limit=30,
))
print(len(outcome.papers), outcome.prepared.query)   # -> cold atoms qubit
```

如果处理器抛异常，`pipeline.search` 会忽略它并继续返回结果（不会让扩展破坏搜索）。

### 2. 直接调用纯核心（不启动界面）

```python
import sys
sys.path.insert(0, r"...\LitFinder")
from litfinder.core.pipeline import LiteraturePipeline, SearchOptions

pipeline = LiteraturePipeline({})
out = pipeline.search(SearchOptions(
    query="optical tweezers",
    source_ids=["arxiv", "crossref", "doaj"],
    limit=5,
))
for paper in out.papers:
    print(paper.title, paper.date, paper.doi)
```

`Paper.to_dict()` 可 JSON 序列化，供以后的 MCP / Agent 工具直接消费。

### 3. 新增数据源

1. 在 `litfinder/core/sources/` 新增文件，继承 `Source`，设置 `id/name/description/homepage/default_enabled`，实现 `search(...) -> list[Paper]`。
2. 在 `build_sources()` 中实例化并在 `DEFAULT_ORDER` 加入 id。
3. 在 UI 的 `_source_buttons` 会自动出现新 chip（由 `DEFAULT_ORDER` 驱动）。

## 线程模型

- 界面在主线程；`SearchJob` 持有一个 daemon `threading.Thread` 调用 `LiteraturePipeline.search`。
- `search()` 内部为每个数据源各起一个 daemon 线程；线程完成时调用 `on_source_done` → `SearchJob.source_done` Qt signal（跨线程自动 Queued）→ 主线程更新。
- 新检索 / 停止：`SearchJob.cancel()` 设置 `threading.Event`；旧任务的结果通过 `generation` 编号被界面忽略。网络请求无法强行中断，但线程是 daemon，不会阻止程序退出。
- `ZoteroImportJob` 把大批量导入按 50 条分块，避免一次请求体过大；每块都带调用方选定的 `target_id/target_name`。
- `CitationJob` 在后台线程调用 `fetch_citations_merged`，它内部再为 OpenAlex、Semantic Scholar、OpenCitations 各开一个 daemon 线程并 `join()` 后再合并。对话框用 job 身份判断过期回调（切换/新请求后旧 job 的 `done/status` 被忽略）。`fetch_all=True` 时 OpenCitations 的 Crossref 元数据补全按 30 条/批，带进度信号，可能耗时较长。
- 主窗口 `_zotero_timer` 是 10,000ms 的 `QTimer`，触发 `_probe_zotero`（`ZoteroProbeJob` 后台线程调用 ping）；它不阻塞主线程、不 `sleep`，仅在状态变化时更新 UI 状态条。
- 查找条按需调用 `_append_cards()` 加载尚未显示的卡片，因此 Ctrl+F 覆盖整个当前结果集而不是只扫描已渲染的 20 条。

## 隐私边界

- 出站范围：九个检索数据源的官方 API（api.openalex.org、export.arxiv.org、api.crossref.org、doaj.org、api.semanticscholar.org，以及 v1.14 的 inspirehep.net、ebi.ac.uk/europepmc、api.datacite.org、api.archives-ouvertes.fr）；被引聚合还访问 https://opencitations.net（COCI）及用于补全的 api.crossref.org；本机 `127.0.0.1:23119`（Zotero connector，只读 ping/getSelectedCollection 及用户触发的导入）；**仅当点击某条「翻译」时**向微软 Edge 免费翻译端点 `https://edge.microsoft.com/translate/translatetext` 发送该条的公开标题/摘要（无 Key，长摘要分块）；**v1.8 起点击「搜索」且存在词典未收录的中文片段时**，只把这些未知中文短词发送到同一端点（to=en）以自动尝试翻译，结果仍先弹确认框；已知词典词/完整查询/Key 不发送；用户点击外链时由浏览器打开。
- 无遥测 / 分析 / 崩溃上报 / 自动更新。所有请求由本机 Python 直接发出。
- `config.json` 保存两个可选的 API Key 与 `default_expanded`（bool）；不会写日志，也不会把 Key 发给非对应数据源。Semantic Scholar Key 用于 Semantic Scholar 的检索与被引查询；OpenAlex Key 只发给 api.openalex.org。
- OpenCitations 的引用 DOI 列表与 Crossref 元数据都是公开数据；不需要也不发送 Key。
- 检索词发往哪个数据源就只发哪个数据源（每个源的 `search()` 独立构造请求）。
