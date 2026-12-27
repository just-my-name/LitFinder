# LitFinder

轻量的桌面文献检索工具：检索范围与结果以所选学术数据源当时的收录为准。
输入关键词（中英文均可，可混用），一次检索多个免费学术数据源（可自选，鼠标悬停看学科倾向）；默认展开的卡片显示摘要、作者与单位，并可一键保存到本机 Zotero。被引文献自动聚合 **OpenAlex + Semantic Scholar + OpenCitations** 三个来源并去重排序。

![LitFinder 检索结果界面](docs/screenshots/02_results.png)

> 版本 **1.15.3** · MIT License · Windows 10/11 · Python 3.10+ · PySide6

---

## v1.15.3 去个性化示例 / 欢迎页精简 / 发布卫生

- 高级搜索占位示例改为通用示例：标题 `More Is Different`、摘要 `physics`、作者 `Albert Einstein`、期刊 / 会议 `Nature`（只改 placeholder，不影响输入与筛选语义）。
- 欢迎页移除 6 个快捷词按钮（`optical tweezers`、`激光冷却`、`quantum computing`、`冷原子`、`冷原子 qubit`、`光镊 DNA`）以及 `EXAMPLES` / `_search_example`；欢迎页只保留 logo、标题和说明。
- 设置页 S2 提示的限速说明由过期的 1.1 秒改为 **2.5 秒/次**，与 v1.15.2 的实际全局限速一致。
- 修复纯英文查询含全角分隔符（如 `quantum computing，optical tweezers`）被误判为中文、弹出“未识别到内置中文关键词”提示的问题：`translate_query` 现在只按真正的汉字判断是否需要中文翻译流程。
- 发布卫生：清理 README/docs 中本机绝对路径与本机自签证书指纹；重拍 `01_welcome`、`04_settings`、`05_advanced_search`、`11_zotero_target_dialog` 截图（config 路径只显示通用 `config.json`，Zotero 目标列表为虚构示例）。
- 回归：新增 `tests/test_ui_v1153.py`（offscreen UI 文案/路径/示例按钮 4 个测试）及 glossary 全角分隔符 1 个测试；全套 **83 tests OK**。

---

## v1.15.2 Semantic Scholar 限流加固（一次点击实际发4个请求）

- 用户反馈仍有频繁限流。核查：上次查询是4个 OR 分支，pipeline 对同一源依次调用4个 variant；**一次点击/一次自动搜索会向 S2 发4条 `/paper/search` 请求**（不是1次）；若同时开多个旧版本进程，各自还有独立 limiter，共享同一 Key 更易 429。
- 实测：官方说1req/s，但当前S2服务实际更敏感且无 RateLimit/Retry-After 响应头。1.1s间隔4连发第2条429；15s空闲后2.2s间隔4连发前3条200、第4条429。说明仅1.1s+2s后重试1次不足。
- 修复：`core/s2.py` S2_MIN_INTERVAL 1.1→**2.5s**；新增 `s2_retry_delay(attempt)=4,8,16s`。`SemanticScholarSource.search` 与 `fetch_semantic_citations` 带 Key 遇到429时指数退避（最多4次尝试；每次 retry 前 s2_wait 仍全局限速），任务取消时仍响应；无 Key 不等待直接给匿名限流提示。消息/提示会说明等待秒数。v1.15.1 的 collapse_all_btn 修复与 INSPIRE fields+分页修复保留。
- 本轮验证：tests（加 s2_retry_delay 断言）通过；S2单独搜索真实Key验证（若通过）；构建v1.15.2。

---

## 2026-12-26 追加追查：Zotero “查找全文”对 arXiv 失败（非 LitFinder 导出问题，本机 Zotero 补丁）

- 对象：最新运行配置（selected 含 OpenAlex/arXiv/Crossref/DOAJ/INSPIRE/Europe PMC/HAL/Semantic Scholar，limit=100）搜出的第一条 `Continuous loading of 1080 ... optical tweezers`（合并主来源 OpenAlex，arXiv:2612.40601）。LitFinder 导出字段齐全：`DOI=10.48550/arxiv.2612.40601`、`url=https://arxiv.org/abs/2612.40601`、`extra` 含 `arXiv: 2612.40601`、`pdf_url=https://arxiv.org/pdf/2612.40601`；Zotero 更新到 URL 字段为 `https://arxiv.org/abs/2612.40601` 后仍然失败。
- **根因（Zotero 10.0.11 的 arXiv.org.js 翻译器）**：Find PDF 的 resolver 只有 doi/url/oa/pmcid/custom，不读 arXiv ID/Extra；DOI→arXiv abs 之后 Zotero 用 arXiv 翻译器解析 Atom API，`<id>` 是 `http://arxiv.org/abs/2612.40601v1`，翻译器直接把 `http:` 拼成 PDF 链接 `http://arxiv.org/pdf/2612.40601v1`。这台机器直连 arxiv 80 端口超时（curl 直连 Connect timeout；HTTPS 443 正常），Zotero HTTP `TimeoutException 30000 ms`；随后 OA 服务 `services.zotero.org/oa/search` 对 arXiv DOI 返回 0 个 PDF、abs 页又被标为已试过→“未找到文件”。官方最新 master `zotero/translators/arXiv.org.js`（2026-05-19）同样没有 https 规范化。HTTPS arxiv PDF 本身 200，完整大小 11,397,473 bytes、~1–2 分钟才能下完（Zotero 普通 HTTP.request 仅 30 秒总超时；直接用 url=https PDF 或 arXiv HTML 页作变通均失败）。
- **Zotero 侧修复（仅改 Zotero 安装目录的 `translators/arXiv.org.js`，未改系统/注册表，未打包进 LitFinder）**：先备份原文件；把 `let versionedArXivURL = text(entry, "id");` 改为 `let versionedArXivURL = text(entry, "id").trim().replace(/^http:/i, "https:");`。改后对测试条目用与右键同款 `Zotero.Attachments.addAvailableFiles([item])`：**63.4 秒成功，新增完整 PDF 附件**（application/pdf，URL https://arxiv.org/pdf/2612.40601v1，完整 11.4MB PDF，带全文缓存），原 URL/DOI 已恢复。Zotero 翻译器自动更新可能覆盖此本机补丁，覆盖后会重现→需要重打或向上游报告（`versionedArXivURL` 应先规范成 https）。
- **其他开放源代表条目的实测（同一库临时集合 8 条，已全部清理零残留）**：
  - Europe PMC/MDPI 开放文章（DOI 10.3390/bios16070379）：addAvailableFiles 7.1s 成功，新增 PDF（Zotero OA→MDPI /pdf）。
  - Europe PMC/Nature 条目（DOI 10.1038/s41592-026-03129-3）：直接用低层 addAvailableFile 时 Nature 返回 HTTP 503 + Retry-After: 0，Zotero `_retryOnServerError` 无限重试（>544s，旧回调后才被我们中止）；这是 Zotero HTTP 层的 503 无限重试风险，随后用正规 addAvailableFiles 未复测（避免再次卡）。与 arXiv 问题不同。
  - DOAJ/eLife 2014（DOI 10.7554/eLife.03348）：12.4s false——eLife 翻译器抓 .ris 失败，OA 给的 PMC PDF 被 Zotero 隐藏浏览器拒绝（Settled without receiving PDF）、HAL 镜像 PDF 被 `_enforceFileType` 判为不是 PDF。外部/翻译器问题。
  - HAL（10.1002/adom.202403140）：首次 7.1s false（OA→Wiley pdfdirect 403、HAL /document 被判非 PDF）；**重试第二次 15.0s 成功（Wiley pdfdirect 这次 200）**：publisher 403 波动，非稳定 bug。HAL 无 DOI 的另一条测试（hal.inrae.fr）：落地页和 /document 失败（0.7–1.3s，不是可取 PDF/无翻译器）。
  - INSPIRE 期刊文章（10.1117/12.3008358）：2.9s false，Zotero OA found 0、SPIE 落地页无翻译器/PDF——大概率该文无开放 PDF，属正常找不到。
- 结论：arXiv 这一条失败由 Zotero 上游 translator http scheme + 本机 80 端口不可达造成，LitFinder 字段正确、无需改导出；本机一行 translator patch 后同款 Find PDF 实际成功。其他源没有同一 arXiv bug（若其他源条目带 arXiv ID 且 LitFinder 把 URL 设成 arxiv abs，也会走同样翻译器 bug）；它们多为 OA/翻译器/publisher 档期波动。本轮未改 LitFinder 源码/版本，无需重建发布；Zotero debug 日志 pref 已恢复 false，HTTP 函数已恢复，临时集合/条目/附件清理完毕（item 1340 + attachment 1352 保留，原字段完好）。

---

---

## v1.15.1 紧急修复：点击搜索报 AttributeError + INSPIRE 大响应卡住

- **主因（v1.15.0 起无法搜索）**：v1.13 把全部展开/收起合并为单按钮时，`_reset_for_new_search()` 还残留一行 `self.collapse_all_btn.setEnabled(False)`；每次点搜索/自动恢复都会抛 `AttributeError: 'MainWindow' object has no attribute 'collapse_all_btn'`，Qt 槽吞异常→按钮无反应/搜不了。已删除该残留行（全仓无 `collapse_all_btn`），v1.15.1 点击/自动搜索都可正常启动 SearchJob。这是合并按钮时的遗漏；v1.14/v1.15.0 也受影响。
- **第二个问题（修复后完整实测发现）**：用完整测试配置（limit100、4个 OR、6源含 INSPIRE）跑，5源 done 但 INSPIRE 线程超过200s 不结束。定位：INSPIRE `/literature` 响应巨大（size100 ~9.3MB，20s只下15%）；`request timeout` 是读间隔不是总时长，故 4 branch×limit100 串行拖死整个搜索。
- **INSPIRE 修**：请求加 `fields=` 只取解析所需字段（size100 响应 9.3MB→0.46MB），`MAX_PAGE_SIZE=25` 小页分页（`page=1..`）到 limit；保持 sort/year/advanced/cancel 与解析字段。改后单 variant limit100：11.6–15.5s（之前>200s 不出完）；4 variants 可完成（100/100/8...条）。搜索未丢字段（authors/affiliations/abstracts/arxiv/doi/pubinfo/cited）。
- 验证：77 tests（可加 UI 回归）；修复后用同真实 config 临时副本 show→auto search：`_job` 启动、stack2、busy；最终看到结果（若时间允许）。v1.15.0 升级仅代码修复，config/Key 设置沿用（测试配置含 S2、limit100、font1.2、last query）。
- README 顶部版本 1.15.1；screenshot 仍显示1.15.0 footer（未重拍，本轮仅代码修复；如需可后续）。

---

## v1.15.0 Semantic Scholar API Key 按官方教程修复

- 官方教程（https://www.semanticscholar.org/product/api/tutorial）确认：个人 Key 通过 `x-api-key` header 发送，Graph API base `https://api.semanticscholar.org/graph/v1/`；**个人 Key 是跨所有端点共享 1 request/second**。现有代码原本已发送 `x-api-key`；用测试配置中的 Key 直接请求官方最小 `/paper/search` 得到 **HTTP 200**（Key 有效），不是认证头写错。
- 根因/修复 1——**全局共享限速**：此前只有各请求自行重试，搜索/被引等端点可背靠背/并发，违反共享 1 req/s。新增 `litfinder/core/s2.py` `S2RateLimiter`（monotonic clock + lock，间隔 **1.1s**，比教程更保守），`SemanticScholarSource.search` 与 `fetch_semantic_citations` 的**每次** HTTP 前都 `s2_wait()`；共享同一全局 limiter（进程级，覆盖搜索+被引分页）。429 时 `s2_penalize(2.0)` 后只重试一次；带 Key 仍 429 的提示更准确；被引查询补 401/403 Key 无效提示。实测同一 Key 连续搜索两次均成功（第二次等待约1.1s），紧接着被引请求也成功。
- 修复 2——**直接在设置里粘邮件 Key**：`normalize_s2_api_key` 能识别裸 Key、`S2 API Key: xxx` 行、整封批准邮件、引号/换行；`SettingsDialog.values` 归一化后保存，`SemanticScholarSource`/被引也归一化旧配置。设置提示加 wordWrap 文案“直接粘贴邮件中 S2 API Key 后的那串；保存后自动勾选；1 req/s 全端点已自动限速”。
- 修复 3——**保存设置立即生效**：`_open_settings` 现在把当前 checkbox 的 `selected_sources` 同步进 new_config，若有 Key 则强制加 `semantic_scholar`，立即 save；不再等正常关窗才记住。用临时 config 模拟对话：粘贴含整封邮件的 Fake Key → 保存后 config 只有清洗后的 Key、selected_sources 含 semantic_scholar、checkbox true、pipeline key 一致；关窗保持。最新测试配置（有有效 Key）已按规则同步并在 selected_sources 加入 semantic_scholar。
- 测试新增 `tests/test_s2.py` 5 tests（归一化/共享间隔/惩罚），总计 **77 tests OK**。没有打印/记录任何 Key；本轮真实请求只打官方 `/paper/search`/`citations`。
- 另注意旧版可能从旧目录启动；v1.15.0 才是此修复的版本。README 顶部当前为 1.15.0。

