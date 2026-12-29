"""Spotify Web, full screen on the ScreenPad.

A Chrome used only for Spotify (separate profile), driven through a private pipe:
no network port is opened, and this Chrome closes with the app.
"""
import fcntl
import json
import os
import subprocess
import sys

from gi.repository import GLib

import screen

PROFILE = os.path.join(GLib.get_user_data_dir(), "screenpad-widgets", "spotify-profile")
ZOOM = 2        # 1920x1080 shown as 960x540: readable on 5.5 inches
BAR = 44        # height of the bar added at the top, in page pixels
INJECT = """(() => {
  if (window.top !== window) return;
  const css = new CSSStyleSheet();
  css.replaceSync(`body{margin-top:%(bar)dpx!important;height:calc(100vh - %(bar)dpx)!important;
      min-height:0!important}
    #screenpad-bar{position:fixed;inset:0 0 auto 0;height:%(bar)dpx;z-index:2147483647;display:flex;
      justify-content:space-between;align-items:center;padding:0 10px;box-sizing:border-box;
      background:#0d0f14}
    #screenpad-bar button{all:unset;background:#20242e;color:#efefef;cursor:pointer;
      font:600 16px sans-serif;border-radius:12px;padding:7px 16px}`);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, css];
  let mode = %(mode)s;
  const add = () => {
    if (!document.body || document.getElementById('screenpad-bar')) return;
    const bar = document.createElement('div'); bar.id = 'screenpad-bar';
    for (const [text, action] of [['‹ Dashboard', 'board'], ['Sign in', 'sign-in'],
                                  [mode, 'toggle']]) {
      const b = document.createElement('button');
      b.textContent = text; b.dataset.action = action;
      b.onclick = () => window.screenpad(action);
      bar.append(b);
    }
    document.body.append(bar);
  };
  window.screenpadMode = text => {
    mode = text;
    const b = document.querySelector('#screenpad-bar [data-action=toggle]');
    if (b) b.textContent = text;
  };
  const refresh = () => {
    add();
    const b = document.querySelector('#screenpad-bar [data-action=sign-in]');
    const signedOut = location.hostname === 'accounts.spotify.com' ||
        document.querySelector('[data-testid=login-button]');
    if (b) b.style.visibility = signedOut ? 'visible' : 'hidden';
  };
  refresh(); setInterval(refresh, 1000);
  addEventListener('DOMContentLoaded', refresh);
})()"""


