# LitFinder

突发奇想和AI一块攒的一个轻量的桌面文献检索工具，自娱自乐的一个小软件。有需要的请自取，图标代码啥的如有雷同纯属巧合。
检索范围与结果以所选学术数据源当时的收录为准。
输入关键词（中英文均可，可混用），一次检索多个免费学术数据源（可自选，鼠标悬停看学科倾向）；默认展开的卡片显示摘要、作者与单位，并可一键保存到本机 Zotero。被引文献自动聚合 **OpenAlex + Semantic Scholar + OpenCitations** 三个来源并去重排序。
软件主要由deepseek-flash 4.1 1214生成，日志主要根据agent对话历史生成。

目前还很不完善，后面会慢慢改进。也在搓一个安卓版的，目前尚不满意。

![LitFinder 检索结果界面](docs/screenshots/02_results.png)

> 版本 **1.15.6** · MIT License · Windows 10/11 · Python 3.10+ · PySide6

---

## v1.15.6 翻译内嵌 LaTeX / 紧凑作者与单位

- **翻译结果中的公式也做轻量排版**：翻译返回的标题与摘要里若含 `$...$`、上下标、`\mathrm`、希腊字母等内联 TeX，现在复用原有 `core/mathtext.py` 的轻量渲染器转成富文本（例如 `$^{171}\mathrm{Yb}_{2}$` → 上标 171、Yb 下标 2），不再把 `$...$` 原样堆在中文译文里。无公式的译文仍用纯文本；翻译失败、加载中提示与重试不受影响，原始 HTML 字符仍会安全转义。
- **作者与单位改为紧凑编号版式**：所有作者在一段中连续排列、以逗号分隔（取消旧的 15 人截断），姓名右上角标出其单位编号（多个单位如 `1,2`）；单位按首次出现顺序编号去重，下方每个单位单独一行，格式为 `1. 单位`。作者无单位时不给角标、不在姓名后拼单位；单位全文显示、不再按 240 字符截断。查找高亮继续覆盖姓名与单位。
- 回归：新增 `tests/test_ui_v1156.py` 7 项（作者连续行/编号/单位逐行、超过 15 人全显示、无单位提示、高亮、翻译标题+摘要 LaTeX、纯文本回退与失败提示）；全套 **109 tests OK**。

---

## v1.15.5 设置页滚动 / 界面主题 / 设置与关于文案

- **设置弹窗可滚动、最小高度降低**：设置内容放入纵向滚动区，标题与「取消 / 保存」按钮固定；窗口最小高度为 320px，初始高度自适应，并在大字体或较小屏幕上限制在屏幕可用高度内。Ctrl+滚轮放大到 140% 时也能滚动查看全部设置项。
- **新增 6 种界面主题色**：设置页新增「主题颜色」，可选蓝（默认）、红、绿、黄、橙、紫。主按钮、链接、选中态、边框和窗口底色统一随主题变化；正文与结果卡片保持白底，颜色采用低饱和方案。保存后立即应用到主窗口以及设置、关于、被引、Zotero、修改检索式等所有窗口；主题保存在 `config.json` 中，重启后保留。
- **精简 API Key 区域**：移除设置页顶部「可选：填写免费 API Key…」整行；删除 OpenAlex 说明中的「（通常需等待约 10–15 秒自动重试）」；删除 Semantic Scholar 的「直接粘贴…整行/整封邮件也能识别」说明和占位提示；两个 API Key 标题字号由 13px 调为 12px。
- **隐私说明并入「关于」**：设置页的隐私说明移入「关于」，与数据来源合并为「数据来源与隐私」一节，重写为一段连续说明（九个来源、无服务器/统计/广告/遥测/第三方中转、不调用 AI/LLM、API Key 仅保存在本机）。关于正文调整为 12px、版权行 11px，并支持在大字体下滚动查看。
- 回归：新增 `tests/test_ui_v1155.py` 10 项（主题预设与对比度、主题切换与字体缩放保持、设置滚动与最小高度、文案清理、Key 标题字号、隐私合并、关于字号与滚动）；全套 **102 tests OK**。