---

## v1.14.0 新增 4 个免费源 + 每个源 tooltip 学科倾向

- **新增 4 个免 Key 源**（`DEFAULT_ORDER` / `build_sources` / `SOURCE_ORDER` & `SOURCE_WEIGHT` 已注册）：
  - `inspire` **INSPIRE-HEP**：高能/理论物理，作者单位（raw_affiliations）、citation_count、arXiv id、摘要；支持 latest=`mostrecent`、cited=`mostcited`。物理检索首选，`default_enabled=True`。
  - `europepmc` **Europe PMC**：rest/search `resultType=core`，摘要、authorList 单位、citedByCount、PubMed/PMC id；`P_PDATE_D desc`/`CITED desc` 支持最新/被引。**生医为主，`default_enabled=False`，tooltip 明确警告物理检索会混进生物医疗结果。**
  - `datacite` **DataCite**：dois API，titles/creators(affiliation)/descriptions/citationCount/types(Preprint)；latest=`-created`。学科杂且本次实测响应偏慢（一次25s、一次超时），`default_enabled=False`，按需开。
  - `hal` **HAL**：Solr API title_s/abstract_s/authFullName_s/uri_s/doiId_s/docType_s 等；latest=`producedDateY_i desc`，无被引排序（cited 回退相关度）。多学科/法国档案，`default_enabled=False`。
- **tooltip 学科倾向**：设置每个 Source.description，UI 的 `btn.setToolTip(src.description)` 原样显示；9 个源都以“倾向…”开头并说明会混入什么。欧洲 PMC 的 tooltip 明说“搜物理易混入大量生医结果，非生医检索建议关闭”；OpenAlex/Crossref/DOAJ/S2 也明说全学科可能混生医社科，避免误以为默认=物理限定。欢迎/关于/隐私/搜索 hint/排序 tooltip 文案同步为 9 源并提示 hover。
- **默认勾选（新 config 无 saved selection）**：旧 4 源 + INSPIRE-HEP；Europe PMC/DataCite/HAL/S2 关。**用户已有 saved selection 时按用户上次选择恢复（不会强加新源）；本轮构建时把最新测试配置的 selected_sources 追加 `inspire`（保留其它原有选择），新源其余保持未勾，用户可 hover 看倾向后手动勾。** 下次关闭仍按 v1.13.0 规则保存选择。
- **单元测试**：新增 `tests/test_new_sources.py` 5 个（4 个 parser + registry/tooltip/default），总计 **72 tests OK**。实测新源：INSPIRE n3 2.4s、EPMC 1.4s、HAL 0.8s；作者单位/被引解析正常；Inspire/EPMC latest & cited OK；DataCite relevance 25.4s、latest 一次超时（已做 400 sort→relevance 回退；不做默认源）。
- 旧的 v1.13.0 功能（selected_sources 持久化、单个全展/全收按钮）仍保留。

---

## v1.13.0 数据源选择记忆 / 单个“全展开/全收起”切换按钮

- **数据源选择持久化**：config 新增 `selected_sources`（list；旧配置缺失/`null` 表示未保存过，沿用原默认勾选；空列表 `[]` 也作为明确选择被保存/恢复）。`load_config`/`save_config` 支持 list/None；`MainWindow._restore_source_selection()` 在 `_build_ui` 后、显示前按已存 ids 设 checkbox；closeEvent 把当前勾选项按 `DEFAULT_ORDER` 写入（和排序/数量一起，仅变更时保存）。已存选择优先于“填 S2 Key 自动勾选”的首次默认；设置里填 S2 Key 仍会立即自动勾选。GUI 探针：缺键旧配置默认 O/A/C/D=true、S2=false；存 `['arxiv','doaj']` 恢复；改 `['openalex']` 关闭后写盘→重启；`[]` 能保持为空。67 tests OK。
- **单一全部展开/收起按钮**：去掉原“全部展开”和“全部收起”两个按钮，只留 `expand_all_btn`；新增独立 `_all_expanded_state`（初始=config `default_expanded`，默认 true→按钮显示「全部收起」）。点击→`_set_all_expanded(not _all_expanded_state)` 并翻转按钮文案/提示；不会根据单张卡片的实际展开状态回算。新搜索/保存设置改 default_expanded 时重置状态。验证：默认展开→“全部收起”；点→全收/“全部展开”；再点→全展/“全部收起”；单条收起或展开后按钮仍不变，下一次点击按文案执行整体动作；default_expanded=False 初始“全部展开”。
- **候选免费源调研（本轮只调研，未接入代码）**：Europe PMC REST（200，20,531 hits/“optical tweezers”，JSON、摘要、citedByCount、排序）；INSPIRE-HEP API（200，843 hits，citation_count、作者、arXiv/HEP 强）；HAL API（200，477 hits，structured Solr；适合法国/欧陆开放档案）；DataCite API（200，3,245 DOIs，含 citationCount/description/作者，research data/preprints）；PubMed E-utilities（200，5,359，需 esearch+esummary 两步）；CORE v3（无 Key 实测 200 返回 2.8M hits，但服务有限流/可能需注册）；OpenAIRE API 本次 20s 超时不稳定；DBLP（CS 无摘要/被引）、BASE（需注册）、ADS/Lens/Scopus/Web of Science 需 Key/订阅。建议优先级：INSPIRE-HEP（物理最贴合，有被引/arXiv 可去重）、Europe PMC（免费无 key 数据最完整，偏生医）、DataCite（补预印本/数据 DOI）、HAL（物理多）。未修改 sources 注册表/UI。

---

## v1.12.3 记住上次的排序方式与每源数量

- config 新增 `sort_mode`（`relevance|latest|cited`，默认 `latest`）与 `per_source_limit`（20/50/100，默认 50）。关闭窗口时把当前 `sort_combo`/`limit_combo` 的值写入 config（只有与旧值不同或缩放变更才写盘；不影响 `remember_last_search` 设置）。
- 启动时 `MainWindow._restore_search_preferences()` 在 `_build_ui` 后、显示前恢复两个下拉，并用 `blockSignals` 防止恢复触发“切换排序即重新搜索”；之后启动自动搜索（若开启）使用恢复后的排序/每源数量。无效/旧缺省值回退 latest/50。
- GUI 探针：存 cited/100 → 启动恢复“最高被引”/“100 条”且 `_job is None`、仍 welcome；改 relevance/20 后关闭 → config 变 relevance/20、重启恢复“按相关性排序”/“20 条”；缺键旧配置默认 latest/50。67 tests OK；版本 1.12.3。

---

## v1.12.2 修复：搜索中最小化再恢复后忙碌进度条不动

- 复现：搜索进行中（`progress` 为 indeterminate `QProgressBar` range 0,0）最小化→恢复。用事件探针统计自然 `QEvent.Paint`：最小化前 0.45s 约 10–15 次；恢复后 **0 次**，但 `_job` 仍在跑 / `progress.isVisible()` True → Qt 在窗口恢复后不再为该 busy bar 安排重绘，动画冻结（不是结果列表滚动条，也不是卡在布局 freeze：实测 range/setValue/滚轮都正常）。
- 修复：`MainWindow.__init__` 增 `_window_was_minimized=False`；`eventFilter` 监听 `QEvent.Type.WindowStateChange`，当从最小化恢复（`was_minimized and not now_minimized`）且 `progress.isVisible()`（搜索仍在进行）时 `progress.setVisible(False); progress.setVisible(True)` 重启 Qt 动画。修复后同一探针：恢复后 0.45s 自然 Paint 恢复为 13–14；真实 SearchJob 中恢复后 10→12 次、busy True；再次最小化恢复也生效。67 tests OK；版本 1.12.2。

---

## v1.12.1 被引次数显示占位

- 有的文献显示“被引 0”、有的完全不显示被引次数：不是窗口覆盖。`PaperCard` 旧代码只在 `paper.cited_by is not None` 时创建 `citedBtn`；OpenAlex/Crossref/Semantic Scholar 会提供数字（真实的 0 会显示），arXiv/DOAJ 不提供 → `None` 就没有按钮。合并时 `cited_by` 取有值源的最大值，全是 None 就保持 None。
- **v1.12.1 起所有卡片都显示被引按钮**：有数字仍显示 `被引 N`（0 不隐藏）；没有数据显示 `被引 —`，tooltip 说明“当前来源未提供被引次数（不是 0）；点击查看被引文献列表”。点击行为不变（仍尝试按 DOI/arXiv 查看被引列表）。没有伪造数据，也没有把未知当 0。67 tests OK；GUI 探针验证 0→“被引 0”、None→“被引 —”、42→“被引 42”的 citedBtn 都存在。版本 1.12.1。

---

## v1.12.0 更新内容

- **Zotero「查找可用 PDF」找不到 arXiv 版本**：查本机 Zotero 10.0.11 的 `attachments.js`，Find Available PDF 的 resolvers 只有 DOI、URL 字段、按 DOI 的 OpenAlex/Unpaywall 式 OA 服务、PMCID、custom——**不读 arXiv ID、Archive ID 或 Extra**（官方 PR #6082 加 arXiv 源，但已关闭未合并）。之前我们的条目只有 `DOI` + publisher URL（或 preprint 才写 archiveID），Zotero 走 DOI 到出版社找不到 OA PDF 就停了。修复（`core/zotero.py`）：**有 arXiv ID 的条目，包括已发表 journalArticle，把 Zotero 的 `url` 设为 `https://arxiv.org/abs/<id>`**（Zotero 的 URL resolver 会从该页 `citation_pdf_url` 找到 `https://arxiv.org/pdf/<id>`）；正式 `DOI` 字段保留原出版社 DOI。Extra 追加单行 `arXiv: <id>`（供新版 Zotero/插件）；RIS 的 `UR` 也用 arXiv URL。`arxiv_abs_url` 现在会去掉 `arXiv:` 前缀避免双前缀。测试新增：期刊+arXiv ID 的 DOI 保留、url 改 arXiv abs、Extra 行、RIS UR。**已导入 Zotero 的旧条目不会自动变**，重新导入或用 Zotero 编辑 URL 为新值后才生效；新导入直接生效。
- **About 的幽默说明更新但不加长**：旧“历经十几轮…40 多个单元测试”改为“陪需求方改了又改，从‘再加一个小功能’到发布准备…几十个单元测试…”，保持同一段、总长度基本不变（代码里检查）。版本号随发布更新。
- **实际完成 Windows 便携 exe 构建与签名**：本机运行 `tools\create_local_code_signing_cert.ps1` 在**当前用户**创建并信任自签代码签名证书 `CN=LitFinder Local Code Signing`（CurrentUser\My + Root + TrustedPublisher，到期 2029-12-26；只此 Windows 用户有效，不能替其他电脑信任）。`build_exe.bat` 已构建 `dist\LitFinder\LitFinder.exe` → `Get-AuthenticodeSignature` = **Valid**、签名者该自签证书 → `dist\LitFinder-portable.zip`（约 38MB，`dist\LitFinder\` 全部文件+README/SIGNING，无 config,无 `_internal`——PyInstaller 5.5 onedir 依赖在同目录散放）。修了一个实际打包启动崩溃：`charset_normalizer 3.3.0` 的 `md__mypyc.cp310-win_amd64.pyd` 没被 PyInstaller 5.5 自动带入 → `ModuleNotFoundError`；`build_exe.bat` 增加 `--collect-all charset_normalizer` 后签名 exe 冒烟启动正常（窗口标题 LitFinder · 文献检索，响应；temp config 未污染）。用签名 exe（本机）代替 `run.bat`：**.bat 不能被 Authenticode 签名**，仍可能被 Windows 询问；解封/信任只对当前用户/本机，分发给他机仍需 CA 证书。详见 docs/SIGNING.md。
- 测试 **67** 个；版本 1.12.0；本轮截图 About 文案更新后重拍，README/ARCHITECTURE/SIGNING 同步，Android 交接包同步到 v1.12.0。

---

## v1.11.1 修正（单位补全第三层 + 中文姓名顺序）

- **为什么 v1.11.0 还有一篇没单位**：`Fast and robust implementation of three-qubit quantum gates…`（DOI `10.1103/ldqg-xtyn`，arXiv `2612.40177`）的 **OpenAlex 与 Crossref 的作者单位也都是空**；上一版只能查这两库，所以仍“未提供”。同时发现该条合并后 6 作者有重复：OpenAlex 写作 `Li Guan-Qiang`，arXiv 写作 `Guan-Qiang Li`，旧姓名兼容不认这种姓/名顺序互换。
- **姓名顺序兼容**：`aggregate._names_compatible` 增加 family-first ↔ given-family 的保守匹配（首 token 与对方末 token 必须完全一致，其余 given token 相等或首字母兼容）。`Li Guan-Qiang` ↔ `Guan-Qiang Li` 现在匹配；合并后该条作者从 6 降到正确的 **5**。
- **arXiv HTML 第三层**：`enrichment.py` 新增 `_ArxivHtmlAuthors`（HTMLParser 只读 `ltx_creator` / `ltx_personname` / `ltx_role_affiliation` 的作者结构化块，不碰正文/参考文献）、`_arxiv_html_lookup`、`_apply_arxiv_html_authors`。只在 OpenAlex（及 Crossref 兜底）后仍 0 单位且论文有 `arxiv_id` 时才用；每次最多 **3 条**，请求 `https://arxiv.org/html/{arxiv_id}`，按姓名兼容把单位并集给已有作者（不新增作者），成功后来源补上 arXiv。失败/无 HTML/无 arxiv_id 静默留空，**不下载或读取 PDF**。实测 arXiv HTML 中该文 5 位作者均为 `School of Physics and Information Science, Shaanxi University of Science and Technology, Xi’an 710021, China`；真实查询 `quantum computing, neutral atoms` 目标第1条：5 作者、5 单位、来源 OpenAlex·arXiv、总耗时 9.66s。
- **效率约束**：OpenAlex 批量主；OpenAlex 完全失败才 Crossref；HTML 只给真正的少数残余且有 arXiv id 的条目（≤3、超时短），不再为找不到的信息强行下载 PDF。测试 **66** 个（新增：arXiv HTML 作者块补单位、姓名顺序互换并集；如 OpenAlex/Crossref 已有单位不会触发 HTML）。版本 **1.11.1**。

