# Windows 信任提示、代码签名与便携分发

这份说明针对两种不同的问题。先确认你看到的是哪一种：

| 你看到的提示 | 原因 | 处理 |
|---|---|---|
| “打开文件 - 安全警告：此文件来自其他计算机…” / “发布者：未知发布者” | 文件带 **Mark-of-the-Web**（Zone.Identifier），运行 `run.bat` 或 exe 时会出现 | 用下面的 `unblock_files.ps1` 或文件属性→«解除锁定» |
| 蓝色全屏“Windows 已保护你的电脑 / 未知发布者” | **SmartScreen**：exe 未做 Authenticode 签名，或签名证书尚无声誉 | 自己可信的构建可点「更多信息→仍要运行」；要分发给别人不弹，用 CA 代码签名证书 |
| 蓝色“你要允许此应用对你的设备进行更改吗？”（UAC 盾牌） | 程序清单要求管理员权限；或你把它放在了受保护位置 | LitFinder 的 PyInstaller 清单默认 `asInvoker`，正常运行不需要管理员；**不要关闭 UAC** |
| 浏览器/HTTPS 的“证书错误” | 网络 TLS，与 Windows 运行信任无关 | 与本文件无关 |

> **结论先说**：公开分发让陌生电脑默认不弹未知发布者，靠自签名证书做不到，必须用受信任 **CA 签发的 Authenticode 代码签名证书**（或微软信任的其他签名/商店渠道）。本仓库**不包含**也不伪造受信任证书；下面的脚本用于接你自己的证书，以及仅本机使用的自签名流程。

## 1. 只是下载后每次运行被问（Mark-of-the-Web）

Windows 会把从浏览器/聊天下载的压缩包标记为“来自网络”；解压出来的 `run.bat` / exe 也继承这个标记。在文件夹里运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\unblock_files.ps1 -Path .
```

或在解压前：右键下载的 zip → 属性 → 勾选「解除锁定」→ 确定 → 再解压。
也可以对单个文件：`Unblock-File -LiteralPath .\run.bat`。
这 **不是** 关闭 Defender / SmartScreen，也不会改动文件签名；它只删除 Zone.Identifier 流。仅对自己确认可信的文件这样做。

`run.bat` 是 .bat 文本脚本，Windows 不能给它做 Authenticode 签名；要消除源码运行的“未知发布者”，要么解封/解除 MOTW，要么使用签名后的 exe。

## 2. 仅自己这台电脑：自签名证书

管理员权限不需要（只改当前 Windows 用户）。运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\create_local_code_signing_cert.ps1
```

它会：

1. 在 `Cert:\CurrentUser\My` 创建自签名 Code Signing 证书（RSA 3072 / SHA-256，默认 3 年）；
2. 把公钥 `.cer` 导入当前用户的 `Root` 和 `TrustedPublisher` 信任库；
3. 把证书指纹写到 `tools\local-signing-thumbprint.txt`。

