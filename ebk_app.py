import os
import sys
import json
import base64
import subprocess

import webview

CNW = 0x08000000  # CREATE_NO_WINDOW
TASK = "EBK Tweaking Software"
APPDIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "EBK")
SETTINGS_FILE = os.path.join(APPDIR, "settings.json")
DEFAULTS = {"intro": True, "motion": True}


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def run(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=CNW)


def ps(script, timeout=60):
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-EncodedCommand", enc], timeout)


def q(s):
    return "'" + s.replace("'", "''") + "'"


def fmt(n):
    gb = n / 1e9
    if gb >= 1:
        return "%.1f GB" % gb
    return "%.0f MB" % (n / 1e6)


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k in DEFAULTS:
            if k in data:
                s[k] = bool(data[k])
    except Exception:
        pass
    return s


def save_settings(s):
    os.makedirs(APPDIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({k: bool(s.get(k, DEFAULTS[k])) for k in DEFAULTS}, f)


def startup_enabled():
    try:
        return run(["schtasks", "/query", "/tn", TASK], 15).returncode == 0
    except Exception:
        return False


def startup_script():
    if getattr(sys, "frozen", False):
        exe, args = sys.executable, None
    else:
        exe, args = sys.executable, os.path.abspath(__file__)
    action = "New-ScheduledTaskAction -Execute %s -WorkingDirectory %s" % (
        q(exe), q(os.path.dirname(exe)))
    if args:
        action += " -Argument %s" % q('"%s"' % args)
    return ("$ErrorActionPreference='Stop';"
            "$u=[Security.Principal.WindowsIdentity]::GetCurrent().Name;"
            "$a=" + action + ";"
            "$t=New-ScheduledTaskTrigger -AtLogOn -User $u;"
            "$p=New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Highest;"
            "$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-ExecutionTimeLimit ([TimeSpan]::Zero);"
            "Register-ScheduledTask -TaskName " + q(TASK) + " -Action $a -Trigger $t -Principal $p "
            "-Settings $s -Force | Out-Null")


class Api:
    def get_settings(self):
        s = load_settings()
        s["startup"] = startup_enabled()
        return s

    def set_setting(self, key, value):
        if key not in DEFAULTS:
            return {"ok": False}
        s = load_settings()
        s[key] = bool(value)
        try:
            save_settings(s)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def set_startup(self, enabled):
        try:
            if enabled:
                ps(startup_script())
            else:
                ps("Unregister-ScheduledTask -TaskName " + q(TASK) +
                   " -Confirm:$false -ErrorAction SilentlyContinue")
            now = startup_enabled()
            if bool(enabled) == now:
                return {"ok": True, "enabled": now,
                        "msg": "On. EBK will open when you sign in" if now else "Off. EBK won't open at sign in"}
            return {"ok": False, "enabled": now,
                    "msg": "Couldn't change it. Make sure EBK is running as administrator"}
        except Exception as e:
            return {"ok": False, "enabled": startup_enabled(), "msg": "Couldn't change it: %s" % e}

    def flush_dns(self):
        try:
            r = run(["ipconfig", "/flushdns"])
            return {"ok": r.returncode == 0, "msg": "DNS cache flushed" if r.returncode == 0 else "Couldn't flush DNS"}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def clean_temp(self):
        dirs = [os.environ.get("TEMP"), os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "Temp")]
        freed = 0
        for d in dirs:
            if not d or not os.path.isdir(d):
                continue
            for root, subdirs, files in os.walk(d, topdown=False):
                for f in files:
                    p = os.path.join(root, f)
                    try:
                        size = os.path.getsize(p)
                        os.remove(p)
                        freed += size
                    except Exception:
                        pass  # in use or protected, skip
                for s in subdirs:
                    try:
                        os.rmdir(os.path.join(root, s))  # only removes empty folders
                    except Exception:
                        pass
        return {"ok": True, "msg": "Freed " + fmt(freed) + " of temp files"}

    def restore_point(self):
        script = ("$ErrorActionPreference='Stop';$w=$null;"
                  "Checkpoint-Computer -Description 'EBK restore point' -RestorePointType MODIFY_SETTINGS "
                  "-WarningVariable w -WarningAction SilentlyContinue;"
                  "if($w){exit 2}")
        try:
            r = ps(script, timeout=180)
            if r.returncode == 0:
                return {"ok": True, "msg": "Restore point created"}
            if r.returncode == 2:
                return {"ok": False, "msg": "Windows allows one restore point per 24 hours, and one was made recently"}
            return {"ok": False, "msg": "Couldn't create one. Check that System Protection is on for your drive"}
        except Exception as e:
            return {"ok": False, "msg": str(e)}


def main():
    with open(resource("index.html"), "r", encoding="utf-8") as f:
        html = f.read()
    html = html.replace("/*EBK_SETTINGS*/{}", json.dumps(load_settings()))
    webview.create_window(
        "EBK Tweaking Software",
        html=html,
        js_api=Api(),
        width=1240,
        height=800,
        min_size=(900, 620),
        background_color="#050506",
    )
    webview.start()


if __name__ == "__main__":
    main()