---

## v1.11.0 更新内容

- **修复宽查询（例如最新优先）里“只有 DOAJ/arXiv、没有作者单位”**：截图里 `computing, neutral atoms`（4 源、每源50、最新优先）时，`Minimally destructive fast imaging…` 只在 DOAJ 返回（OpenAlex/arXiv/Crossref 的 top50 都没包含它）；DOAJ 记录有 11 位作者但没有单位，旧版只会合并已返回的来源，所以一直“未提供”。v1.11 在合并/本地过滤后、最终排序前增加 **DOI 定向补全**：只对“没有任何作者单位且有 DOI（排除 arXiv DataCite DOI）”的条目，按 DOI 批量查 OpenAlex（≤90 条/3 批），失败才用 Crossref 批量兜底；补到的作者/单位/更精确日期用同一作者并集逻辑合并，并在该条数据来源里加上实际提供元数据的源（目标现在是 `OpenAlex · DOAJ`）。实测目标从 `2026-12` 补为 `2026-12-17`、`11 authors, 11 affiliations`（Kyoto University），最新排序自然从第7升到第4；56 条结果数量不变，总耗时约 8.65s（补全约 0.9s；若 OpenAlex 429 全失败则走较慢的 Crossref 兜底）。失败/429/取消静默，绝不影响搜索；仅对缺单位且有 DOI 的条目，无 DOI 的仍无法补。
- **搜索框下提示写清 AND/OR**：明确“默认 AND：空格、逗号(, ，)、顿号(、)、分号(; ；) 都算 AND（都要命中）；也可写 AND / & / 且 / 并且。OR：OR / | / 或 / 或者（任一命中）；双引号保留完整短语。”删除了原先“gravimeter 可命中 Marine Gravimeter、gravimeters”的例句。
- **滚轮不再误改排序/每源结果**：`ChevronCombo.wheelEvent` 直接 `event.ignore()`；这两个下拉只能点击或键盘换选项，滚动页面时鼠标滑过不会触发 `_on_sort_changed` 重搜。其他控件不改。
- **删除不实的“覆盖方向”文案**：顶部副标题原“物理 · 量子 · 冷原子 · 光镊 —— 多源文献检索”改为「多源文献检索」；欢迎页的“覆盖：冷原子…”和关于对话框的“覆盖领域…”段删除。**鼠标悬浮数据源按钮的说明保留**（含 arXiv 的领域描述，因为那是数据源自己的说明）。示例查询按钮/文档的数据源表格未动。
- **右下角显示当前缩放并持久化**：footer `v1.11.0 · MIT` → `v1.11.0 · 显示比例 120%`；`FontZoomController.scaleChanged` 实时更新 footer。`config.json` 新增 `font_zoom_scale`（默认1.0，范围0.8–1.4），Ctrl+滚轮/Ctrl+±/Ctrl+0 修改后，关闭窗口若变过就写回；下次启动在 `MainWindow._setup_font_zoom_footer` 用 `set_scale(saved, announce=False)` 恢复（不弹启动 tooltip）。原来“缩放不写入 config”的限制取消。
- **高级筛选示例文字更淡灰**：标题/摘要/作者/期刊/最低被引输入框的 PlaceholderText 颜色设 `#AEB9C9`（原全局 `#98A2B3` 经 QSS 会显示为文本深色）。Qt 6.3 不支持 QSS `placeholder-text-color`，所以 `showEvent` 里 polish 后重设 QPalette（`_apply_advanced_placeholder_color`）；实测显示后为 #aeb9c9。
- 版本 1.11.0；**64** 个单测（新增 DOI 补全 3 个场景：OpenAlex 批量补单位/来源、OpenAlex 429→Crossref 兜底、OpenAlex 有响应不触发慢兜底；另 config 数值缩放 roundtrip）。

---

## v1.10.0 更新内容

- **记住上次搜索词**：右上角「设置」新增复选框 **启动时自动恢复上次搜索词（打开时自动检索一次）**，默认开启。每次真正发起检索时把搜索框原文保存到 `config.json` 的 `last_search_query`（只存最新一条，不是历史列表）；关闭该设置后不再记录，并在保存设置时清空已存词。窗口首次显示后，若设置开启、上次词非空且输入框为空，就自动填入该词并调用一次正常检索（复用中文自动翻译/确认/数据源等既有流程）。默认关闭时会连输入框都不填、不发请求。
- **默认排序改为「最新优先」**：左侧排序下拉默认选中「最新优先」（`sort_combo.currentIndex()=1`）；仍可手动切回按相关性 / 最高被引。切换排序仍按 v1.7 重新检索。
- **便携配置（config 不再放 C 盘 APPDATA）**：默认存到**软件自己的目录**——源码运行是 `LitFinder\config.json`；打包后的 exe 是 **exe 同目录的 `config.json`**（onedir 指 `LitFinder.exe` 所在目录，onefile 指单个 exe 所在目录）。环境变量 `LITFINDER_CONFIG_DIR` 仍可覆盖。首次启动若便携 config 不存在、而旧 `%APPDATA%\LitFinder\config.json` 存在，会自动迁移一份到程序目录（旧文件保留作备份）；程序目录只读时仍可从旧文件读取，但保存会失败并提示。设置对话框底部显示实际配置文件路径。`.gitignore` 已加入 `config.json`（含 API Key，勿分发）。
- **证书/分发**：新增 `docs/SIGNING.md` 与 `tools/` 三个脚本。`build_exe.bat` 构建后可自动用证书签名（SHA-256 + 时间戳；本机自签或 CA 证书均可接入），没有证书会明确警告。**自签证书只能让当前用户/本机信任**；公开分发要让陌生电脑不弹未知发布者/SmartScreen，必须使用 CA 签发的代码签名证书（或申请面向开源项目的签名服务）。另提供 `tools\unblock_files.ps1` 去掉下载包的 Zone.Identifier（“每次运行都问是否信任”的常见原因）。`build_exe.bat` 的 onedir 构建现在会复制 README/LICENSE/SIGNING 并压成 `dist\LitFinder-portable.zip`（解压整个文件夹即可运行，无需安装）。本轮仍未实际打包 exe。
- 版本 1.10.0；**62** 个单测（新增便携配置从旧 `%APPDATA%` 自动迁移测试）；GUI 探针验证默认最新排序、设置项读取、首次 show 自动填词检索、关闭时不记录。

---

## v1.9.0 更新内容

- **常驻提示可关闭**：搜索警告/错误 banner 现在包进 `noticeBar`，右侧新增 **×** 按钮（`noticeCloseBtn`，tooltip “关闭提示”）；点击后整条横幅隐藏。它仍会在输入变化/新搜索/新警告时出现（新警告会重新显示）。`QLabel#notice` 样式迁到 `noticeBar` + `noticeText` + `noticeCloseBtn`。
- **调整窗口后保持原条目**：新增 `_view_anchor`（滚动位置/range 变化时记录顶部可见卡片 + 卡片内偏移）；`_resize_freeze_start` 不再在 Resize 事件到达时按已被 Qt 改过的几何重新找 anchor，而是用调整前记住的 anchor；停手重排后 `_restore_resize_anchor` 滚回 `card.top + 原偏移`（clamp）。实测 1400×900→1000×600：顶部第 4 条 offset 37 → 仍是第 4 条 offset 37（scroll 自动 1055→1193），不增加 resize 帧工作量（O(卡片数) 只在滚动/range 变化时算；range 变化延迟到下一事件循环且 resize 中忽略，避免覆盖旧 anchor）。
- **标题/摘要轻量 LaTeX 渲染**：新增 `core/mathtext.py`（纯 Python、无第三方/无 MathJax/WebEngine）：支持 `$...$`、`^{}`/`_{}` 上下标、`\mathrm/\mathbf/\mathit/\text` 等包裹、希腊字母/常用符号、`\frac`/`\sqrt`、`\ensuremath`、APS 的 `\ifmmode...\else...\fi`、`\phantom`/`\rule` 清除；未知命令只丢命令名、内容保留。全部 HTML 转义。`PaperCard` 在标题/摘要含 LaTeX 时转为 RichText（HTML `<sup>/<sub>/<i>/<b>`）；无 LaTeX 仍走原来的 PlainText fast path，字符串只解析一次并缓存。Ctrl+F 高亮使用 `highlight_html_fragment`（只改文本节点，保留 `<sup>` 等标签）。例：`${}^{171}\mathrm{Yb}$` → `<sup>171</sup>Yb`；`T^{-3}` → `T<sup>-3</sup>`；`1/2√(x)` 等。
- **合并改为逐字段并集/择优**（`aggregate.py`）：不再用“`_author_quality` 高于才整份替换作者”的旧逻辑。新增 `_merge_authors`：同长度且逐位兼容时按位置合并，否则按姓名兼容匹配；同一作者姓名取更完整拼写（`Matteo Bergonzoni` 胜 `M. Bergonzoni`），**单位取两源并集去重**（大小写/标点无关），匿名占位可被具名作者替换并保留原单位。其它字段逐个比较：都有时取更优（abstract 取更长、venue 取非 arXiv 正式期刊、kind=article/review 优先于 preprint、正式 DOI 优先 arXiv DataCite DOI、cited_by 取较大、date 取更完整前缀形式），一方缺失则取有的那个；`volume/issue/pages/issn/pdf_url/oa_url/landing_url/arxiv_id` 等缺失补全，ids 并集 setdefault，sources 并集。
- **收起不再闪**：收起卡片/收起翻译后 `PaperCard.layout().activate()` 立即让卡片自身高度在同一事件回调内缩到位。修复前探针：收起翻译第一 tick 仍是旧卡片高 476（detail 已 268），下一 tick 才 376 → 短暂空白帧；修复后第一 tick 就是 376；收起卡片同理 247→104 立即到位。展开不变。
- **两篇文献单位缺失排查**：当前真实 OpenAlex/Crossref 数据里两篇都有单位（Minimally destructive…: 11 作者、首单位 Kyoto University；Fault-Tolerant…: 6 作者、首单位 University of Strasbourg / CNRS），UI 实测也正常显示；之前很可能是只命中 arXiv 预印本记录（arXiv 无单位）或部分源失败/未勾选。本次作者/单位并集合并后，只要任一被选源提供单位就会合并进来：Fault-Tolerant… 现在合并后 6 作者、26 个单位（取 OpenAlex+Crossref 并集），首作者全名 Matteo Bergonzoni + 单位并集。如果还看到“未提供”，请确认 Search 时 OpenAlex/Crossref 已勾选且未失败。
- 版本 1.9.0；**61** 个单测（新增：作者并集 3 个、LaTeX 渲染/高亮 4 个）。

