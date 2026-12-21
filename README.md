# xFRAME808 3.5.0

桌面商品套框工具。可選單一圖片、影片或資料夾，加入文字、前景套框與後景底圖，再將成品存到指定位置。此版本從 v3.4.0 延伸，供公司內部測試。請依實際交付檔案確認簽章和公證狀態。

## 安裝

- Apple 晶片的 Mac 需 macOS 13 或更新版本。內部版 DMG 已用 Developer ID 簽署，未經 Apple 公證，首次開啟可能被擋下。詳見 [Mac 安裝與發行](docs/macos.md)。
- Windows 10 1809 以上或 Windows 11 x64 可選繁中安裝版或免安裝版。安裝版只在目前帳號建立「xFRAME808 內部版」。免安裝版請解壓整個資料夾。兩者皆未加上 Windows 程式碼簽章。
- 詳見[內部版安裝說明](docs/internal-install.md)。本次在 Apple 晶片 Mac 和 Wine 的 Windows 相容環境驗證，尚未在 Windows 實機驗收。

## 第一次套框

1. 選擇輸出比例。正方形 `1:1` 為 1080 × 1080，直式 `9:16` 為 1080 × 1920，橫式 `16:9` 為 1920 × 1080，`3:4` 為 1080 × 1440。
2. 點「商品來源」或右上角黃色「＋」選擇一個檔案或資料夾。也可按 ⌘O 或 Ctrl+O。支援 PNG、JPG、JPEG、WebP、MP4、MOV、M4V 與 WebM。資料夾只讀取第一層。
3. 點「前景套框」或「後景底圖」選擇靜圖，或切到「文字」輸入文案。這三項至少要有一項。比例不合會開啟裁切視窗，拖曳四角調整後按「套用裁切」。點已選的圖層可更換、重裁或移除。
4. 點縮圖或用左右鍵切換商品。影片預覽顯示首幀。展開所需的微調區，可調整水平、垂直位置各 ±300 px 及縮放 50% 至 150%。前後景設定全批共用，商品位置逐檔保留。按「套用全部」可複製到整批商品。
5. 選「輸出資料夾」再按「開始套框」。處理時可取消，已完成的檔案會保留。完成後可以直接開啟輸出位置。

切換到不同輸出比例會清除商品及前後景微調。選擇新商品來源也會重設逐檔設定。建議來源與輸出使用不同資料夾，避免下次把成品當作素材再次套框。

## 加入文字

1. 在「素材」選擇輸出比例、商品圖片或影片。想在白底商品上直接加字時，可以略過前景和後景。
2. 切到「文字」，直接輸入第一段，按 Enter 換行。按「新增」可將標題、折扣、日期分成獨立圖層。用上方選單或點預覽中的文字切換圖層。垃圾桶只刪除目前這段。
3. 選字型和字重，設定字級及顏色。靠左、置中、靠右會調整同一段中的多行文字。在預覽上拖曳文字，或輸入以左上角為原點的 X、Y 像素位置。切換比例後會保留文字設定，請重新確認位置和換行。
4. 選擇輸出資料夾再按「開始套框」。整批商品共用文字，影片的每一幀都會顯示。文字會在前景上方，選取框不會匯出。文字內容只在本次開啟期間保留。

### 字型選擇

- **Noto Sans TC** 內附繁體中文字型，支援九個字重，不用連網或另行安裝。[字型來源與授權](https://github.com/google/fonts/tree/3be1884c48c3e45b52ecc725676a08f87776373e/ofl/notosanstc)
- **jf 金萱、jf 金萱那提、激燃體** 讀取電腦已安裝的字型，各自顯示可用的字重與樣式。金萱與金萱那提為不同字型。若顯示「未安裝」，可在取得授權後安裝並重開程式，或從字型選單選「載入字型檔…」，選擇有授權的 TTF、OTF 或 TTC，在本次工作階段使用。
- 本機字型檔不會上傳或放入輸出檔。成品中的文字已轉成像素，收件人觀看圖片與影片不需要裝字型。依 [justfont 通用授權](https://store.justfont.com/universal-contract)，將字型檔內嵌到 App 須另外取得嵌入式授權。

## 輸出與限制

- 圖片一律輸出 PNG。影片逐幀套框，沿用來源容器，優先保留第一條原音軌，若不相容則改用 AAC 或 Opus。影片只支援不透明素材。前景與後景僅支援靜圖。
- 檔名加上 `_套框`，若已有相同名稱就依序加上 `_2`、`_3`。不覆寫既有成品。
- 前景僅移除與邊緣相連的近白色，最後合成白底。商品安全區維持內建版位。裁切會依比例分別記錄，切換後可能需要另行裁切。
- 如果來源不存在或沒有支援的檔案，請重新選擇。若單張預覽失敗，先檢查該檔案。批次輸出碰到無法解碼的檔案會停止。

## 從原始碼執行

使用 Python 3.12 建立獨立環境。在 Windows 上使用 `.venv\Scripts\activate` 啟用環境。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python main.py
```

macOS 建置、簽署和公證請參考 [docs/macos.md](docs/macos.md)。在 Windows x64 的 PowerShell 內啟用上述環境並安裝 NSIS 3 Unicode 版。將 makensis 加入 PATH，或用 `--makensis` 指定完整路徑。從專案根目錄執行下列指令即可重建內部版。

```powershell
python -m pip install pyinstaller==6.22.3
.\scripts\build_win.bat
python scripts/build_windows_internal.py --stage dist/xFRAME808 --output dist/xFRAME808-3.5.0-Windows-x64-Setup.exe
Compress-Archive -Path dist/xFRAME808 -DestinationPath dist/xFRAME808-3.5.0-Windows-x64-Portable.zip
```

建置前請確認輸出資料夾沒有額外檔案。NSIS 依照安裝清單逐一移除檔案，保留使用者另加的檔案。既有的 GitHub Actions 發行流程仍使用 Inno Setup 6，Mac 作業只產生本機測試用的 DMG。

## 介面與授權

本版依 L0CAL127 共用設計系統的淺色規範實作。使用暖奶油實色表面、無框卡、44 px 主要控制及膠囊造型。Qt 使用圓角近似網頁版的超橢圓曲率。數字及英文字母使用內附 Rubik 子集，中文及標點採系統字型。介面不需連線至 Obsidian 或字型服務。

程式碼使用 [MIT](LICENSE)。字型見 [Rubik OFL](assets/Rubik-OFL.txt)，其餘元件見[第三方授權](assets/licenses/NOTICE.txt)。版本差異見[更新紀錄](CHANGELOG.md)。