---

## v1.15.4 搜索超时 / 直连网络 / 操作流畅度

- **搜索超时时间可在设置中调整**：设置页新增「搜索超时时间（秒）」，默认 **120**，可填 **0–600**（0 = 不限时）。到达时限后会停止等待，保留已返回数据源的结果，并在提示区标明未及时返回的来源；结果数会显示“部分结果（超时）”。该时限只作用于整次搜索的等待，不改变每个来源的单次请求超时。
- **检索默认直连，不再受系统/环境代理影响**：此前当 Windows“系统代理”或启动环境带代理设置时，Python 的 requests 会自动走代理（并且会把本地 HTTP 代理端口误当成 HTTPS 代理），造成所有学术来源在 TLS 握手阶段失败。现在 LitFinder 的检索、单位补全、翻译和 Zotero 本地请求统一直接使用本机默认网络，忽略系统代理与环境代理，不读取也不指定任何本地代理端口；Clash Verge 等代理工具只服务别的软件，与 LitFinder 无关。
- **改善改变窗口大小时的卡顿**：拖动窗口时的布局冻结等待由 100ms 调整为 180ms，避免 Qt 事件循环繁忙时在拖动过程中提前解冻、反复执行展开卡片的完整重排；拖动期间保持冻结，停手后再统一排版。
- **改善 Ctrl+滚轮字体缩放的响应**：连续滚轮刻度合并等待由 70ms 调整为 150ms，一次手势只触发一次字体/布局更新；保留 80%–140% 范围与 Ctrl+0 重置行为。
- 回归：新增搜索超时、直连网络与设置项相关测试，全套 **92 tests OK**。

---

## v1.15.3 尝试发布

- 设置页 S2 提示的限速说明由过期的 1.1 秒改为 **2.5 秒/次**，与 v1.15.2 的实际全局限速一致。
- 修复纯英文查询含全角分隔符（如 `quantum computing，optical tweezers`）被误判为中文、弹出“未识别到内置中文关键词”提示的问题：`translate_query` 现在只按真正的汉字判断是否需要中文翻译流程。
- 发布卫生：清理部分注释信息
- 回归：新增 `tests/test_ui_v1153.py`（offscreen UI 文案/路径/示例按钮 4 个测试）及 glossary 全角分隔符 1 个测试；全套 **83 tests OK**。

---

## v1.15.2 Semantic Scholar 限流加固（一次点击实际发4个请求）

- 仍有频繁限流。核查：上次查询是4个 OR 分支，pipeline 对同一源依次调用4个 variant；**一次点击/一次自动搜索会向 S2 发4条 `/paper/search` 请求**（不是1次）；若同时开多个旧版本进程，各自还有独立 limiter，共享同一 Key 更易 429。
- 实测：官方说1req/s，但当前S2服务实际更敏感且无 RateLimit/Retry-After 响应头。1.1s间隔4连发第2条429；15s空闲后2.2s间隔4连发前3条200、第4条429。说明仅1.1s+2s后重试1次不足。
- 修复：`core/s2.py` S2_MIN_INTERVAL 1.1→**2.5s**；新增 `s2_retry_delay(attempt)=4,8,16s`。`SemanticScholarSource.search` 与 `fetch_semantic_citations` 带 Key 遇到429时指数退避（最多4次尝试；每次 retry 前 s2_wait 仍全局限速），任务取消时仍响应；无 Key 不等待直接给匿名限流提示。消息/提示会说明等待秒数。v1.15.1 的 collapse_all_btn 修复与 INSPIRE fields+分页修复保留。
- 本轮验证：tests（加 s2_retry_delay 断言）通过；S2单独搜索真实Key验证（若通过）；构建v1.15.2。