class Spotify:
    def __init__(self, on_action, on_closed, on_sign_in, profile=PROFILE):
        self.on_action, self.on_closed, self.profile = on_action, on_closed, profile
        self.on_sign_in = on_sign_in  # called with True, then False when it is over
        self.process = self.sign_in_process = None
        self.signing_in = False
        self.mode_text = ""
        self.reset()

    def reset(self):
        self.visible = False
        self.session = self.window_id = self.script = None
        self.buffer, self.next_id, self.waiting = b"", 0, {}

    # --- Chrome ----------------------------------------------------------
    def show(self):
        if self.signing_in:
            return
        self.visible = True
        if self.process is None:
            self.start()
        else:
            self.settle()

    def hide(self):
        self.visible = False  # the music keeps playing
        self.settle()

    def area(self):
        g = screen.find().get_geometry()
        return {"left": g.x // ZOOM, "top": g.y // ZOOM,
                "width": g.width // ZOOM, "height": g.height // ZOOM}

    def start(self):
        a = self.area()
        os.makedirs(self.profile, mode=0o700, exist_ok=True)
        in_r, in_w = os.pipe()
        out_r, out_w = os.pipe()

        def wire():  # Chrome reads commands on fd 3 and answers on 4
            r, w = (fcntl.fcntl(fd, fcntl.F_DUPFD, 50) for fd in (in_r, out_w))
            os.dup2(r, 3)
            os.dup2(w, 4)
            os.closerange(5, 256)

        self.process = subprocess.Popen(
            ["google-chrome-stable", f"--user-data-dir={self.profile}", "--no-first-run",
             "--no-default-browser-check", "--remote-debugging-pipe",
             "--ozone-platform=x11",  # the only way to pick the monitor on GNOME
             f"--force-device-scale-factor={ZOOM * screen.xwayland_scale()}",
             f"--window-position={a['left']},{a['top']}",
             f"--window-size={a['width']},{a['height']}",
             "--start-fullscreen", "--app=https://open.spotify.com/"],
            preexec_fn=wire, close_fds=False, start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(in_r)
        os.close(out_w)
        os.set_blocking(out_r, False)
        self.write_fd, self.read_fd = in_w, out_r
        GLib.io_add_watch(out_r, GLib.PRIORITY_DEFAULT,
                          GLib.IOCondition.IN | GLib.IOCondition.HUP, self.on_data)
        self.call("Target.setDiscoverTargets", {"discover": True}, browser=True)

    def on_data(self, fd, _condition):
        try:
            data = os.read(fd, 1 << 20)
        except BlockingIOError:
            return True
        if not data:
            self.closed()
            return False
        self.buffer += data
        *messages, self.buffer = self.buffer.split(b"\0")
        for raw in messages:
            self.on_message(json.loads(raw))
        return True

    def closed(self):
        process, self.process = self.process, None
        process.poll()
        os.close(self.read_fd)
        os.close(self.write_fd)
        self.reset()
        GLib.timeout_add(500, lambda: process.poll() is None)  # avoids a zombie
        self.on_closed()
        if self.signing_in:
            self.open_sign_in()

    # --- sign in ---------------------------------------------------------
    def sign_in(self):
        """Google refuses to sign in inside a controlled browser. So close ours and
        open an ordinary Chrome window, that nothing controls, on the same profile."""
        if self.signing_in:
            return
        self.signing_in = True
        self.on_sign_in(True)
        if self.process:
            self.call("Browser.close", browser=True)  # closed() carries on
        else:
            self.open_sign_in()

    def open_sign_in(self):
        os.makedirs(self.profile, mode=0o700, exist_ok=True)
        self.sign_in_process = subprocess.Popen(
            ["google-chrome-stable", f"--user-data-dir={self.profile}", "--no-first-run",
             "--no-default-browser-check", "--disable-background-mode", "--new-window",
             "https://accounts.spotify.com/login"],
            start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        GLib.timeout_add(500, self.wait_sign_in)

    def wait_sign_in(self):
        if self.sign_in_process.poll() is None:
            return True
        self.sign_in_process, self.signing_in = None, False
        self.on_sign_in(False)
        return False

    def call(self, method, params=None, done=None, browser=False):
        if self.process is None or (not browser and self.session is None):
            return
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params or {}}
        if not browser:
            message["sessionId"] = self.session
        if done:
            self.waiting[self.next_id] = done
        try:
            os.write(self.write_fd, json.dumps(message).encode() + b"\0")
        except BrokenPipeError:
            pass  # on_data will notice the closing

    def on_message(self, m):
        done = self.waiting.pop(m.get("id"), None)
        if "error" in m:
            print(f"Spotify: {m['error'].get('message')}", file=sys.stderr)
        elif done:
            done(m["result"])
        elif m.get("method") == "Target.targetCreated" and self.session is None:
            info = m["params"]["targetInfo"]
            if info["type"] == "page" and not self.window_id:
                self.window_id = 0  # reserved while waiting for the answer
                self.call("Target.attachToTarget",
                          {"targetId": info["targetId"], "flatten": True}, self.attached, True)
                self.call("Browser.getWindowForTarget", {"targetId": info["targetId"]},
                          self.got_window, True)
        elif m.get("method") == "Runtime.bindingCalled" and m["params"]["name"] == "screenpad":
            if m["params"]["payload"] in ("board", "toggle", "sign-in"):
                self.on_action(m["params"]["payload"])

    def attached(self, result):
        self.session = result["sessionId"]
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Runtime.addBinding", {"name": "screenpad"})
        self.inject()

    def source(self):
        return INJECT % {"bar": BAR, "mode": json.dumps(self.mode_text)}

    def inject(self):
        def added(result):
            self.script = result["identifier"]
        self.call("Page.addScriptToEvaluateOnNewDocument", {"source": self.source()}, added)
        self.call("Runtime.evaluate", {"expression": self.source()})

    def set_mode_text(self, text):
        self.mode_text = text
        if self.session and self.script:
            self.call("Page.removeScriptToEvaluateOnNewDocument", {"identifier": self.script})
            self.call("Page.addScriptToEvaluateOnNewDocument", {"source": self.source()},
                      lambda r: setattr(self, "script", r["identifier"]))
            self.call("Runtime.evaluate",
                      {"expression": f"window.screenpadMode?.({json.dumps(text)})"})

    # --- window ----------------------------------------------------------
    def got_window(self, result):
        self.window_id = result["windowId"]
        self.settle()

    def bounds(self, **values):
        self.call("Browser.setWindowBounds",
                  {"windowId": self.window_id, "bounds": values}, browser=True)

    def settle(self, tries=8):
        """Brings the window to the wanted state. Chrome requires going through "normal"
        and applies each step late: read the state again and retry."""
        if not self.window_id or not tries:
            return
        wanted = "fullscreen" if self.visible else "minimized"

        def check(result):
            state = result["bounds"]["windowState"]
            if state == wanted:
                return
            if state != "normal":
                self.bounds(windowState="normal")
            else:
                if self.visible:
                    self.bounds(**self.area())
                self.bounds(windowState=wanted)
            GLib.timeout_add(200, lambda: self.settle(tries - 1))
        self.call("Browser.getWindowBounds", {"windowId": self.window_id}, check, True)

    # --- touch -----------------------------------------------------------
    def touch(self, kind, x, y):
        a = self.area()
        name = {"down": "touchStart", "move": "touchMove", "up": "touchEnd",
                "cancel": "touchCancel"}[kind]
        points = [{"x": x * a["width"], "y": y * a["height"]}] if kind in ("down", "move") else []
        self.call("Input.dispatchTouchEvent", {"type": name, "touchPoints": points})