随后 `build_exe.bat` 会自动读取该指纹并调用 `tools\sign_executable.ps1` 给 exe 签名。
也可以手动签：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sign_executable.ps1 -ExePath dist\LitFinder\LitFinder.exe
Get-AuthenticodeSignature dist\LitFinder\LitFinder.exe | Format-List Status,StatusMessage,SignerCertificate
```

**限制与风险：**

- 自签名只在**导入了这张 .cer 的当前用户/电脑**上被信任。把 build 发给别人的电脑，他们仍会看到未知发布者/被拦截；即使把 `.cer` 发给对方，也需要对方手动信任，**不能作为公开分发的开箱即用方案**。
- 任何自签证书都能取相同的 Subject 名字，所以不要仅凭“发布者名字像 LitFinder”就信任陌生来源；只用自己的构建。
- 自签证书要保护私钥；过期/删掉证书后签名会失效。卸载时请从 `CurrentUser\My`、`Root`、`TrustedPublisher` 删除对应证书。

## 3. 正式公开分发：CA 代码签名证书

需要从受公开信任的 CA 购买/申请 **代码签名证书**（Authenticode / Code Signing，常见为 OV 或 EV；申请需真实身份验证）。开源项目可尝试申请 SignPath Foundation 等面向 OSS 的免费签名服务（需要审核，不保证批准）。微软 Azure Trusted Signing 等也可用，具体以服务商要求为准。

拿到证书后可任选：

**方式 A — PFX 文件**（不导入证书库，临时加载）：

```powershell
$env:LITFINDER_SIGN_PFX = "<你的证书目录>\litfinder-codesign.pfx"
$env:LITFINDER_SIGN_PFX_PASSWORD = "你的PFX密码"
build_exe.bat
```

**方式 B — 先导入当前用户证书库**（`Cert:\CurrentUser\My`，带私钥），再设置指纹：

```powershell
$env:LITFINDER_SIGN_THUMBPRINT = "证件的40位十六进制Thumbprint"
build_exe.bat
```

`tools\sign_executable.ps1` 会用 `Set-AuthenticodeSignature` 以 **SHA-256 + RFC3161 时间戳**签名，并调用 `Get-AuthenticodeSignature` 打印 `Status/SignerCertificate`。有 CA 证书且证书链可信时，正常输出应为：

```powershell
Status  : Valid
SignerCertificate.Subject : CN=你的公司/个人名称
```

**请注意：**

- 购买/申请证书需要你本人/你单位完成，这个项目无法代替你向 CA 申请，也不能凭空生成受公开信任的证书。
- **时间戳很重要**：签名后要给 exe 加可信时间戳（脚本默认 `http://timestamp.digicert.com`；网络不通会自动无时间戳重试并给出警告），否则证书到期后旧签名会失效。
- 新证书刚签的 exe 可能仍被 SmartScreen 拦截一段“积累声誉”的时间；EV 证书通常声誉更快，但这条不是永久保证。只有签名匹配 + 证书受信任 + 有足够 SmartScreen 声誉，陌生电脑才会默认不弹。
- 不要把证书私钥/PFX 密码提交到 git、放在共享目录或压进发布包。
- 不要通过关闭系统 SmartScreen、降低 Defender 策略来“解决”分发警告。

## 4. 便携包（无需安装）

`build_exe.bat` 默认产出一个 **onedir 便携目录**，并压成 `dist\LitFinder-portable.zip`：

```text
dist\LitFinder\LitFinder.exe      ← 双击运行；不需要安装，不需要管理员
dist\LitFinder\*.dll / PySide6\ …  ← 必须保留同目录（PyInstaller 5.5 的 onedir 依赖直接散在 exe 旁，没有 _internal）
dist\LitFinder\config.json        ← 首次保存设置/搜索后自动生成，和 exe 同目录
dist\LitFinder\README.md / SIGNING.md / LICENSE
```

- 解压**整个文件夹**后运行 `LitFinder.exe`；不要只把 exe 单独拖出来（onedir 依赖同目录的 DLL/`PySide6/` 等）。
- 便携 config 位置：**exe 同目录的 `config.json`**。源码运行时是 `LitFinder\config.json`；环境变量 `LITFINDER_CONFIG_DIR` 仍可覆盖。
- 升级/换电脑：把整个文件夹和 `config.json` 一起复制即可（config 含你的 API Key，不要公开分享或提交 git）。
- 如果 exe 放在只读目录（例如 `C:\Program Files\`），保存设置会失败；请放在有写权限的目录，如桌面/文档/U 盘，或自建的可写目录。
- 不要把自己的 `config.json` 打进发给别人的 zip；构建脚本不会主动包含它。

如果推送 exe 前证书由 CA 签发、时间戳可用，再按前面步骤验证签名。若不想签名，也能运行，但接收者的 Windows 很可能会显示上述 SmartScreen/未知发布者提示——这是操作系统设计，不是程序 bug。

## 5. 本机构建的自签状态（不随发布分发）

- `tools\create_local_code_signing_cert.ps1` 只在本机创建并信任自签证书（Subject `CN=LitFinder Local Code Signing`，导入 **CurrentUser\My / Root / TrustedPublisher**，无管理员）。私钥留在系统证书库，不随源码或 zip 分发；仓库与发布包不包含本地生成的 `.cer` 与 thumbprint 文件。
- 本机构建的 `LitFinder.exe` 由该证书签名时，在本机 `Get-AuthenticodeSignature` 显示 **Valid**；这**不代表**其他电脑或下载者会信任它。公开分发仍需 CA 签发的代码签名证书。
- 本机测试请用**签名后的 exe**（解压 zip 或直接 `dist\LitFinder\LitFinder.exe`），不要用 `run.bat` 作为分发入口——批处理不能 Authenticode 签名，Windows 仍可能对 .bat 问信任。
- 若 exe 报 `No module named charset_normalizer.md__mypyc`：PyInstaller 5.5 的收集缺陷；`build_exe.bat` 已加 `--collect-all charset_normalizer`。重建即可。