---

## v1.8.0 更新内容

- **中文未知词自动尝试微软翻译**：点击搜索后，若 `glossary.translate_query()` 发现内置词典未收录的中文片段（v1.7 及之前会直接弹“有未识别的中文词”让你手填），现在会先在**后台线程**请求微软 Edge 免费翻译把这几个未知中文片段译成英文（`to=en`，只发送未知短词；仅当用户点击搜索时触发）。
- **确认对话框保留**：翻译完成后仍弹原来的 `QueryEditDialog`（标题变为「已自动翻译未识别的中文词」），显示“原词 → 机器译文”，预填合并后的完整英文检索式，可编辑；点「按此检索」才真正发搜索，点「取消」回到原输入。机器译文仅供参考。
- **最差也有老行为兜底**：微软翻译失败/限流/返回异常时，仍弹原来的「有未识别的中文词」对话框并说明失败原因，未知片段仍按原规则省略、让你手动补英文。
- **位置/运算符不丢**：`glossary` 新增 `QueryPrep.query_template` 与 `fill_query_template()`：未知中文在查询里的位置、空格、逗号/顿号、AND/OR 保持；全未知中文 + 中文 `或`/`且` 也保留了运算符（例：`冷原子 奇异词` → 微软译 `Strange words` → 预填 `cold atoms Strange words`；`未知词 或 神秘词` → `unknown word OR mystery word`）。已知词典词照旧走本地词典，不调用微软。
- **并发/陈旧响应保护**：`workers.QueryTranslationJob`（QObject + daemon 线程）异步执行；`MainWindow` 用递增 token 忽略旧翻译回调，并在新搜索/取消/关闭时作废旧任务。翻译时只 toast 提示，不冻结界面；旧的 `_launch_search`/搜索流程抽出复用。
- **隐私补充**：未知中文搜索词只在用户点搜索后才会自动发送给微软翻译；已知词典词不发送；整句查询/检索历史/Key 不发送。用户仍可在弹窗取消。
- 版本 1.8.0；**54** 个单测（新增 query_template/fill、translate_terms en 请求成功顺序、500 失败、空输入等）。

---

## v1.7.0 更新内容

- **切换排序会真的重新检索**：以前改「最新优先 / 最高被引」只是把已经抓到的（按相关度选的）每源 top N 本地重排；现在改为**重新向各源发请求**，使用新排序对应的源端参数，重新合并、排序、显示。查询词、年份、高级条件、数据源、每源结果数都保持不变。若切换时已有检索在跑，会取消旧 job 并用新排序重发；排序切换不会再弹一次“未识别中文词”确认。
- **源端排序能力**：
  * **OpenAlex**：`sort=publication_date:desc`（最新）/ `sort=cited_by_count:desc`（被引）；相关度模式仍保留 v1.6 摘要补充池（排序模式不启用补充池，避免打乱源端排序）。v1.10 起默认排序改为「最新优先」。
  * **Crossref**：`sort=published&order=desc`（最新）/ `sort=is-referenced-by-count&order=desc`（被引）。
  * **arXiv**：`sortBy=submittedDate&sortOrder=descending`（最新）；arXiv 没有被引数，所以「最高被引」仍按相关度取回再参与总排序。
  * **DOAJ**：`sort=created_date:desc`（最新，按 DOAJ 收录时间，不是出版日期）；无被引数，「最高被引」仍按相关度。
  * **Semantic Scholar**：普通 `/paper/search` 没有 sort（实测 swagger 里 sort 只在 `/paper/search/bulk`，bulk 固定最多给 1000 条且当前匿名常 429），本轮暂保持按相关度取回后参与总排序。
- **不是“拉全库所有结果”**：每个源仍只取用户选的「每源结果」20/50/100 条（默认 50），但现在这些是**按所选排序在源端取到的 top N**；合并后全局按同模式排序（日期降序 / 被引降序 / 相关性加权）。因此切到最新会把当天的新文献排到前面——其中可能有只是在全文里提到关键词、主题相关度较低的新文章，这是“纯时间排序”的预期行为；想更贴主题请切回按相关性。
- **实测**：真实 `gravimeter`（4 源，limit=20）relevance 76 条 → latest 75 条（日期降序验证通过）→ cited 76 条（被引降序验证通过）；latest 前 20 与旧 relevance 前 20 重叠 0、cited 重叠 2，确认不是旧快照本地重排。GUI 实测初搜 `sort=relevance` 后切换「最新优先」自动产生新 job（gen 1→2），outcome.options.sort=latest、top 标题全部换新。
- 版本 1.7.0；**51** 个单测（新增 pipeline sort 传递、OpenAlex 源端 sort 参数/排序模式不触发摘要补充池）。

---

## v1.6.0 更新内容

- **修复 SciEngine 原文链接“不存在”**（例如 `10.3724/j.issn.1000-3045.2026z104098` / Marine Gravimeter）：DOI 本身有效（doi.org→SciEngine 200），但 SciEngine 把 DOI 跳到缺少期刊代码的 `www.sciengine.com/doi/…`（站内显示文章不存在）；正确文章页是 `https://www.sciengine.com/BCAS_CH/doi/10.3724/j.issn.1000-3045.2026Z104098`。现在 Crossref 额外取 `short-container-title`（BCAS_CH）与 `resource.primary.URL`（保留 DOI 原本大小写 Z）；`textutil.sciengine_landing_url()` 在严格校验（host=SciEngine、原路径是 /doi/、短码为全大写代码、DOI 后缀一致）后生成修正链接并存进 `Paper.landing_url`；`preferred_article_url()` 优先它，**DOI 链接仍作为兜底**；卡片「原文」tooltip 会显示“已修正出版社链接”并附 DOI。合并结果已实测得到正确 BCAS_CH 链接；其他网站暂无通用校验（见已知限制）。
- **缓解 OpenAlex“看起来只搜标题”**：在单词查询（如 `gravimeter`，无空格/OR/引号/高级条件）时，OpenAlex 在默认 `search=` 之外额外查询 `filter=abstract.search:gravimeter`；去掉主结果已有的，摘要-only 新条目最多取 `每源上限/4`，保留主结果前一半，之后与剩余主结果交替，仍严格输出 ≤ 每源上限。实测 limit=50：OpenAlex 从 50 条全标题命中 → **38 标题 + 12 摘要-only**；整条检索（4 个可用源）从 177→182 条，摘要-only 27→39。额外查询失败会静默忽略，不影响主结果。
- **搜索范围说明**（不是只搜标题）：OpenAlex `search` 检索标题/摘要/全文；arXiv `all:` 检索全部字段（含摘要）；DOAJ 搜文章元数据；Crossref 主要按题录相关度（多数记录不提供摘要）；Semantic Scholar 需 Key（匿名常 429）。各源都只取「每源结果」上限内条目，再合并去重，故不是学术全库。UI 搜索提示与 tooltip 已更新。
- **单词在词组里无需改写**：`gravimeter` 可命中 `Marine Gravimeter`、`gravimeters`、`absolute gravimeter` 等包含它的短语；本地 `_normalize()` 会去掉空格/标点做子串包含，多词 AND 核验同样能匹配更长词组。作者 keywords 没有单独的 OpenAlex `keywords.search` 字段（实测 API 400）；真正只出现在作者 keyword、标题/摘要/全文都没有的词，当前不保证可检索——可把关键词作为标题/摘要词直接搜（如 `gravimeter` 已覆盖得足够）。
- 版本 1.6.0；当时单测 **49** 个（新增 SciEngine 链接修复/Crossref 解析/合并/摘要补充池测试；v1.7 起总数 51）。

---

## v1.5.0 更新内容

- **更换应用图标**：采用候选 B 的黑白扁平版——**白底、纯黑几何 L、黑色放大镜环+手柄**；去掉蓝金渐变、金色、内高光、阴影等所有装饰，只保留黑白与透明圆角。顶部 logo（40px）、窗口/任务栏图标、欢迎页/搜索中 logo 全部同步。
- 图标为自绘几何形（L 由两段圆角矩形构成，不用字体/现成标志）；像素检查：**0 个彩色像素**（#FFFFFF、#000000、透明 + 抗锯齿灰阶）。
- 同步更新 `assets/litfinder_512.png`、`litfinder_256.png`、`litfinder.ico`（16/20/24/32/40/48/64/96/128/256 多尺寸）及 `theme.logo_pixmap()` 的 QPainter 绘制（镜像同款几何）。
- 候选稿与最终预览在 `assets/icon_candidates/`：`00_icon_options_sheet.png`（A–F 全候选）、`final_B_mono_preview.png`（最终黑白版）。

![最终图标：方案 B 黑白扁平版（含 128/64/48/32/24/16 预览）](assets/icon_candidates/final_B_mono_preview.png)

---

## v1.4.0 更新内容

- **英文/数字改成 Times New Roman，中文不变**：应用字体 families = `Times New Roman, Microsoft YaHei UI, Segoe UI, Arial`。逐字符回退实测：拉丁字母/数字走 Times New Roman，中文走微软雅黑（glyph runs 验证）；标题/按钮/摘要/数字等全窗口一致。
- **缩放和窗口 resize 提速**：
  * 取消“每次缩放都重设全量 QSS”的做法。字号改为 `objectName → 像素字号` 的字体角色（72→76 个），Ctrl+滚轮只更新约 370 个控件的 QFont + app 基础字体；实测 `set_scale` 调用 **~2200ms → 约 30–60ms**；连续滚轮 70ms 内的多次只合并应用一次。
  * 窗口拖动时先冻结主 layout，停止 100ms 后一次性重排；连续 resize 调用从 **~110–160ms/次 → 首下约 0.17s、之后约 6–10ms/次**，停下后尺寸/布局正确。窗口尺寸改变期间卡片区会短暂保持旧宽度，松手后刷新一次。
- **卡片文字可选中复制**：标题、年月、期刊、第一单位、摘要、作者与单位、DOI、数据来源、中文译文都恢复为可鼠标选中，`Ctrl+C` 可复制。第一单位保留点击展开：用“拖动距离 + 是否选中文字”判断——**拖动选字不会触发展开，单击才展开/收回**。
- **每个条目新增「翻译」按钮**（紧挨在「导入 Zotero」右边）：点击后联网把**标题 + 摘要**翻成简体中文，在摘要下方显示译文框（中文标题 + 中文摘要）。再次点击“收起翻译”可隐藏，再点从缓存显示不再请求。
  * 源：**微软 Edge 免费翻译端点**（`edge.microsoft.com/translate/translatetext`，无 Key、无登录，实测标题+摘要 0.6 秒返回）。标题/摘要以字符串数组批量发送；超长摘要按 1800 字符分块；每张卡的翻译结果缓存（同次检索内）。
  * 机器翻译仅供参考；界面标注“微软 Edge 翻译提供（机器翻译，仅供参考）”。只有用户点击翻译时才会把该条的公开标题/摘要发给微软。（v1.8 起，点击搜索时若有词典未收录的中文短词，也会自动尝试翻译这几个短词，结果仍弹窗确认。）
  * 已实测百度/有道当前无 Key 的公开入口不可用（需要登录 / 401 / 1022 风控 / 官方 API 需授权），所以主选微软 Edge 新端点。
