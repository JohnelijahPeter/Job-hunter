Job Hunter for Windows (x64)
=============================

Quick Start
-----------
1. Extract the complete archive to any folder
   (for example: C:\Users\YourName\Downloads\JobHunter).
2. Double-click Start.bat (or run Build-Windows.bat first to create
   a self-contained JobHunter.exe without requiring Python).
3. Job Hunter launches as a native Windows desktop window powered by
   Microsoft Edge WebView2 (or automatically falls back to your default
   browser if WebView2 or pywebview is unavailable).
4. Search begins automatically on launch. Open "Live Search Monitor"
   from the left navigation rail or bottom status bar to trace every
   source and discovered job in real time.

Built-In Windows Diagnostics
----------------------------
- Click "Diagnostics" on the bottom status bar (or open
  "Settings & Health" in the left rail) to check Edge WebView2 status,
  UI asset bundle integrity, SQLite writability, TLS certificate store,
  proxy environment, startup logs, and live outbound source connectivity.

System Tray & Background Refresh
--------------------------------
- Closing the desktop window minimizes Job Hunter quietly to the Windows
  notification tray (configurable in Settings & Health).
- Tray actions: Open Job Hunter, Search now, Pause/Resume search,
  Open logs folder, and Quit.
- Reopening Start.bat focuses the running window instead of starting a
  duplicate background process.
- Optional "Start at Windows sign-in" can be enabled in Settings & Health.

Data, Settings & Logs
---------------------
All SQLite databases, backups, settings, and logs live outside the
extracted application folder at:
  %LOCALAPPDATA%\JobHunter

No external API keys, accounts, or AI model downloads are required.
