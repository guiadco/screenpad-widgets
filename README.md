# ScreenPad Widgets

A touch dashboard for the ScreenPad (the touchpad that is also a screen) on ZenBook Pro laptops, for Linux and GNOME Wayland.

![The dashboard](docs/dashboard.png)

- **Live metrics**: CPU (total and per core), memory, temperatures, fan, disk, network, battery.
- **Spotify** full screen on the ScreenPad, controlled by touch.
- **Now playing**: title, cover art, pause, previous and next track (MPRIS).
- **Widgets / touchpad switch** on the same surface.

## Hardware

Developed and tested on a single model: **ASUS ZenBook Pro 14 UX480FD**, Manjaro, GNOME 51.
On another model you will probably need to adapt:

- `PREFIX` in `touchpad.py`: the touchpad name (`grep Name /proc/bus/input/devices`);
- `VENDOR`, `PRODUCT` and `LANDSCAPE` in `screen.py`: the screen and its orientation;
- the sensor names in `metrics.py`.

## Installation

You need Python 3, PyGObject with cairo, GTK 4, Google Chrome (for Spotify), and access to the
touchpad through the `input` group:

```bash
sudo usermod -aG input "$USER"   # then log out and back in
./install.sh
```

> The `input` group lets every program you run read your keyboard and mouse. Enable it knowingly.

`install.sh` copies the app to `~/.local/share/screenpad-widgets` and starts it at login.

## Usage

| Gesture | Effect |
|---|---|
| Hold the top right corner | Turns the widgets on |
| Tap the top right corner | Gives the touchpad back |
| Tap Spotify | Opens Spotify on the ScreenPad |
| "Sign in" (only when signed out) | Opens a normal Chrome window to sign in to Spotify |
| "‹ Dashboard" | Returns to the metrics, Spotify stays open |

To switch from the keyboard too, add a shortcut in GNOME Settings with this command:

```bash
gapplication action dev.screenpad.Widgets toggle
```

## How it works

- In widgets mode the app grabs the touchpad (`EVIOCGRAB`), so the cursor stops moving. If the app stops, the kernel gives the touchpad back to GNOME.
- Spotify runs in a separate Chrome with its own profile, driven through a private pipe (`--remote-debugging-pipe`) with no network port. The profile, which holds your Spotify session, stays in `~/.local/share/screenpad-widgets/spotify-profile`.
- Google refuses sign-ins from a controlled browser. "Sign in" therefore closes that Chrome and opens an ordinary one, that nothing controls, on the same profile. Sign in, close the window, and Spotify comes back on the ScreenPad. `gapplication action dev.screenpad.Widgets sign-in` does the same.

## Tests

```bash
python3 -m unittest
```

## After sleep or a locked screen

The ScreenPad panel turns itself off a few seconds after losing its picture. The app
powers it back on (through logind, no root needed) at startup, when the screens turn on
again and when the PC wakes up. If it is ever still off, the keyboard shortcut bound to
`toggle` also tries to power it on.

## Releases

Every push to `main` runs the tests, then [semantic-release](https://semantic-release.org) picks the next
version from the commit messages and publishes it on the
[releases page](https://github.com/guiadco/screenpad-widgets/releases).

| Commit message | Release |
|---|---|
| `fix: ...` | Patch (1.0.0 → 1.0.1) |
| `feat: ...` | Minor (1.0.0 → 1.1.0) |
| `feat!: ...` with a `BREAKING CHANGE: ...` footer | Major (1.0.0 → 2.0.0) |
| `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...`, `ci: ...` | None |

Independent project, not affiliated with ASUS or Spotify.

## License

[MIT](LICENSE)