- **关于声明更新**：不再写临时人设；改为基于真实生成环境 **DeepSeek Harness（DSH）**、模型 **deepseek-flash**、一位 coding agent、历经十几轮“友好磋商”的诙谐说明。不含用户、姓名或具体对话。
- 版本 1.4.0；单测 45 个（新增翻译分块/解析/mock 网络、字体角色与静态 QSS 测试）。

![关于对话框：DeepSeek Harness / deepseek-flash 的诙谐声明](docs/screenshots/18_about_v14.png)

---

## v1.3.1 更新内容

- **「原文」优先用正式 DOI 链接**：只要记录里有正式出版 DOI（如 `10.1103/5l6x-4377`），「原文 ↗」就打开 `https://doi.org/<正式DOI>`；不再被较早来源的 arXiv URL 抢走（实测关掉 OpenAlex、仅 arXiv+Crossref+DOAJ 时，`venue=PRX Quantum`、原 url 为 arXiv，仍正确打开 DOI / PRX）。
- **小心 arXiv 也有 DOI**：`10.48550/arXiv.*` 是 arXiv 的 DataCite DOI，**不会**被当作正式出版 DOI；只有 arXiv DOI 或无正式 DOI 时「原文」继续回退到原 arXiv 地址，不会拼出假的正式版链接。
- **同时保留预印本入口**：有正式 DOI 且记录带 arXiv ID 时，除「原文 ↗」(DOI) 外还显示 `arXiv ↗` 按钮，可打开预印本页面；PDF / OA 按钮逻辑保持不变。
- **合并优先级**：多源合并时正式 DOI 优先于 arXiv DOI（即使 arXiv/预印本记录先进入合并）；被引条目的「原文」也统一优先正式 DOI。
- 版本 1.3.1；新增/更新单测共 42 个。

![正式版 PRX Quantum 卡片：原文=正式 DOI 链接，另有 arXiv 预印本入口](docs/screenshots/16_formal_doi_links.png)

---

## v1.3.0 更新内容

- **卡片点击交互修正**：标题、期刊、日期**不再可点击**触发展开。只有收起来的第一单位可点击，且**只展开/收回这个单位本身**（不会打开整条卡片的摘要区）；整卡详情仍由「展开 + / 收起 -」控制。
- **第一单位、期刊、被引数放在同一行**：journal（最多 260px 省略，悬停可看全称）、被引按钮、第一单位（按剩余宽度动态省略）都在同一 meta 行；点开单位时在同行内换行显示完整单位。
- **Ctrl+F 改为命中词高亮**：命中的词以**黄色背景直接标在标签文本中**（标题、摘要、作者/单位、期刊），不再只是给整张卡片描边；当前命中卡仍有橙色边框提示。
- **被引窗口也支持 Ctrl+F**：查找条按**当前活动窗口**工作——主窗口查检索结果，被引窗口查引用列表（标题/作者/日期/期刊/被引）。匹配词同样黄色高亮；Enter 下一个 / Shift+Enter 上一个 / Esc 先关查找条；命中尚未显示的被引条目会自动加载/滚动到该条。
- **全局字体缩放**：任意窗口按住 **Ctrl+滚轮** 可放大/缩小全部字体（80%–140%，每格 10%，所有窗口统一比例）；`Ctrl+=`/`Ctrl+-` 也可调，`Ctrl+0` 恢复 100%。宽度固定的对话框会自动按新的内容高度长高，避免输入框/文本被挤扁；已实测 140% 下 1400×900、1000×600 以及设置/关于/目录选择对话框。
- **翻译保留分隔符**：多个中文词翻译成英文后，中间的 `, ， 、 ; ； : ：` 保留（统一为“符号+空格”），显式 `AND`/`OR` 也保留。例如 `冷原子、光镊` → `cold atoms、 optical tweezers`（仍是 AND 语义）；`冷原子 或 光镊` → `cold atoms OR optical tweezers`。
- **停靠按钮文案**：停靠状态按钮显示 **「取消停靠」**（点击＝脱离停靠、变为可拖动独立窗口）；浮动状态的原按钮 **「停靠」** 不变（点击＝停靠回左侧）。不再使用「弹出」这个按钮文案。
- 关于对话框增加 Ctrl+F（当前窗口查找）与字体缩放说明；版本 1.3.0。

---

## v1.2.0 更新内容（历史；被 v1.3.0 取代的交互以 v1.3.0 为准）

- **检索词语义更明确**：空格 / 逗号 / 顿号 / 分号 = AND（都要包含）；`OR` / `|` / 或 / 或者 = OR；`AND` / `&` / 且 = AND；双引号表示短语。详见下文「多检索词逻辑」。
- **简略卡片重构**：只保留 **标题、年月、期刊、被引数、第一单位**；过长第一单位显示省略号，**点击标题/期刊/日期/第一单位（或展开按钮）即可展开**并自动换行，再点收起。**数据来源移到展开内部**；展开里不再重复期刊。
- **结果默认展开**，并新增 **「全部展开」/「全部收起」** 按钮；可在「设置」里修改“默认展开结果卡片”（默认开启）。
- **Ctrl+F 改为当前窗口/结果页内容查找**：在标题、摘要、作者/单位、期刊中查找；Enter 下一项、Shift+Enter 上一项、Esc 关闭；命中卡片自动展开/高亮并滚动。原“聚焦关键词输入框”改为 **Ctrl+L**。
- **左侧工具区顺序**：关键词/检索 → 高级检索（展开时）→ 年份/排序/每源结果 → 数据源。**浮动窗口可拖动**（按住头部/标题），按钮文案改为「弹出」→ **「取消停靠」**；浮动时保持淡蓝灰配色并带圆角窗口边框。
- **Zotero 导入目录可选**：点「导入 Zotero」/「全部导入 Zotero」会先弹出目标选择：**当前目录**（带说明）或 **其他目录**（从列表手动点选）。顶部 Zotero 状态每 **10 秒**自动探测一次（无阻塞、无 sleep 忙等）。
- **被引文献三源自动聚合**：不再手动切源；自动同时查 **OpenAlex、Semantic Scholar、OpenCitations**，合并去重并按时间（最新优先）排序。仍可「抓取全部（3 个来源）」，再按每批 100 条「显示更多」。
- **多个中文词逐词翻译**：逗号/顿号/分号分隔的中文词逐个翻译；不在词典中的词会在弹窗中逐个列出，并预填英文检索式供修改。
- 多词/未识别词/引号短语的中文「或」「且」连接词会被保留为 OR / AND。
- 「关于」中声明生成环境（DSH / deepseek-flash 的诙谐版说明，v1.4 更新），并列出快捷键。

---

## 快速开始

**直接运行（无需安装）：**

```bat
run.bat
```

或在本目录执行：

```bat
python -m litfinder
```

> 已在 Python 3.10.1 + PySide6 6.3.2 + requests 2.31.0 下测试通过。
> 如果提示缺少依赖：`python -m pip install -r requirements.txt`

打开后：

1. 在**左侧工具区**输入关键词（中英文可混用），回车或点「检索」。
2. 右侧显示结果卡片（默认展开）：标题下的一行是 **期刊/预印本 + 被引数 + 第一单位**；展开区有数据来源、摘要、作者与单位、DOI。
3. 用「展开 + / 收起 -」（或右上角「全部展开」「全部收起」）切换详情；第一单位过长时只有**点击这个收起来的单位**才会展开它自己并换行，再点收回——不会打开整条卡片，点标题/期刊/日期无反应。
4. 按 **Ctrl+F** 在当前活动窗口查找（主结果窗口查检索结果；被引窗口查引用列表），匹配**词**会黄色高亮；按 **Ctrl+L** 聚焦关键词输入框。
5. 点「被引 xxx」查看三源自动聚合、去重后的被引文献列表；可继续「抓取全部（3 个来源）」。
6. 点「原文 ↗」用正式出版页打开（有正式 DOI 时 = `https://doi.org/<正式DOI>`；arXiv 的 `10.48550/…` 不算正式 DOI）；「arXiv ↗」/「PDF ↗」/「OA 全文 ↗」为对应的预印本/全文链接。
7. 点「导入 Zotero」保存单篇，或右上角「全部导入 Zotero」保存全部未导入的结果；每次会先让您选择目标目录。
8. 按住 **Ctrl+滚轮** 可统一缩放全部窗口的字体（80%–140%）；Ctrl+0 恢复。详见下文「字体缩放」。

![欢迎页](docs/screenshots/01_welcome.png)

> v1.15.3：欢迎页已移除快捷词按钮，只保留 logo、标题和引导说明。

---

## 界面布局

- **左侧「检索工具」**（`QDockWidget`）：自上而下为
  1. 关键词输入 +「检索」按钮 +「高级检索 +」入口
  2. 高级筛选面板（仅展开时显示）
  3. 检索式提示 /「修改检索式」（翻译到英文时）
  4. 年份、排序、每源结果数
  5. 数据源
- 工具区宽度可在 300–380px 间随窗口收缩；主窗口最小约 1000×600，高分/小屏会按屏幕可用区域调整初始大小；长标题/摘要/单位会自动换行。1000×600 实测布局如下：

  ![最小窗口 1000×600](docs/screenshots/12_min_window.png)
- 顶部按钮 **「隐藏」** 收起工具区；顶部右侧「显示工具」恢复。右上角也有 **「隐藏工具 / 显示工具」** 按钮。
- 停靠状态按钮是 **「取消停靠」**：点击工具区脱离停靠，变成独立小窗口；浮动后按钮显示 **「停靠」**（原按钮，点击停靠回左侧）。按住顶部「检索工具」或标题即可拖动窗口，双击可切回停靠。浮动窗口为淡蓝灰背景 + 圆角边框（与主界面同配色），可正常调整大小。
- 主窗口右上角 Zotero 状态每 10 秒自动探测：`● Zotero 已连接` / `○ 未检测到 Zotero`。

| 隐藏侧栏（结果占满） | 工具区浮动窗口 |
|---|---|
| ![隐藏侧栏](docs/screenshots/08_sidebar_hidden.png) | ![浮动工具区](docs/screenshots/09_dock_floating.png) |

---

## 多检索词逻辑（重要）

程序在发送前会按以下规则把输入解析成：

- **OR 组**：用 OR 分开的几个分支；分支之间是“任一分支命中即可”。
- **AND 组**：同一个分支内，所有词都需命中。
- 优先级：**AND 比 OR 高**，即 `A B OR C D` 表示 `(A 且 B) 或 (C 且 D)`，不是 `A 且 (B 或 C) 且 D`。

| 写法（示例） | 语义 |
|---|---|
| `cold atoms`（空格） | `cold` **AND** `atoms`（两个词都要有） |
| `cold atoms, optical tweezers`（英文逗号） | 全部为 **AND**：cold、atoms、optical、tweezers 都要包含 |
| `冷原子、光镊` / `冷原子，光镊` / `冷原子；光镊` | 中文词逐个翻译，**中间标点保留**：`cold atoms、 optical tweezers` → cold 且 atoms 且 optical 且 tweezers（AND） |
| `cold atoms OR optical tweezers` | 两个 OR 分支：`(cold 且 atoms) OR (optical 且 tweezers)` |
| `冷原子 或 光镊` / `冷原子或光镊` / `冷原子 或者 光镊` | 同上，中文「或/或者」自动保留为 **OR**（两个分支） |
| `cold atoms | optical lattice` | `|` 等价于 OR |
| `cold atoms AND optical lattice` / `cold atoms & optical lattice` / `冷原子 且 光镊` | 显式 AND（与空格/逗号等价） |
| `"optical tweezers"` | 双引号内作为一个**短语整体**；在 OR 分支中同理：`"optical tweezers" OR "atom interferometry"` |

补充说明：

- 同一个词/短语在组内重复只算一次；`AND`、`OR` 不区分大小写（推荐大写）。
- 翻译中文词时会**保留中间的标点**（`,`、`，`、`、`、`;`、`；`、`:`、`：` 等原符号保留，统一为“符号+空格”），显式写出的英文 `AND`/`OR` 以及中文 `或/或者/且/并且` 也都会保留；不会把多个词粘成一个复合词。无论符号是空格、逗号还是顿号，语义仍是上述 AND（除非显式 OR）。
- 解析后，如果包含多个词或 OR 分支，程序会再对**返回结果**在标题、摘要、期刊、作者姓名及单位里做一次**本地核验**（不区分大小写、去掉标点空格后做包含匹配），使 AND / OR 语义更确定。单个关键词检索直接采用数据源的相关性结果，不额外过滤。
- OR 的每个分支都会分别向各数据源发起该分支的检索，再按分支交错合并；`抓取/每源结果数` 的限制对每个分支×来源生效。
- 本版**不支持 NOT / 减号排除语法**（`-word` 里的 `-` 会被当作标点）。如需排除，请改用更精确的词语或高级检索。
- 各数据源自身的检索/分词能力不同，“本地核验”能提升一致性，但也会过滤掉仅在全文/关键词字段里命中、未出现在标题摘要中的结果；如果太严可减少词数或改用 OR。

