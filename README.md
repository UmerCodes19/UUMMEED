<div align="center">
  <img src="docs/assets/uummeed-logo.png" width="120" alt="UUMMEED Logo" />

  <h1>UUMMEED</h1>

  **A lightweight Python GTK 3 desktop download manager featuring multi-threaded chunked downloads, a Glade UI, and local download history.**

  ![Python](https://img.shields.io/badge/Python-3.x-2563EB?style=for-the-badge&logo=python&logoColor=white)
  ![GTK 3](https://img.shields.io/badge/GTK-3.0_PyGObject-0F766E?style=for-the-badge)

  <p>
    <a href="#how-it-works">How It Works</a> &bull;
    <a href="#files">Files</a> &bull;
    <a href="#prerequisites--run">Run</a>
  </p>
</div>

---

## How It Works

**UUMMEED** (`ummeed-5.py`) is a GTK 3 desktop utility styled with `style.css` and laid out with `UUMMEED-5.glade`.

<div align="center">
  <img src="docs/assets/uummeed-preview.png" alt="UUMMEED Preview" width="800" />
</div>

- **Multi-Threaded Downloads (`DownloadThread`, `Downloader`):** Splits files into byte-range chunks over `requests` and tracks per-thread progress.
- **Download Simulator (`DownloadSimulator`):** Built-in simulation mode for testing progress UI behavior without live network transfers.
- **History Log (`HistoryRow`):** Persists tab-separated download records (`timestamp`, `url`, `filename`, `size`, `status`) to `~/download_history.txt`.

---

## Files

```text
UUMMEED/
├── ummeed-5.py         # Main GTK 3 application, multi-threaded downloader, and simulator
├── UUMMEED-5.glade     # Glade XML interface definition
└── style.css           # GTK CSS styling
```

---

## Prerequisites & Run

- **Python 3**
- **GTK 3 & PyGObject** (`gi`)
- **`requests`** (`pip install requests`)

```bash
git clone https://github.com/UmerCodes19/UUMMEED.git
cd UUMMEED
python ummeed-5.py
```
