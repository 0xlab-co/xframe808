# xFRAME808 3.5.0 公司內部安裝說明

請從公司指定來源取得其中一份檔案。程式已附圖片和影片處理工具，兩個平台都不必另裝 Python、FFmpeg 或 Wine。

| 電腦 | 選擇的檔案 |
| --- | --- |
| Apple 晶片 Mac，macOS 13 以上 | `xFRAME808-3.5.0-macOS-arm64-signed.dmg` |
| Windows 10 1809 以上或 Windows 11，x64 | `xFRAME808-3.5.0-Windows-x64-Setup.exe` |
| 同上，想直接從資料夾使用 | `xFRAME808-3.5.0-Windows-x64-Portable.zip` |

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

## 加入文字

1. 在「素材」選擇輸出比例、商品圖片或影片。想在白底商品上直接加字時，可以略過前景和後景。
2. 切到「文字」，直接輸入第一段，按 Enter 換行。按「新增」可將標題、折扣、日期分成獨立圖層。用上方選單或點預覽中的文字切換圖層。垃圾桶只刪除目前這段。
3. 選字型和字重，設定字級及顏色。靠左、置中、靠右會調整同一段中的多行文字。在預覽上拖曳文字，或輸入以左上角為原點的 X、Y 像素位置。切換比例後會保留文字設定，請重新確認位置和換行。
4. 選擇輸出資料夾再按「開始套框」。整批商品共用文字，影片的每一幀都會顯示。文字會在前景上方，選取框不會匯出。文字內容只在本次開啟期間保留。

### 字型選擇

- **Noto Sans TC** 內附繁體中文字型，支援九個字重，不用連網或另行安裝。[字型來源與授權](https://github.com/google/fonts/tree/3be1884c48c3e45b52ecc725676a08f87776373e/ofl/notosanstc)
- **jf 金萱、jf 金萱那提、激燃體** 讀取電腦已安裝的字型，各自顯示可用的字重與樣式。金萱與金萱那提為不同字型。若顯示「未安裝」，可在取得授權後安裝並重開程式，或從字型選單選「載入字型檔…」，選擇有授權的 TTF、OTF 或 TTC，在本次工作階段使用。
- 本機字型檔不會上傳或放入輸出檔。成品中的文字已轉成像素，收件人觀看圖片與影片不需要裝字型。依 [justfont 通用授權](https://store.justfont.com/universal-contract)，將字型檔內嵌到 App 須另外取得嵌入式授權。

### 春日香氛祭範例

標題分兩行，使用 jf 金萱那提粗體 76 px。「全系列任選」使用 Noto Sans TC 中黑 39 px。「85」和「折」各為獨立圖層，使用激燃體超粗斜體 132 px 和 60 px，可分別調整大小與位置。若沒有這些本機字型，可以使用內附的 Noto Sans TC 粗體或超粗體。

## 核對下載檔案

請向發行人確認 `SHA256SUMS.txt` 內的正確數值。Mac 可在「終端機」輸入 `shasum -a 256 ` 後拖入檔案，Windows 可在 PowerShell 輸入 `Get-FileHash -Algorithm SHA256 ` 後拖入檔案。按 Return 或 Enter 後比對完整雜湊值，英文字母大小寫可忽略。若有差異，請停止安裝。