---

## 结果卡片：简略信息、展开与页内查找

**简略卡片（收起时）显示：**

- 序号、**标题**（自动换行）、**年月**（`YYYY-MM`，只有年份时显示 `YYYY`；无日期显示“日期未知”）
- 同一 meta 行：**期刊**（前缀「期刊 · / 预印本 · / 会议 ·」；缺失显示“期刊信息未提供”；过长省略，悬停看全名）、**被引数**按钮（点击查看被引文献）、**第一单位**（第一作者的第一条单位；第一作者未提供时取后续作者的第一条）。
- 操作按钮：原文/PDF/OA、导入 Zotero、展开 + / 收起 -。**数据来源徽章只显示在展开区**。

**点击交互（v1.3）：**

- **只有第一单位可点击**：第一单位过长时按**当前可用宽度**动态加省略号（不是固定像素）；**点击收起的单位** → 只把这个单位在**同一 meta 行内换行**显示完整，再次点击 → 收回省略号。它**不会**打开整条卡片的摘要区。
- **标题、期刊、日期均不可点击展开**（普通标签）。整卡详情只由「展开 + / 收起 -」（或「全部展开/全部收起」）控制。
- 整卡详情展开时，第一单位也随之完整显示（此时单位文字不可点）；点「收起 -」收起整卡时，单位也回到收起状态。
- 展开区内容：**数据来源**、摘要、作者与单位、DOI。**不重复期刊**。
- **默认展开**：可在「设置」勾选/取消「默认展开结果卡片（显示摘要、作者与单位、数据来源等）」。该选项保存到本机配置并立即应用。
- **全部展开 / 全部收起**：结果区右上角两个按钮。当前显示的所有卡片一起展开或收起；之后「加载更多」的新卡片沿用这个状态，直到下一次检索（回到“默认展开”设置）。

![默认展开的卡片；期刊/被引数/第一单位同一行](docs/screenshots/02_results.png)

![收起后的简略卡片](docs/screenshots/03b_results_collapsed.png)

![只点开第一单位的独立交互（整卡仍未展开）](docs/screenshots/15_unit_only_expanded.png)

### Ctrl+F 页内查找（按当前窗口）

- **主窗口**按 **Ctrl+F** 打开结果面板上方的查找条；**被引情况窗口**也按 **Ctrl+F** 打开同样的查找条（查被引列表的标题/作者/日期/期刊/被引数）。搜索是当前活动窗口的工具：在哪个窗口按就在哪个窗口里找。
- 主窗口查找**当前检索结果**的全部（包括尚未“加载更多”的条目，需要时会自动加载并滚动到命中卡）。被引窗口查找当前已聚合的引用（尚未显示的引用会自动加载那一批）。
- 输入即定位第一个匹配，并显示 `1 / 3 · 摘要`（被引窗口 `1 / 25 · 标题`）计数与命中字段。
- **命中词本身以黄色背景高亮**在标签文本中（标题、摘要、作者/单位、期刊；不是只圈整张卡片）。当前命中卡另有橙色边框。若匹配在摘要或作者/单位里，会自动展开该卡；被引窗口会自动滚动到命中行。
- **Enter** 下一个 · **Shift+Enter** 上一个 · 也可点「上一个/下一个」 · **Esc** 关闭查找条并清除高亮（被引窗口里 Esc 先关查找条，不关窗口）。
- 原“聚焦关键词输入框”的快捷键改为 **Ctrl+L**。关于对话框也列出这些快捷键。

![Ctrl+F 查找：命中词在标题/摘要中黄色高亮](docs/screenshots/10_findbar.png)

![被引情况窗口里的 Ctrl+F：标题内词高亮](docs/screenshots/14_citations_findbar.png)

### 字体与字体缩放（Ctrl+滚轮）

- **字体（v1.4）**：英文和数字统一为 **Times New Roman**，中文继续用原来的 **Microsoft YaHei UI**（字体回退顺序：`Times New Roman, Microsoft YaHei UI, Segoe UI, Arial`）。用 QTextLayout glyph runs 实测：中文 glyph → Microsoft YaHei UI，英文/数字 glyph → Times New Roman。
- 在**任意窗口/页面**按住 **Ctrl** 滚动鼠标滚轮：全部字体统一放大/缩小（**80%–140%**，每格 10%）；主窗口、被引窗口、设置/关于/目录选择等共享同一比例。
- `Ctrl+=` / `Ctrl+-` 也能放大/缩小；`Ctrl+0` 恢复 100%。连续滚轮 70ms 内的多次变化会合并成一次应用。
- **新机制（v1.4）**：QSS 不再包含 `font-size`，改为 `objectName → 像素字号` 的字体角色，由 `FontZoomController` 设置控件 QFont。缩放只改约 370 个控件字体 + 应用基础字体，不再每次 `app.setStyleSheet` 重抛光全部 1000+ 控件。实测单次 `set_scale` **从约 2.2 秒降到约 30–60ms**；新卡片/新对话框在 `Polish` 时自动套用当前比例的字号。
- 窗口拖动缩放时（v1.4）：在 resize 事件前暂时冻结主 layout，停止 100ms 后启用并一次性重排。连续 resize 调用从每下约 110–160ms 降为首下约 0.17s、其余约 6–10ms/次，停下后布局自动恢复到正确尺寸（拖动期间卡片区会短暂保持旧宽度）。
- 文字重新换行、卡片自动增高、列表/滚动区自适应；**固定宽度对话框会自动按新内容高度长高**（`layout.heightForWidth(当前宽度)`）。
- 已在 140% 下验证 1400×900 与最小 1000×600 主窗口、设置/关于/目录选择/被引窗口；80% 下也正常。v1.11 起缩放比例写入 config 的 `font_zoom_scale`，重新打开恢复上次比例；footer 显示当前“显示比例 XX%”。

![Ctrl+滚轮放大到 140% 的主窗口](docs/screenshots/13_zoom_140.png)

### 文字选中复制与卡片翻译（v1.4）

- 每个条目的**标题、年月、期刊、第一单位、摘要、作者与单位、DOI、数据来源、中文译文**都可用鼠标选中文本，`Ctrl+C` 复制（已验证选中 'Recent Advan' → Ctrl+C 剪贴板一致）。
- **第一单位的点击 vs 选字**：在收起的单位上**拖动鼠标**只会选中文字，不会误触发展开；**单击**才展开/收回第一单位。详情展开时单位已全显。
- 每条新增 **「翻译」** 按钮，位于「导入 Zotero」右边。点击后联网翻译**标题 + 摘要**，结果在摘要下方蓝色译文框显示（中文标题 + 中文摘要）；按钮文案 `翻译 → 翻译中… → 收起翻译`，再次点击可收起，再点用缓存显示不重复请求。翻译文字也可选中复制。
- 翻译源：**微软 Edge 免费翻译端点**（`https://edge.microsoft.com/translate/translatetext`，`from=` 自动检测 → `zh-Hans`）。无 Key/登录；实测一次翻译标题+摘要约 0.6 秒。请求体是字符串数组 `["标题","摘要分块…"]`，超长摘要按 1800 字符分块。返回里的检测语言不保存，只取译文。
- 机器翻译仅供参考（例如 “gray-molasses” 会被直译得不准）；每条译文框都标注「微软 Edge 翻译提供（机器翻译，仅供参考）」。
- 隐私：只有**点击某条目的「翻译」时**才会把这一个公开条目的标题/摘要发给微软；v1.8 起，点击**搜索**时若有词典未收录的中文片段，也会把这几个未知短词发给微软（to=en）以自动尝试翻译，结果仍先弹窗供确认。不发完整检索历史、Key、文件名或本地配置。翻译任务在后台线程执行，不阻塞主界面。
- 同次检索内按 `id(paper)` 缓存译文（新检索清空）；某卡翻译进行中/被排序重建、或网络失败时都有容错，不会崩溃；失败会在译文框显示可读原因。
- 已实测：百度 web/官方无 Key 入口均不可用（errno 1022 / 52003），有道 demo 需登录（401）、网页入口为 SPA 无直连接口；LibreTranslate 公共实例被 Cloudflare 403/502；Google 端点在当前网络 TLS 不通。故主选可用的微软 Edge 新端点。

![卡片翻译结果（微软 Edge 翻译）与 Times New Roman 字体](docs/screenshots/17_translation_and_fonts.png)

---

## 高级检索

高级筛选面板位于检索按钮下方（仅展开时显示）；可以只填其中任一项（此时主关键词可留空）：

| 条件 | 说明 |
|---|---|
| 标题包含 | 在文章标题中匹配该词/短语 |
| 摘要包含 | 在摘要中匹配该词/短语 |
| 作者 | 作者姓名的一部分即可（如 `Albert Einstein`） |
| 期刊 / 会议 | 如 `Nature` |
| 最低被引次数 | 非负整数；留空 = 不限 |

使用方式：填好条件后点「检索」（或高级输入框里按回车）；面板右上「清空」清除所有高级条件。结果计数会显示「高级条件」。

各来源对高级条件的支持程度不同：

- **OpenAlex**：标题 `title.search`、摘要 `abstract.search`、作者 `raw_author_name.search`、最低被引 `cited_by_count:>N` 都是官方过滤字段；期刊名会先通过 OpenAlex `/sources` 解析成 source ID 再用 `primary_location.source.id` 过滤，最精确。
- **arXiv**：标题 `ti:`、摘要 `abs:`、作者 `au:` 进入官方查询语句；被引数不可得，设置「最低被引」时 arXiv 结果会被过滤掉。
- **Crossref**：`query.title`、`query.author`、`query.container-title` + 本地字段核验；作者查询较模糊，本地只保留确实匹配的结果。
- **DOAJ / Semantic Scholar**：把条件并入查询词后做本地字段核验；没有被引数据时会被「最低被引」筛掉。

> 提示：搜索是“命中后筛选”；如果高级条件太严，可能结果很少。可用主关键词 + 高级字段逐步收紧。

高级筛选面板位于左侧检索卡片中，在「年份/排序/每源结果/数据源」之前：

![高级检索面板](docs/screenshots/05_advanced_search.png)

---

## 排序、字段与数据来源

- **最新优先**（v1.10 起的默认）：按出版日期降序。
- **按相关性排序**、**最高被引**：一键切换。**切换后会按当前查询/年份/高级条件/数据源/每源上限重新向各源检索**（v1.7），并把源端按最新（日期降序）/最高被引（被引降序）给出的结果合并排序——不再只是本地重排旧的 top N。OpenAlex、Crossref、arXiv（仅最新）和 DOAJ（最新按收录时间）支持源端排序；Semantic Scholar 仍按相关度返回后参与总排序。若切换时已有检索进行中，会取消旧任务并以新排序重发。
- **每源结果数**：20 / 50 / 100 条（默认 50）；是各源按当前排序取回的条数上限；去重合并后显示（先显示 20 条，其余「加载更多」）。不会拉学术全库，只取每源该排序的 top N。
- **年份**：起始 / 截止年份，可只填一侧。
- **原文链接 / 正式 DOI（v1.3.1；v1.6 增加修复）**：`原文 ↗` 优先使用修复后的出版社 landing_url（如 SciEngine 的 `BCAS_CH` 期刊代码路径），否则使用正式 DOI（`https://doi.org/<DOI>`），如 `10.1103/5l6x-4377`。`10.48550/arXiv.*` 属于 arXiv DataCite DOI，**不会**被当成正式出版 DOI（纯 arXiv 记录仍回退到 arXiv abs 页）。合并时正式 DOI 优先于 arXiv DOI；若正式版与 arXiv 预印本都存在，会额外提供 `arXiv ↗` 按钮（例如 PRX Quantum 正式版 + arXiv:2605.13387）。
- **数据来源**徽章（OpenAlex / arXiv / Crossref / DOAJ / Semantic Scholar）现在只放在**展开区**第一行，表示元数据提供方，不代表发表期刊。
- **作者**：展开区默认显示前 15 位（含单位）；数据源标为 Anonymous 的作者会原样显示并在作者区给出橙色提示，不会隐藏或伪造姓名。