## 目录结构

```
LitFinder/
├── run.bat / requirements.txt / requirements-build.txt / build_exe.bat
├── litfinder_launcher.py
├── tools/  (sign_executable.ps1 / create_local_code_signing_cert.ps1 / unblock_files.ps1)
├── LICENSE (MIT) / README.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SIGNING.md   (微软信任提示、自签 vs CA 代码签名、便携包)
│   └── screenshots/  (01欢迎 / 02结果 / 03…卡片 / 04设置 / 05高级 / 06被引 / 07未识别词 / 08隐藏 / 09浮动 / 10查找 / 11 Zotero目录 / 12最小窗 / 13缩放 / 14被引查找 / 15单位展开 / 16正式DOI链接 / 17翻译结果 / 20自动翻译未知词 …)
├── assets/  (logo png/ico)
├── litfinder/
│   ├── app.py / theme.py / config.py / workers.py
│   ├── core/
│   │   ├── models.py, textutil.py, glossary.py, net.py, errors.py
│   │   ├── query_logic.py          (多词 AND/OR 解析与本地核验)
│   │   ├── advanced.py             (高级检索条件 + 本地匹配)
│   │   ├── citations.py            (三源被引查询、合并去重、全量分页)
│   │   ├── translation.py          (微软 Edge 免费翻译端点：标题+摘要，1800字符分块；v1.8 未知中文→英文)
│   │   ├── mathtext.py             (v1.9 轻量 TeX→HTML：上下标/符号/常见命令；无第三方)
│   │   ├── enrichment.py           (v1.11 缺单位且有 DOI 时批量补作者单位；OpenAlex 主 / Crossref 兜底)
│   │   ├── aggregate.py, pipeline.py, extensions.py, zotero.py
│   │   └── sources/ (openalex, arxiv, crossref, doaj, semantic_scholar)
│   └── ui/ (main_window.py, widgets.py, dialogs.py, citations_dialog.py, font_zoom.py)
└── tests/test_core.py   (单元测试)
```

---

## 测试

```bat
cd LitFinder
python -m unittest discover -s tests -v
```

覆盖（102 个单元测试）：多词 AND/OR 解析与本地匹配、中英混用翻译、未识别词列表、中文 OR/AND 和中文标点保留、v1.8 未知词查询模板/填词（位置与运算符保留）、摘要重建、DOI 规范化、arXiv DataCite DOI 与正式 DOI 区分/合并优先级/正式链接选择、SciEngine 坏链修复/短码与 DOI 大小写校验/Crossref 解析/合并保留 `landing_url`/`preferred_article_url` 优先修复链接、OpenAlex 摘要补充池限额与交替插入/单关键词判定、pipeline 把 sort 传给来源（FakeSource）与 OpenAlex 源端 sort 参数/排序模式不触发摘要补充池（mock）、translate_terms to=en mock 成功顺序/500 失败/空输入不请求、**v1.11 DOI 补全（OpenAlex 批量作者/单位/日期/来源并集、无 DOI/arXiv DOI/已有单位不请求、OpenAlex 429→Crossref 兜底、OpenAlex 有响应不再慢查 Crossref）**、**v1.11.1 arXiv HTML 作者块补单位（不读PDF）、姓名顺序互换并集不重复**、**v1.12 Zotero arXiv URL/Extra 行/RIS UR（正式 DOI 保留、前缀 ID 正常）**、**v1.9 作者并集（全名 vs 缩写、单位并集去重、匿名→具名保留单位、作者数不一致时姓名匹配）**、**v1.9 LaTeX 轻量渲染（上下标/希腊字母/frac/sqrt/ensuremath/ifmmode/HTML 转义/高亮不破标签）**、**v1.10 config 新字段默认/便携迁移（旧 APPDATA 配置复制且保留旧文件）、缩放数值 roundtrip**、作者拆分、匿名作者恢复与合并、arXiv 查询构造、跨源去重/排序、高级条件匹配、被引 ID 解析、Zotero 映射、RIS、配置读写（含 default_expanded）、字体角色表/QSS 无 font-size、高亮 HTML 的安全转义、翻译长文分块/响应解析/mock 网络成功与失败。

