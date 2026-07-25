#!/usr/bin/env python3
import sys
import os
import signal
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID_FILE = os.path.join(ROOT, 'instance', 'app.pid')
LOG_FILE = os.path.join(ROOT, 'instance', 'app.log')
DEFAULT_PORT = 5001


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

    if cmd == 'start':
        start(port)
    elif cmd == 'stop':
        stop()
    elif cmd == 'restart':
        stop()
        time.sleep(1)
        start(port)
    elif cmd == 'status':
        status()
    else:
        print(usage)


if __name__ == '__main__':
    main()