---

## 中英文混用与未识别词

内置词典（`core/glossary.py`）覆盖冷原子 / 量子 / 光学常用术语，**已知词本地翻译，不联网**；v1.8 起，词典未收录的中文片段在点击搜索时会**自动尝试微软翻译**（见下），仍弹对话框确认。支持中英混用与中英文多词分隔：

| 您输入 | 实际发送给数据源的检索式（示例） |
|---|---|
| `冷原子` | `cold atoms` |
| `冷原子、光镊` 或 `冷原子，光镊` | `cold atoms optical tweezers`（AND） |
| `冷原子 quantum computing` | `cold atoms quantum computing` |
| `光镊 DNA` | `optical tweezers DNA` |
| `laser cooling 量子纠错` | `laser cooling quantum error correction` |
| `Rydberg 原子阵列 experiment` | `Rydberg atom array experiment` |
| `冷原子 或 光镊` | `cold atoms OR optical tweezers`（OR 两分支） |
| `optical tweezers`（纯英文） | `optical tweezers`（原样） |

- 识别到中文词时，左侧会显示「中文关键词已转换为英文检索式：…」，旁边有「修改检索式」可编辑重搜。
- **多个中文词**（用逗号、顿号、分号等分隔）会逐个替换；词典未收录的中文片段（例如 `冷原子 奇异词` 中的 `奇异词`）在点击搜索后会**自动尝试微软翻译**，弹「已自动翻译未识别的中文词」确认框（显示 `奇异词 → Strange words`，预填 `cold atoms Strange words`），可编辑后点「按此检索」，或取消回到原输入。**不会静默丢弃**。如果翻译失败，仍弹原来的「有未识别的中文词」并将未识别片段省略，让你手动补英文。
- 如果整个查询都没识别到，同样会自动尝试翻译并弹出确认框；翻译不了则预填原词让你修改。**只有点「按此检索」后才真正发搜索**。
- 中文「或/或者」与「且/并且」会在翻译时保留为 OR / AND，不会当作未识别词；未知词模板保留这些运算符与原来的位置（例如全未知 `未知词 或 神秘词` → `unknown word OR mystery word`）。
- 词典在 `litfinder/core/glossary.py`，可直接增加条目；已知词典词不会为自动翻译联网。
- 未识别词弹窗统一走 `QueryEditDialog`（见 `ui/dialogs.py`）；v1.8 自动翻译流程在 `ui/main_window.py` 的 `_translate_unknown_query` / `_on_query_translation_done`，核心为 `core.glossary.query_template` + `fill_query_template()` 与 `core.translation.translate_terms()`。

![v1.8 自动翻译未识别中文词后的确认对话框](docs/screenshots/20_unknown_auto_translate.png)

![翻译失败时仍保留原来的未识别词编辑对话框（旧版截图）](docs/screenshots/07_unknown_terms_dialog.png)

---

## 数据源与访问说明

### 检索的五个学术来源

| 数据源 | 覆盖 | 是否需要 Key | 备注 |
|---|---|---|---|
| **OpenAlex** | 全球开放学术索引，期刊/会议/预印本，含摘要、作者单位、被引 | 可选（推荐） | 匿名检索经常限流：程序会自动等待并重试。免费 Key 后基本即时返回 |
| **arXiv** | 物理、量子、冷原子、凝聚态预印本 | 免费无需注册 | 遵守 arXiv 3 秒请求间隔；arXiv 不提供作者单位 |
| **Crossref** | 期刊、会议、预印本 DOI 元数据 | 免费无需注册 | 部分记录无摘要（界面会显示该来源未提供摘要） |
| **DOAJ** | 开放获取期刊 | 免费无需注册 | 摘要/作者单位较完整 |
| **Semantic Scholar** | 语义学者 | 可选（匿名常 429） | **默认不勾选**；填免费 Key 后会自动勾选 |

### 被引文献的自动聚合来源（v1.2）

点「被引 xxx」后，对话框会**自动并行询问三个来源**（无需手动选择）：

1. **OpenAlex** — `filter=cites:W...`，最新优先；匿名最多翻到前 10,000 条，有 Key 用 cursor 可继续翻页。
2. **Semantic Scholar Graph API** — `/paper/{id}/citations`，匿名可用但可能限流（429，可填免费 Key）。
3. **OpenCitations COCI** — 开放引文索引（引用 DOI 列表 + 引用创建日期）；再用 **Crossref** 的多 DOI 过滤补齐标题/作者/期刊等元数据（个别补不到元数据的条目会只显示 DOI）。

合并后：

- 按 DOI / arXiv ID / 标题（含别名）**自动去重**；同一篇文献的字段会合并（作者、单位、摘要、期刊等取更完整者），按**发布时间最新优先**排序。
- 初始显示各源最新的 25 条（合并后通常 50+ 条，取决于去重命中）；点底部 **「抓取全部（3 个来源）」** 后会抓取全部三源并再次合并去重；列表以每批 100 条渐进显示（「显示更多（剩余 N 条）」）。
- 某个源限流/失败/缺少标识（如没有 DOI）**不会阻止其他源的结果**：状态区会注明哪个源未完全及原因；部分条目只有 DOI 时会明确显示为 `DOI: ...`。
- 各源引用判断与收录范围不同，`被引次数` 也会因源而异；合并排序只做收录去重，不等同于 Web of Science / Scopus 的引文统计。

![三源自动聚合去重后的被引情况窗口](docs/screenshots/06_citations_dialog.png)

### 在线翻译来源（v1.4；v1.8 增加未知词翻译）

- 联网时机：① 用户点某条目的 **「翻译」** 按钮（标题+摘要，to=zh-Hans）；② v1.8 起用户点 **搜索** 且输入中有词典未收录的中文短词（只发送这些未知短词，to=en；译文仍弹窗确认，不直接发搜索）。
- 源为 **微软 Edge 翻译的免 Key 免费端点**：
  `POST https://edge.microsoft.com/translate/translatetext?from=&to=zh-Hans&isEnterpriseClient=false`
  （body 为字符串数组 `["标题", "摘要分块", …]`，无 Authorization/Key）。未知词翻译使用同一端点，`to=en`。
- 该端点原本给 Edge 浏览器翻译用，2026 年旧 `edge.microsoft.com/translate/auth` 令牌端点已 404，程序用的是**新可用的免令牌端点**；如果未来微软再次改动，界面会在译文框/确认对话框显示失败原因，不影响检索等其他功能。
- 发送内容：
  * 点击卡片翻译时：该条**公开标题与摘要**（长摘要分块，每块≤1800字符）；
  * 点击搜索且含未知中文短词时：**只发送这些未知短词**（例如 `奇异词`）；已知词典词、完整查询式、检索历史、API Key、文件路径或本地配置**不发送**。
  * 不保存到配置文件；卡片译文只在内存缓存到下一次检索。
- 百度/有道等入口需要 Key 或登录/签名，实测无 Key 版不可用，因此未采用；LibreTranslate 公共实例也被 Cloudflare 拦截。

---

## API Key 与设置

右上角「设置」可填写：

- **OpenAlex API Key**：<https://openalex.org/settings/api> 免费申请
- **Semantic Scholar API Key**：<https://www.semanticscholar.org/product/api> 免费申请
- **默认展开结果卡片** 勾选项（默认开启）
- **启动时自动恢复上次搜索词** 勾选项（v1.10，默认开启；见上）

Key 和上次搜索词只保存在软件目录的 `config.json`：源码运行是 `LitFinder\config.json`，打包后是 **exe 同目录的 `config.json`**（v1.10 起不再默认写 `%APPDATA%`；旧的 `%APPDATA%\LitFinder\config.json` 首次会自动迁移并保留备份）。可用环境变量 `LITFINDER_CONFIG_DIR` 覆盖目录。设置里填 S2 Key 后会自动勾选左侧 Semantic Scholar 数据源。没有 Key 也可使用 OpenAlex（较慢/易限流）、arXiv、Crossref、DOAJ，以及被引聚合的 S2/OpenCitations（S2 匿名可能 429）。`config.json` 里含 Key，不要随包分发或提交 git。

![设置对话框](docs/screenshots/04_settings.png)

> 截图中的 `config.json` 是通用相对显示；实际运行时 `配置文件：` 后面显示当前机器/便携目录下的实时路径（源码运行是 `LitFinder\config.json`，解压后是 exe 同目录），不是写死的本机路径。

---

## Zotero 一键导入

参考并复用 Zotero 浏览器网页插件的本机协议（`127.0.0.1:23119`）：

- 用 `POST /connector/saveItems`（请求头 `X-Zotero-Connector-API-Version: 3`，请求体 `{"items": [...], "sessionID": "..."}`）写入条目；
- 再对同一个 sessionID 调用 `POST /connector/updateSession`（`{"sessionID": "...", "target": "C12/ L1"}`）把新条目移动到用户选择的目标分类/文库。

使用步骤：

1. 打开 Zotero 桌面端（Zotero 7）。LitFinder 每 10 秒自动检测一次连接状态。
2. 在 LitFinder 点某篇「导入 Zotero」或右上角「全部导入 Zotero」（只导入尚未导入的，避免重复）。
3. 在弹出的「选择 Zotero 导入目录」中选择：
   - **当前目录：<名称>** —— 即 Zotero 左侧面板中**当前选中的分类（或文件夹）**（不是电脑文件夹）；对话框中有同样说明。
   - **其他目录** —— 在下方按层级缩进的列表里**手动点击**任一分类/子分类/我的文库；选完点「导入」。
4. 导入成功后，Zotero 会定位到你选的目录；LitFinder 提示「已导入 N 条到 Zotero → <目标>」，按钮变「已导入 ✓」；全部导完会变「已全部导入 ✓」。
5. 如需新分类，请先在 Zotero 左侧创建并选中它，再回到对话框选「当前目录」；或直接在列表里选已有目录。

其他要点：

- 字段映射：期刊论文 `journalArticle`；预印本 `preprint`（`repository=arXiv`、`archiveID=arXiv:xxxx`）；会议论文 `conferencePaper`。包含 title / creators / abstractNote / date / DOI / url / volume / issue / pages / ISSN / extra（来源记录 + v1.12 的 `arXiv: xxxx` 行）。**v1.12：有 arXiv ID 的条目（含已发表期刊文章）Zotero `url` 字段使用 `https://arxiv.org/abs/<id>`**，正式 DOI 仍保留在 DOI 字段——这是为了 Zotero 自带「查找可用 PDF」的 URL resolver 能拿到 arXiv PDF（当前 Zotero 不读 arXiv ID/Extra）。已导入的旧条目要重新导入（或手动把 URL 改成 arXiv abs）才会生效；RIS 的 UR 也同步为 arXiv URL。
- 若 Zotero 未运行或失败：弹出提示并可**一键复制 RIS 引用**，再到 Zotero 里「文件 → 导入」。
- 全部导入按每 50 条分块（每块都带同一个选定 target）。
- 如果切换目标失败但在错误前已写入原目录，提示会明确说明“条目可能仍在当前目录，请在 Zotero 中确认”。

![选择 Zotero 导入目录](docs/screenshots/11_zotero_target_dialog.png)

> 上图使用虚构的示例目录名与示例条数；实际显示你本机 Zotero 的文库/分类（不会随安装包分发）。

---

## 打包成便携 exe / 证书（v1.12.0 已实际构建）

```bat
python -m pip install -r requirements-build.txt
build_exe.bat            :: 默认 onedir：dist\LitFinder\LitFinder.exe → 另压缩 dist\LitFinder-portable.zip
build_exe.bat --onefile  :: 单文件：dist\LitFinder.exe（首次启动需自解压）
```

