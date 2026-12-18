# AJAZZ AJ139 V2 MC — Windows Tray Battery Monitor

A single file, `ajazz_tray.pyw`, with no third-party libraries (standard Python for Windows only).

## Running

- Double-click `start_tray.bat` (or run `pythonw ajazz_tray.pyw`).
- The tray shows the battery percentage as digits (colors adapt to the light or dark taskbar):
  - neutral (dark on a light taskbar, light on a dark taskbar) — above 50%;
  - amber — 21–50%;
  - red — 20% or less;
  - blue — charging (on USB power);
  - gray `--` — mouse is asleep, turned off, or out of range.
- Hover for a tooltip: percentage, connection mode (2.4 GHz or USB), and charging state.
- Left click — refresh now.
- Right click — menu: "Refresh" / "Exit".

Polling: every 15 seconds while the mouse is online, and every 5 seconds when it is not.
If both the receiver and the cable are connected, the cable reading is shown.

## Console check

```
python ajazz_tray.pyw --once
```

## Autostart

A shortcut named `AJAZZ Battery Tray` has been added to the Startup folder (`Win+R` → `shell:startup`).
It launches `pythonw.exe "D:\ajazz-battery-tray\ajazz_tray.pyw"` at sign-in.
To disable autostart, delete that shortcut from the Startup folder.

## License

MIT — see [LICENSE](LICENSE).
