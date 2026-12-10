# Platforms

Luna is built and tested on Linux (Fedora, Hyprland). It installs and runs
on macOS and Windows too, but some parts are Linux-only and others haven't
been tried there by anyone yet. This page lists the differences so they can
be fixed one at a time. If you run it on macOS or Windows and something on
this list works (or breaks in a new way), say so on Discord or in an issue.

## What differs

| Part | Linux | macOS | Windows |
|---|---|---|---|
| Install | Tested | Tested once on an iMac (llama.cpp with Metal, voice through afplay) | `install.ps1` written, not tested end to end |
| App launchers and tray icon | Tested | `Luna.command` written, not tested | `Luna.cmd` / `luna.ps1` written, not tested |
| Starting llama.cpp for you | Yes (`server/llama/start.sh`) | Yes (Metal build) | **No.** `start.sh` is bash, so `launch.start_llama` skips Windows. Use LM Studio, or point Luna at a server on another machine |
| Voice (Kokoro) | Yes | Yes, on the CPU; afplay for playback | Should work (winsound playback in `kokoro-say.py`); not tested with the full voice path |
| Push to talk (Home key) | evdev or pynput | pynput (needs Accessibility permission) | pynput (`input/windows_keyboard.py`), not tested |
| Control socket (`ai-voice-ctl.py`) | Unix socket | Unix socket | Localhost port plus a key in `%LOCALAPPDATA%\ai-voice\control.json` |
| Screenshots for vision | grim (Wayland) | **No** | **No.** Capture is grim only |
| Window tools (list and focus windows) | Hyprland | **No** | **No.** Built on hyprctl |
| Which app is in front (for the situation lines) | Hyprland | Yes (`lsappinfo`) | **No** |
| Desktop control (media keys, volume, clipboard) | playerctl, wpctl or pactl, wl-clipboard or xclip | **No** | **No.** All Linux tools |
| Commands (`run_command`) | bash | bash | PowerShell (`pwsh`, else `powershell`) |
| sudo password box | zenity, kdialog, yad, ssh-askpass | A dialog | **No.** There's no sudo; commands needing admin just fail |
| Boxed background work (bubblewrap) | Yes | **No**, asks instead (`sandbox-exec` could do it, not wired in) | **No**, asks instead. WSL gets the Linux box |
| Sysadmin tools | All | Disk and load only; services, journal and `last_boot` are Linux-only | Disk and an NVIDIA GPU only; services, journal and `last_boot` are Linux-only |
| Website security check (`nmap`, `dig`) | Yes | If installed (Homebrew) | If installed and on PATH; not tested |
| Camera | OpenCV | OpenCV (camera permission) | OpenCV (Settings > Privacy > Camera > let desktop apps) |
| Portrait and pose studio windows | Chromium, Brave or Firefox, Flatpak too | Chrome or Firefox | Edge (always there); `studio.cmd` not tested |
| Relay stations | firewalld blocks the port until it's opened | Firewall asks once | Defender Firewall asks once; allow on private networks |
| Raising the chat window | Hyprland, Sway, X11 (not GNOME or KDE on Wayland) | Not tested | Yes |
| Toys through Intiface | Yes | Yes | Yes, plus Xbox gamepads |

## Why Windows lags

- **The developer doesn't run it.** Everything Linux-only works because it's
  used daily. Windows code paths exist but have only been tested by the test
  suite, which fakes the OS.
- **The model server.** On Linux, Luna starts llama.cpp itself. On Windows
  that script doesn't run, so a new user has to set up LM Studio first.
- **Desktop tools.** Vision, window and desktop control were written for
  Hyprland and PipeWire.
  Windows needs its own capture (the Windows Graphics Capture API, or
  `mss` / Pillow's `ImageGrab`) and its own window list (`pywin32` or
  `pygetwindow`).
- **No sandbox.** There's no small built-in way to box a command in on
  Windows, so background work asks before every command. WSL is the answer
  for now.

## To fix later

Roughly most useful first:

1. **Start llama.cpp on Windows.** Download the prebuilt Windows release
   (Vulkan, CUDA or HIP build) and start it from Python, so `start.sh`
   isn't needed. This is the biggest gap for a new user.
2. **Test the installer and launchers end to end** on a real Windows
   machine and write down what breaks.
3. **Screenshots for vision:** a capture path that works without grim
   (`mss` covers Windows and macOS with one package).
4. **Window and desktop tools:** list and focus windows through `pywin32`
   on Windows and AppleScript on macOS; media keys, volume and the
   clipboard through each OS's own APIs.
5. **macOS sandbox:** wire `sandbox-exec` into boxed background work (about
   30 lines in `mind/workspace.py`).
6. **Admin commands on Windows:** say plainly that a command needs an admin
   PowerShell, instead of letting it fail.
7. **Sysadmin on Windows:** services through `Get-Service`, the event log
   through `Get-WinEvent`, uptime for `last_boot`.

Until then, the easiest way to get the full Luna on a Windows PC is to run
it inside WSL, where it's on Linux.
