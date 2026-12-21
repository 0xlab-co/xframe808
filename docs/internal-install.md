# xFRAME808 3.4.0 公司內部安裝說明

請從公司指定來源取得其中一份檔案。程式已附圖片和影片處理工具，兩個平台都不必另裝 Python、FFmpeg 或 Wine。

| 電腦 | 選擇的檔案 |
| --- | --- |
| Apple 晶片 Mac，macOS 13 以上 | `xFRAME808-3.4.0-macOS-arm64-signed.dmg` |
| Windows 10 1809 以上或 Windows 11，x64 | `xFRAME808-3.4.0-Windows-x64-Setup.exe` |
| 同上，想直接從資料夾使用 | `xFRAME808-3.4.0-Windows-x64-Portable.zip` |

## Mac

1. 關閉舊版，打開 DMG。將 xFRAME808 拖到旁邊的 Applications 捷徑。
2. 退出磁碟映像檔，再從 Finder 的「應用程式」開啟 xFRAME808。
3. 若系統說無法驗證，先核對公司來源、版本與檔案。這份 DMG 和 App 已用 Developer ID 簽署，未經 Apple 公證，系統可能在開啟映像檔或 App 時攔截。
4. 確認檔案可信且公司政策允許後，在嘗試開啟後前往「系統設定」→「隱私權與安全性」，找到對應的檔案，按「強制打開」並確認。若沒有此選項，請聯絡公司資訊人員。[Apple 官方說明](https://support.apple.com/zh-tw/102445)

若提示軟體將損害電腦、含惡意程式或已損毀，請停止安裝並回報。請保持系統安全檢查開啟。

## Windows

**安裝版**　先關閉舊版，再執行 Setup。依照繁中精靈操作，可選擇建立桌面捷徑。安裝只影響目前帳號，可從開始功能表開啟「xFRAME808 內部版」。更新時先關閉程式再執行新版 Setup。若電腦另有舊版 xFRAME808，舊版仍會保留。

**免安裝版**　對 ZIP 按右鍵選「解壓縮全部」，從解壓後的 xFRAME808 資料夾執行 `xFRAME808.exe`。請保留同層的 `_internal` 資料夾。更新時請解壓到新的資料夾。

兩個版本均未使用 Windows 程式碼簽章。若 [Microsoft Defender SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) 或公司政策阻擋執行，請聯絡公司資訊人員確認檔案，不要關閉防護。

## 第一次套框

選比例 → 選「商品來源」→ 加入「前景套框」或「後景底圖」→ 檢查預覽 → 指定「輸出資料夾」→ 按「開始套框」。建議將成品和原圖存到不同資料夾。

## 核對下載檔案

請向發行人確認 `SHA256SUMS.txt` 內的正確數值。Mac 可在「終端機」輸入 `shasum -a 256 ` 後拖入檔案，Windows 可在 PowerShell 輸入 `Get-FileHash -Algorithm SHA256 ` 後拖入檔案。按 Return 或 Enter 後比對完整雜湊值，英文字母大小寫可忽略。若有差異，請停止安裝。
