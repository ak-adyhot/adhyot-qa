#!/usr/bin/env python3
import sys
import os
import signal
import shutil
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID_FILE = os.path.join(ROOT, 'instance', 'app.pid')
LOG_FILE = os.path.join(ROOT, 'instance', 'app.log')
DEFAULT_PORT = 5001
SYSTEMD_SERVICE = 'adhyot-qa'


def systemd_available():
    """True when this host manages the app via systemd (e.g. production),
    false for local/dev machines where the unit doesn't exist (systemctl
    isn't even present on macOS)."""
    if not shutil.which('systemctl'):
        return False
    result = subprocess.run(
        ['systemctl', 'cat', f'{SYSTEMD_SERVICE}.service'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def systemd_start():
    subprocess.run(['sudo', 'systemctl', 'start', SYSTEMD_SERVICE], check=False)
    systemd_status()


def systemd_stop():
    subprocess.run(['sudo', 'systemctl', 'stop', SYSTEMD_SERVICE], check=False)
    print(f"Stopped {SYSTEMD_SERVICE}")


def systemd_restart():
    subprocess.run(['sudo', 'systemctl', 'restart', SYSTEMD_SERVICE], check=False)
    systemd_status()


def systemd_status():
    active = subprocess.run(
        ['systemctl', 'is-active', SYSTEMD_SERVICE],
        capture_output=True, text=True,
    ).stdout.strip()
    if active == 'active':
        pid = subprocess.run(
            ['systemctl', 'show', '-p', 'MainPID', '--value', SYSTEMD_SERVICE],
            capture_output=True, text=True,
        ).stdout.strip()
        print(f"Running (pid {pid}) via systemd ({SYSTEMD_SERVICE})")
    else:
        print(f"Not running (systemd: {active})")


def get_pid():
    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            try:
                return int(f.read().strip())
            except ValueError:
                return None
    return None


def is_running(pid):
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def start(port):
    pid = get_pid()
    if pid and is_running(pid):
        print(f"Already running (pid {pid}) on port {port}")
        return

    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    log = open(LOG_FILE, 'a')
    proc = subprocess.Popen(
        [sys.executable, '-c',
         f'import sys; sys.path.insert(0, "{ROOT}"); '
         f'from app import create_app; app = create_app(); '
         f'app.run(debug=True, use_reloader=False, host="0.0.0.0", port={port})'],
        stdout=log, stderr=log,
        start_new_session=True,
    )
    with open(PID_FILE, 'w') as f:
        f.write(str(proc.pid))
    time.sleep(1)
    if is_running(proc.pid):
        print(f"Started (pid {proc.pid}) → http://qa.lab  [port {port}]")
        print(f"Logs: {LOG_FILE}")
    else:
        print("Failed to start — check logs:", LOG_FILE)


def stop():
    pid = get_pid()
    if not pid or not is_running(pid):
        print("Not running")
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(10):
        time.sleep(0.5)
        if not is_running(pid):
            break
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)
    print(f"Stopped (pid {pid})")


def status():
    pid = get_pid()
    if pid and is_running(pid):
        print(f"Running (pid {pid})")
    else:
        print("Not running")


def main():
    usage = "Usage: python scripts/app.py [start|stop|restart|status] [port]"
    args = sys.argv[1:]

    if not args:
        # No command: run in foreground (original behaviour)
        sys.path.insert(0, ROOT)
        from app import create_app
        app = create_app()
        app.run(debug=True, host='0.0.0.0', port=DEFAULT_PORT)
        return

    cmd = args[0]
    port = int(args[1]) if len(args) > 1 else DEFAULT_PORT
    use_systemd = systemd_available()

    if cmd == 'start':
        systemd_start() if use_systemd else start(port)
    elif cmd == 'stop':
        systemd_stop() if use_systemd else stop()
    elif cmd == 'restart':
        if use_systemd:
            systemd_restart()
        else:
            stop()
            time.sleep(1)
            start(port)
    elif cmd == 'status':
        systemd_status() if use_systemd else status()
    else:
        print(usage)


if __name__ == '__main__':
    main()