- 入口：`litfinder_launcher.py`；图标：`assets/litfinder.ico`；已排除大量未使用的 Qt 模块。
- **无需安装**：解压 `dist\LitFinder-portable.zip` 的整个文件夹后直接运行 `LitFinder.exe`（不要只拖走 exe；onedir 依赖的 `python310.dll`、`PySide6/` 等与 exe 同目录，PyInstaller 5.5 没有 `_internal` 目录）。配置和上次搜索词写入 exe 目录的 `config.json`。本机已创建/信任自签证书并签名该 exe（`Get-AuthenticodeSignature` Valid），优先用签名 exe；`run.bat` 不可签名，仍可能有提示。
- **构建踩坑**：PyInstaller 5.5 不会自动带 `charset_normalizer 3.3.0` 的 `md__mypyc.cp310-win_amd64.pyd`，exe 启动会 `ModuleNotFoundError`；`build_exe.bat` 已加 `--collect-all charset_normalizer`，重建后签名 exe 冒烟通过。
- **签名**：`build_exe.bat` 会自动检测证书——设置 `LITFINDER_SIGN_THUMBPRINT`（当前用户证书库）或 `LITFINDER_SIGN_PFX`+`LITFINDER_SIGN_PFX_PASSWORD`（PFX）；若存在 `tools\local-signing-thumbprint.txt`（本机自签脚本写）也会自动使用。没有证书就跳过并警告。详细说明、自签脚本与 CA 证书步骤见 **[docs/SIGNING.md](docs/SIGNING.md)**。
- 也可用 Nuitka：`python -m nuitka --standalone --windows-console-mode=disable --enable-plugin=pyside6 --output-dir=build_nuitka litfinder_launcher.py`（Nuitka 没有接入本仓库的签名脚本）。

---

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

覆盖（67 个单元测试）：多词 AND/OR 解析与本地匹配、中英混用翻译、未识别词列表、中文 OR/AND 和中文标点保留、v1.8 未知词查询模板/填词（位置与运算符保留）、摘要重建、DOI 规范化、arXiv DataCite DOI 与正式 DOI 区分/合并优先级/正式链接选择、SciEngine 坏链修复/短码与 DOI 大小写校验/Crossref 解析/合并保留 `landing_url`/`preferred_article_url` 优先修复链接、OpenAlex 摘要补充池限额与交替插入/单关键词判定、pipeline 把 sort 传给来源（FakeSource）与 OpenAlex 源端 sort 参数/排序模式不触发摘要补充池（mock）、translate_terms to=en mock 成功顺序/500 失败/空输入不请求、**v1.11 DOI 补全（OpenAlex 批量作者/单位/日期/来源并集、无 DOI/arXiv DOI/已有单位不请求、OpenAlex 429→Crossref 兜底、OpenAlex 有响应不再慢查 Crossref）**、**v1.11.1 arXiv HTML 作者块补单位（不读PDF）、姓名顺序互换（Li Guan-Qiang↔Guan-Qiang Li）并集不重复**、**v1.12 Zotero arXiv URL/Extra 行/RIS UR（正式 DOI 保留、前缀 ID 正常）**、**v1.9 作者并集（全名 vs 缩写、单位并集去重、匿名→具名保留单位、作者数不一致时姓名匹配）**、**v1.9 LaTeX 轻量渲染（上下标/希腊字母/frac/sqrt/ensuremath/ifmmode/HTML 转义/高亮不破标签）**、**v1.10 config 新字段默认/便携迁移（旧 APPDATA 配置复制且保留旧文件）、缩放数值 roundtrip**、作者拆分、匿名作者恢复与合并、arXiv 查询构造、跨源去重/排序、高级条件匹配、被引 ID 解析、Zotero 映射、RIS、配置读写（含 default_expanded）、字体角色表/QSS 无 font-size、高亮 HTML 的安全转义、翻译长文分块/响应解析/mock 网络成功与失败。

已做的真实网络验证：五源检索、混用/AND/OR 查询（含中文「或」）、年份/高级筛选、跨源去重/排序、三源被引自动聚合、OpenAlex 全量分页（296/296）、OpenCitations+Crossref 元数据补齐、三源全量合并实测（OpenAlex 296 + Semantic Scholar 236 + OpenCitations 231 → 去重 312 条，0 重复键，日期降序）、GUI 离屏/真实 Windows 渲染、浮动窗口拖动、Zotero 真实目录选择与空 session 目标切换（未写入测试条目）。

v1.3 额外验收：词内高亮（结果窗口 38 条命中、`biophysical` 摘要命中自动展开；被引窗口 54 行中 `optical` 得 25 条命中、未渲染第 154 条自动加载）、三元素同 y 同一行、长第一单位 155 字符折叠→点单位单独展开（整卡仍未展开）→再收、点标题/期刊/日期不展开、Ctrl+滚轮 100%→110% 真实 WheelEvent 生效、140% 下 1400×900 与 1000×600 主窗口、设置/关于/目录选择对话框自动长高不裁切、80% 正常、停靠/浮动按钮与拖动。

v1.3.1 验收：仅用 arXiv+Crossref+DOAJ（故意不选 OpenAlex）真实检索 `gray-molasses nanophotonic` → 目标 `venue=PRX Quantum, url=https://arxiv.org/abs/2605.13387, pdf=arXiv`，但合并后 `doi=10.1103/5l6x-4377`，`preferred_article_url=https://doi.org/10.1103/5l6x-4377`。卡片按钮实测：原文点击 URL=DOI、额外 arXiv 按钮=abs/2605.13387；只有 arXiv DOI（10.48550/…）的卡片仅 1 个「原文」且回退到 arXiv；有正式 DOI 的普通卡片「原文」=doi.org。

v1.4 验收：glyph runs 中文→Microsoft YaHei UI、英文/数字→Times New Roman；`set_scale` 从 ~2200ms 降到 26–63ms（1400×900、20 张展开卡）；连续 17 次 resize 总 175ms（首下 174ms，其余约 6–10ms），100ms 后布局恢复且 panel 从旧 984 变最终 792；标题 setSelection+Ctrl+C 剪贴板一致；第一单位拖动只选中文字不展开、单击才展开；点翻译 0.64 秒返回标题“光学镊子的最新进展”与 239 字中文摘要，收起/再展开走缓存；翻译在 1.1/1.0 缩放下字号同步（译文标题 14→15px）；140% 设置/关于/目录对话框 hfw 自适配仍正常（636/699/585 高）。

v1.6 验收：`10.3724/j.issn.1000-3045.2026z104098` DOI 解析→200 但 SciEngine `/doi/` 通用路径解析不到文章；Crossref 返回 `short-container-title=BCAS_CH`、resource 保留 `…2026Z104098`，代码得到 `https://www.sciengine.com/BCAS_CH/doi/10.3724/j.issn.1000-3045.2026Z104098`（搜索索引确认页面标题“海洋重力仪：CHZ-Ⅱ / Marine Gravimeter”）。真实 `gravimeter` limit50 检索：OpenAlex 50标题 → 38标题+12摘要-only；合并 177→182 条、摘要-only 27→39；Marine Gravimeter 记录 `landing_url` 正确且 `preferred_article_url` 取它，DOI 仍作 fallback。

v1.7 验收：真实 `gravimeter`（4 源，limit=20）relevance 76 / latest 75 / cited 76 条；latest 日期降序=True、cited 被引降序=True；latest 前20 与旧 relevance 前20 重叠 0、cited 重叠 2（不是旧快照本地重排）；GUI 切换排序后自动启动新 job（gen 1→2），outcome.options.sort=latest，top 标题全部换新。源端实测：OpenAlex latest 2026 年/被引 top 5733，Crossref latest 2026-12-24/被引 top 396，arXiv submittedDate 最新 2026-12-18，DOAJ created_date 最新 2026-11。

v1.8 验收：真实微软端点 `to=en` 批量翻译 5 个中文词 0.52s（`奇异词→Strange words`）；GUI 输入 `冷原子 奇异词` 后台翻译后弹出「已自动翻译未识别的中文词」，预填 `cold atoms Strange words`，按此检索后 `_job` 已启动且翻译任务清空。模拟微软失败时仍弹「有未识别的中文词」，说明中显示失败原因，预填 `cold atoms`。已知中文 `冷原子` 不调用 `translate_terms`（计数 0）。模板单测覆盖 `冷原子、未知词` → `cold atoms、 unknown word`、`未知词 或 神秘词` → `unknown word OR mystery word`。54 tests OK；原始对话/搜索未冻结（后台线程）。

v1.9 验收：banner × 点击后 `notice_bar.isVisible()=False`；1400×900→1000×600（滚动在顶部第4条、offset37）重排后仍第4条 offset37（scroll 1055→1193）；LaTeX 卡片 `${}^{171}\mathrm{Yb}$`→`<sup>171</sup>Yb`，`T^{-3}`→`T<sup>-3</sup>`，`\alpha+\beta`/`\mathrm`/`frac`/`sqrt`/`ensuremath` 正常、无 `$`/无 `\\mathrm`；Ctrl+F 对 `Yb` 高亮 1 次且 `<sup>171</sup>` 仍在；收起翻译首 tick 高度 476→376（不再有 476 旧高度帧）、收起卡片 247→104 立即到位。并集合并实测：Fault-Tolerant… 6 作者 26 个单位（OpenAlex+Crossref 并集），Matteo Bergonzoni 保留全名。

v1.10 验收：默认 `sort_combo.currentIndex()==1` 且文本“最新优先”；SettingsDialog 有 remember 复选框且 values() 返回该字段；首次 show 自动调用 `_start_search()`，输入框得到上次词 `cold atoms`；关闭 remember 或 last_search_query 为空时不调用、不填输入框；`_remember_last_search("gravimeter")` 写入临时 config 的 last_search_query，关闭后不再覆盖。config 迁移单测用临时 APPDATA+临时 app_root：旧 key 迁移到 portable config，旧文件仍在。签名脚本用编译的无签名 exe 实测：签名前 NotSigned，签名后 SignerCertificate 为临时自签 CN、SignatureType=Authenticode、指纹匹配，随后删除临时证书/exe。PowerShell 脚本语法解析 0 错误；build_exe.bat 含自动签名/便携 zip 分支（本轮未实际构建 exe）。

v1.11 验收：`computing, neutral atoms`、4源50条、最新排序重搜：56条结果不变；目标第4条，来源 OpenAlex+DOAJ，11作者11单位，date 2026-12-17，总耗时 8.66s（之前仅 DOAJ 时第7条、0单位、date 2026-12）；补全模块测过 OpenAlex 批量0.91s找29条补28条、Crossref兜底对剩1条3.63s仍无结果→改成只在 OpenAlex 完全失败/无返回时兜底。GUI探针：缩放1.2 footer 120%、set_scale(1.3) footer 130%并写 config、重启恢复1.3；滚轮事件发送给 sort/limit index 不变、信号0；提示有AND/OR规则且无gravimeter；顶部/欢迎/关于覆盖文案消失且数据源 button tooltip 仍在；高级 placeholder palette #aeb9c9（全局 #98a2b3）。64 tests OK；compile OK。

v1.11.1 验收：`quantum computing, neutral atoms`、4源50条、最新排序：55条结果，目标第1条（`10.1103/ldqg-xtyn`, arXiv 2612.40177），作者从6（含重复）→**5**、5作者全部有 arXiv HTML 中的 Shaanxi University of Science and Technology 单位，来源 OpenAlex·arXiv，elapsed 9.66s。arXiv HTML 解析 fixture 得5作者/同单位；fake session 验证 HTML fallback 用 arxiv_id URL、不调用Crossref、不新增作者、不重复；姓名 `Li Guan-Qiang`/`Guan-Qiang Li` 兼容为真。未读PDF（已删下载的 scratch PDF）。66 tests OK；compile OK。

v1.12 验收：Zotero 映射对带 `arxiv_id="arXiv:2612.40177"` 的 journalArticle 输出 `DOI=10.1103/ldqg-xtyn`、`url=https://arxiv.org/abs/2612.40177`、extra 有独立行 `arXiv: 2612.40177`，RIS 的 UR 同 arXiv URL；确认本机 Zotero 10.0.11 attachments.js 的 getFileResolvers 只有 doi/url/oa(by DOI)/pmcid/custom、搜索无 arxiv/ArchiveID 字样，且 arXiv abs 页面 citation_pdf_url= arXiv pdf。实际打包：自签证书 CurrentUser 信任→build_exe.bat→Authenticode Status Valid→charset_normalizer 收集后签名 exe 冒烟窗口标题正常、可响应关闭。67 tests OK、compile OK；Android handoff 同步 v1.12.0。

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
- 拖动改变窗口大小时，卡片区会等到停手约 100ms 后一次性重排；这是用“稍后刷新一次”换拖动流畅，不是卡死。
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
