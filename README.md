# MonitorPilot

Windows display power scheduling by Timoteee. Version 1.0.1.

Turn all connected displays off on a weekly schedule without deliberately sleeping the PC.

## Quick start

Install Python 3.12 on Windows, then run:

```powershell
python -m pip install -r requirements.txt
python monitorpilot.py
```

Default: every day, 5 AM–3 PM. Change the times, weekdays and shortcuts in the dashboard and select Save settings.

- **Test off (5 sec):** Try standby and automatic wake without changing any saved settings. The wake shortcut ends the test early. If a scheduled off interval is already active, use Wake / override first. If the off interval starts mid-test, the app keeps the displays awake afterward until you resume scheduling or the interval ends.
- Ctrl+Alt+F9: wake displays and override the current off interval.
- Ctrl+Alt+F10: resume automatic scheduling.
- Close the window to keep running in the notification area; use Exit from the tray to quit.
- Enable Start with Windows for automatic login startup.
- Overnight schedules belong to the weekday on which they start.
- If shortcuts conflict, automation pauses for safety.

## Build

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MonitorPilot monitorpilot.py
```

Find the executable in dist or download the Windows build artifact from the Actions tab when a build succeeds.

## Limitations

Uses Windows system monitor standby commands, not physical power switches. Display drivers, docks and monitor firmware can behave differently. Mouse or keyboard input may briefly wake displays; enforcement requests standby again every five seconds. Windows must be running and the interactive session available. This tool is not a security lock and cannot guarantee waking a sleeping PC. Test your shortcuts and display hardware before relying on the schedule. No telemetry; settings are stored locally in LOCALAPPDATA.

Maintainer: [Timoteee](https://github.com/Timoteee).
