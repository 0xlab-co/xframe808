# xFRAME808 3.7.0 的 macOS 安裝與發行

## 給使用者

這次提供的 **signed.dmg** 已簽署，未公證。開啟映像檔，把 xFRAME808 拖到旁邊的 Applications 捷徑，退出映像檔，再從「應用程式」啟動。若 macOS 攔截，請先按照[安裝說明](internal-install.md)確認來源與檔案。另行製作的正式 PKG 可供管理員集中部署。

首次開啟時，macOS 可能詢問是否要開啟下載的 App。若提示無法驗證開發者或檔案已損毀，請停止並向發行人確認版本與簽署狀態。檔名含 `-local` 的映像檔僅供建置端測試。請勿關閉 Gatekeeper 或移除隔離屬性。[Apple 的安全開啟說明](https://support.apple.com/zh-tw/102445)介紹了各種提示。

## 給開發者

使用 macOS 13 以上的 Apple Silicon Mac、原生 arm64 Python 3.12 和 Xcode 命令列工具。正式送件另需已選取的完整 Xcode、網路及發行團隊授權。在專案根目錄執行以下指令。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt 'pyinstaller>=6.22,<7'
python -m unittest discover -s tests -p test_packaging.py
bash scripts/build_mac.sh local
```

可用 `PYTHON` 指定另一個 3.12 直譯器。省略模式仍會使用 `local`，即使電腦已設定發行憑證也不會送件。本機版使用臨時簽章，產生 `dist/local/xFRAME808.app` 和 `dist/local/xFRAME808-3.7.0-arm64-local.dmg`。重建前請先移走舊的測試 App，舊的同名測試 DMG 會在新檔驗證後更新。

打包程式會收錄整個 `assets` 目錄與 imageio-ffmpeg 的執行檔。請確認 `assets/xframe.icns`、Rubik 字型與授權齊全，且目錄不含私人檔案。腳本會檢查 App 和 FFmpeg 的 arm64 架構及程式碼簽章、執行內附 FFmpeg 的版本指令，並驗證磁碟映像檔的完整性。

## 簽署 DMG（不送公證）

先備妥可用的 Developer ID Application 憑證及私鑰。將範例名稱換成鑰匙圈裡的完整身分。

```bash
export MAC_APP_IDENTITY='Developer ID Application: Example Co (ABCDEFGHIJ)'
bash scripts/build_mac.sh signed-dmg
```

輸出為 `dist/internal/xFRAME808-3.7.0-macOS-arm64-signed.dmg`。此模式會連線取得 Apple 安全時間戳記，簽署 App、FFmpeg 和 DMG，並驗證簽章與映像檔。即使已設定公證資料，也不會送交公證。Gatekeeper 仍可能回報 `Unnotarized Developer ID`。重建前需先移走同名的舊檔。

## 正式簽署及公證

僅由獲授權的發行人執行。正式模式會使用開發者憑證、連線至時間戳記服務，並**把完整安裝包送交 Apple**。不會自動發布到 GitHub。

1. 在建置機的鑰匙圈備妥 [Developer ID Application 憑證與私鑰](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/)。PKG 另需同團隊的 Developer ID Installer 憑證與私鑰。
2. 依 [Apple 送件流程](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)預先設定 `notarytool` 的鑰匙圈設定檔。以下僅使用設定檔名稱。請勿將密碼、私鑰或憑證檔寫入專案。
3. 以團隊的完整憑證名稱、十碼 Team ID 及現有設定檔名稱替換下方範例。依需求選擇 DMG 或 PKG，各格式分別送件。

```bash
export MAC_APP_IDENTITY='Developer ID Application: Example Co (ABCDEFGHIJ)'
export MAC_NOTARY_PROFILE='xframe-notary'
bash scripts/build_mac.sh release-dmg
```

要製作 PKG，沿用上述兩項環境變數，另設定安裝程式憑證。

```bash
export MAC_INSTALLER_IDENTITY='Developer ID Installer: Example Co (ABCDEFGHIJ)'
bash scripts/build_mac.sh release-pkg
```

[PyInstaller](https://pyinstaller.org/en/stable/feature-notes.html#macos-binary-code-signing) 使用指定的身分簽署內嵌程式碼。腳本會檢查 App 與 FFmpeg 的簽署者、Hardened Runtime 及安全時間戳記，並檢查容器簽章。依 [Apple 封裝指引](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution)，只提交最外層的 DMG 或 PKG。

腳本要求公證結果為 `Accepted`，再將公證票證附加至安裝包、驗證票證及封裝，並交由 Gatekeeper 評估 App 與安裝包。全部通過才會建立 `dist/release/xFRAME808-3.7.0-arm64.dmg` 或 `dist/release/xFRAME808-3.7.0-arm64.pkg`。缺少憑證、送件遭拒或任何檢查失敗時，流程會中止。已有的同名正式包會保留，重建前須先移走。若 Apple 回傳拒絕結果，可用回應中的送件 ID 查詢原因。

```bash
xcrun notarytool log '送件 ID' --keychain-profile "$MAC_NOTARY_PROFILE"
```

交付前請在另一台 Apple Silicon Mac 以一般下載方式取得正式包，測試初次安裝、覆蓋升級、圖片套框及含音軌的影片輸出，確認不用另外安裝 Python 或 FFmpeg。

## 只檢查 PKG 內容

有本機測試 App 時，以下命令會建立無簽章的測試 PKG，並列出內容供資訊人員核對。此步驟不會安裝或傳送檔案，也不會取得 Gatekeeper 信任。請勿將這份測試包當成正式版本發給同事。

```sh
productbuild --component dist/local/xFRAME808.app /Applications dist/local/xFRAME808-3.7.0-arm64-unsigned.pkg
pkgutil --payload-files dist/local/xFRAME808-3.7.0-arm64-unsigned.pkg
```
