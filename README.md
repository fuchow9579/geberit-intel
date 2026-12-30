# Geberit HK & Macau 每日市場情報（雲端 + iPhone 桌面 App 版）

本資料夾已準備好所有雲端網頁、iPhone App 圖示（PWA）及每日自動更新排程檔案（**完全免費、電腦關機亦會於每天早上 07:30 及下午 13:30 HKT 自動更新**）。

---

## 3 分鐘上架到 GitHub Pages（免安裝任何軟件）

### 第 1 步：建立免費 GitHub 倉庫
1. 登入 [https://github.com](https://github.com)（如未有帳號，可免費註冊）。
2. 點右上角 **`+`** → **`New repository`**。
3. Repository name 輸入：`geberit-intel`
4. 選擇 **Public**（GitHub Pages 免費版需使用 Public，不會被搜尋引擎收錄，只有知道網址的人會打開）。
5. 按 **`Create repository`**。

### 第 2 步：上傳本資料夾內的所有檔案
1. 在新倉庫頁面上點 **`uploading an existing file`**。
2. 打開本機資料夾 `market-intel-hub\cloud-deploy`，全選裡面所有檔案與資料夾（`index.html`、`styles.css`、`app.js`、`manifest.json`、`icons`、`config`、`scripts`、`data`、`.github`），直接拖曳進網頁中。
   - *小貼士*：如瀏覽器拖曳時略過隱藏資料夾 `.github`，上傳完其餘檔案後，在 GitHub 網頁點 **`Add file` → `Create new file`**，檔名輸入 `.github/workflows/daily-update.yml`，把本機 `daily-update.yml` 內容貼上並儲存即可。
3. 捲到底部按 **`Commit changes`**。

### 第 3 步：開啟 GitHub Pages 與自動排程權限
1. 點倉庫上方 **`Settings`** → 左側 **`Pages`**。
2. 在 **Build and deployment → Source** 選 **`Deploy from a branch`**，Branch 選 **`main`**、資料夾選 **`/ (root)`**，按 **`Save`**。
3. 等約 1 分鐘重新整理，頁面頂部會出現你的專屬網址：
   `https://<你的GitHub用戶名>.github.io/geberit-intel/`
4. 確認排程寫入權限：點 **`Settings`** → 左側 **`Actions` → `General`** → 捲到底部 **Workflow permissions** 選 **`Read and write permissions`** → 按 **`Save`**。
5. （可選測試）點上方 **`Actions`** → 左側選 **`Daily Geberit HK & Macau Intelligence Update`** → 點 **`Run workflow`** 即可立即測試雲端自動抓取！

---

## 在 iPhone 變成桌面專屬 App（3 秒完成）

1. 用 **iPhone Safari** 打開你的專屬網址 `https://<你的GitHub用戶名>.github.io/geberit-intel/`。
2. 點螢幕底部中間的 **「分享」圖示**（方格加向上箭嘴）。
3. 往下滑點 **「加入主畫面（Add to Home Screen）」** → 按右上角 **「新增」**。
4. iPhone 桌面就會出現 **GEBERIT 藍色圖示**，以後隨時點開就是全螢幕每日情報 App！