已做的真实网络验证：五源检索、混用/AND/OR 查询（含中文「或」）、年份/高级筛选、跨源去重/排序、三源被引自动聚合、OpenAlex 全量分页（296/296）、OpenCitations+Crossref 元数据补齐、三源全量合并实测（OpenAlex 296 + Semantic Scholar 236 + OpenCitations 231 → 去重 312 条，0 重复键，日期降序）、GUI 离屏/真实 Windows 渲染、浮动窗口拖动、Zotero 真实目录选择与空 session 目标切换（未写入测试条目）。

## 已知限制

- 中文检索依赖内置物理词典；未收录的中文片段会弹出编辑对话框让您补充英文。
- 摘要/单位是否完整取决于数据源；arXiv 通常没有单位，部分 Crossref 记录无摘要。
- OpenAlex 匿名接口可能等待或限流；建议在设置中填免费 Key。匿名时 OpenAlex 最多只能翻到前 10,000 条被引文献。
- Semantic Scholar 匿名接口限流严重（HTTP 429），默认未勾选；填 Key 后自动勾选。被引对话框的 S2 源也可能匿名 429，此时其他源结果仍会显示。
- 「最低被引」依赖来源提供被引数：arXiv / DOAJ 不会返回被引数据，设置该条件时它们的结果会被过滤。
- 被引文献为三源自动聚合后的去重结果，不代表唯一完整的引文记录；各源计数不同；OpenCitations 个别条目可能仅有 DOI。
- 本软件不是文献管理器：不做 PDF 下载/阅读、引文网络可视化。双击卡片文字不执行任何外部操作。
- 没有任何 AI/LLM 功能；核心层预留 `add_post_processor` 扩展点，见 `docs/ARCHITECTURE.md`。
- 左/右侧栏折叠与工具区浮动不会保存到配置；每次启动恢复默认停靠状态。
- Ctrl+滚轮字体缩放为本次运行内全局生效（80%–140%），不写入配置，重启回到 100%。
- 多词逻辑只支持文中的空格/标点 AND、显式 OR/AND、双引号短语；不支持括号自定义分组或 NOT。
- 翻译需要联网，且使用的是微软 Edge 消费端免费端点（无需 Key）；微软以后若更改/封锁端点，会提示失败，不影响检索等其他功能。机器译文尤其专业术语不保证准确（如 gray-molasses 的直译），仅供参考。
- v1.8 未知中文词的自动微软翻译只是“尝试”：失败/限流时回退旧的未识别词对话框（省去未知片段、人工补英文）；结果永远先弹窗确认，取消则不发送该查询。只有**从未在词典中出现过的中文短词**才会发送到微软（不发送完整查询或 Key）。
- 翻译只翻标题+摘要，不翻正文/整篇 PDF；同次检索内缓存，重启后清空。
- 拖动改变窗口大小时，卡片区会等到停手约 180ms 后一次性重排；这是用“稍后刷新一次”换拖动流畅，不是卡死。
- Times New Roman 只在 Windows 已安装该字体时使用；若缺失会回退到 Liberation Serif/Georgia 等衬线字体，中文仍用原字体。
- **链接修复的适用范围**：目前只对 Crossref 提供 `short-container-title`（全大写期刊代码）+ `resource.primary.URL` 为 SciEngine 通用 `/doi/` 路径的情况做修复（如 BCAS_CH）；其他出版社的坏链/撤稿/网站改版无法保证自动修复，仍走 doi.org。修好的链接也会失效，若打不开请复制 DOI 或题名再搜。
- **摘要补充池的适用范围**：只在单词查询（如 `gravimeter`；无空格/引号/布尔/高级条件）时对 OpenAlex 生效，每源最多补 `limit/4` 条摘要-only；多词查询仍用原有各源检索+本地 AND 核验。OpenAlex 没有可检索的作者 keywords 字段；只出现在作者 keyword 里的词当前不保证能被搜到。各源仍只取每源上限内 top 结果，不是全库穷尽。
- **排序（v1.7）**：切换排序会重新联网搜索，需等待各源返回；每源依然只取选定的 20/50/100 条（不是全库）。Semantic Scholar 普通 `/paper/search` 不支持 sort，仍按相关度取回后参与总排序（它的 `/paper/search/bulk` 支持 sort 但固定最多 1000 条且当前匿名常 429，未采用）；arXiv/DOAJ 无被引数，所以「最高被引」时它们仍按相关度取回；DOAJ「最新」按收录时间 `created_date:desc`，不是出版日期。纯按时间排序会把仅在全文提到关键词的新文章带到前面，主题相关度可能低于相关度排序。
- **LaTeX 渲染是轻量近似**（v1.9）：只处理常见内联 TeX（上下标、希腊/常用符号、`frac/sqrt`、`mathrm/mathbf/mathit/text`、`ensuremath`、APS `ifmmode` 等），不支持矩阵、多行公式、完整排版/字体度量；未知命令去掉命令名保留内容。没有引入 MathJax/WebEngine/第三方包；不保证所有出版商乱码都能完美显示。
- **作者/单位并集**（v1.9）：姓名兼容按 token 最后一段（姓）+ 各名字首字母匹配（`M. Bergonzoni` ↔ `Matteo Bergonzoni`），极端不同拼写或作者数不一致时可能匹配不到；单位去重为规范化字符串近似，不会自动合并“同一机构的缩写/全称不同写法”（如 CNRS vs Centre National… 会都留）。如果某结果只有 arXiv/DOAJ 且它们没单位，仍会显示“未提供”；请确认 OpenAlex/Crossref 已勾选且源成功，或重搜。
- **便携 config（v1.10）**：默认不再写 `%APPDATA%`，而是源码目录/ exe 同目录的 `config.json`。如果软件放在只读目录，保存设置会失败；请移到有写权限的目录（或设 `LITFINDER_CONFIG_DIR`）。旧 APPDATA 配置首次会复制到程序目录但不删除旧文件；不要把含 Key 的 config.json 发给别人。搜索词只存最新一条（若开启），不含历史列表。
- **DOI 补全单位的范围（v1.11）**：只在已合并结果中挑“完全没有作者单位、有 DOI（且不是 10.48550/arXiv DOI）”的条目，每次最多 90 条；OpenAlex 批量为主（约1秒），只有 OpenAlex 整批失败/无返回才走较慢的 Crossref 兜底。若某条 DOI 在 OpenAlex/Crossref 也缺少单位（或没有 DOI、只有 arXiv DOI），仍会显示“未提供”；补全会添加实际元数据源到该条的数据来源标签，可能把原本仅 DOAJ 的条目变成 `OpenAlex · DOAJ`。补全也会填更精确日期，最新排序下位置可能前移（属正确行为）。
- **Windows 信任提示/签名（v1.10）**：`run.bat` 是批处理，无法 Authenticode 签名；下载后每次问通常是 Zone.Identifier（用 `tools\unblock_files.ps1` 或属性→解除锁定）。exe 要公开分发且不弹“未知发布者”，必须用 CA 签发代码签名证书并积累 SmartScreen 声誉；自签证书只对当前用户/本机有效，脚本不能代替购买/申请证书。没有“免费一键让所有电脑信任”的证书。详见 `docs/SIGNING.md`；本轮未实际打包 exe。
- 本轮未重新打包 exe（按要求只直接运行 Python 项目）。

## License

[MIT](LICENSE)
