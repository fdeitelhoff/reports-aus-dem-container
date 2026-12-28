#!/usr/bin/env python3
"""Build, Start und Abnahmetests der Reporting-Dienste aus Teil 1 und Teil 2 unter Linux."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".serie"
PUBLIC = ("teil1", "teil2")
HTTP = build_opener(ProxyHandler({}))


@dataclass(frozen=True)
class Service:
    project: str
    port: int
    probe: str
    ready_status: int = 200

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def dll(self):
        project = ROOT / self.project
        return project.parent / "bin" / "Release" / "net10.0" / (project.stem + ".dll")


SERVICES = {
    "teil1": Service("teil1/listlabel/ReportService.ListLabel.csproj", 5080,
                     "/abrechnungen/K-17/2026-13.pdf", 400),
    "teil2": Service("teil2/Reporting.Teil2.csproj", 5082, "/healthz"),
}


def secret(name):
    """Erzeugt einmalig einen lokalen Zufallsschlüssel unter .serie/schluessel/ und liest ihn danach."""
    folder = STATE / "schluessel"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / name
    if not path.exists():
        value = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        with path.open("x", encoding="ascii") as output:
            output.write(value)
        path.chmod(0o600)
    return path.read_text(encoding="ascii").strip()


def environment(name):
    env = os.environ.copy()
    exclusions = env.get("no_proxy", env.get("NO_PROXY", "")).split(",")
    exclusions.extend(("127.0.0.1", "localhost"))
    env["NO_PROXY"] = env["no_proxy"] = ",".join(dict.fromkeys(host for host in exclusions if host))
    (STATE / name).mkdir(parents=True, exist_ok=True)
    if name == "teil1":
        # Teil 1 erhält weder den Schlüssel noch das Datenverzeichnis von Teil 2.
        env.pop("REPORT_JWT_KEY", None)
        env.pop("REPORT_DATA_DIR", None)
        env["LL_LAYOUT"] = str(ROOT / "teil1/listlabel/Abrechnung.json")
        env.pop("LL_LAYOUT_EXPORT", None)
    elif name == "teil2":
        folder = STATE / name / "daten"
        folder.mkdir(parents=True, exist_ok=True)
        env.pop("LL_LAYOUT", None)
        env.pop("LL_LAYOUT_EXPORT", None)
        env["REPORT_JWT_KEY"] = secret("teil2.jwt")
        env["REPORT_DATA_DIR"] = str(folder)
    return env


def dotnet():
    path = shutil.which("dotnet")
    if path is None:
        raise RuntimeError("Das .NET SDK 10 muss als dotnet im PATH liegen.")
    return path


def build(project):
    proj = ROOT / project
    print(f"Restore und Release-Build: {project}", flush=True)
    for args in (["restore", str(proj), "--locked-mode"],
                 ["build", str(proj), "--no-restore", "-c", "Release"]):
        subprocess.run([dotnet(), *args], cwd=proj.parent, check=True)


def record_file(name):
    return STATE / name / "prozess.json"


def uptime_tick(pid):
    # Hinter dem in Klammern stehenden Prozessnamen beginnt Feld 3 aus proc_pid_stat(5).
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    if fields[0] == "Z":
        raise ProcessLookupError(pid)
    return fields[19]


def owned(name):
    record = record_file(name)
    if not record.exists():
        return None
    data = json.loads(record.read_text())
    pid = data["pid"]
    try:
        if uptime_tick(pid) != data["start"]:
            return None
        marker = ("REPORT_SERIES_INSTANCE=" + data["instance"]).encode()
        entries = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        return data if marker in entries else None
    except (FileNotFoundError, ProcessLookupError):
        return None


def wait_ready(svc, child):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if child.poll() is not None:
            return False
        try:
            with HTTP.open(svc.url + svc.probe, timeout=1) as response:
                status = response.status
        except HTTPError as exc:
            with exc:
                status = exc.code
        except (URLError, OSError):
            time.sleep(.15)
            continue
        if status == svc.ready_status and child.poll() is None:
            return True
        time.sleep(.15)
    return False


def start(name):
    svc = SERVICES[name]
    if owned(name):
        print(f"{name} läuft bereits auf {svc.url}")
        return False
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", svc.port))
    except OSError as exc:
        raise RuntimeError(f"{name}: Port {svc.port} nicht verfügbar ({exc.strerror}).") from exc
    env = environment(name)
    marker = secrets.token_hex(24)
    env["REPORT_SERIES_INSTANCE"] = marker
    log = STATE / name / "dienst.log"
    with log.open("ab") as output:
        child = subprocess.Popen([dotnet(), str(svc.dll), "--urls", svc.url],
                                 cwd=ROOT / svc.project.split("/")[0], env=env,
                                 stdin=subprocess.DEVNULL, stdout=output,
                                 stderr=subprocess.STDOUT, start_new_session=True)
    try:
        data = {"pid": child.pid, "start": uptime_tick(child.pid), "instance": marker}
        record = record_file(name)
        tmp = record.with_suffix(".neu")
        tmp.write_text(json.dumps(data))
        tmp.replace(record)
        if not wait_ready(svc, child):
            raise RuntimeError(f"{name} nicht bereit. Protokoll: {log}")
    except BaseException:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        record_file(name).unlink(missing_ok=True)
        raise
    print(f"{name} bereit: {svc.url}", flush=True)
    return True


def stop(name):
    record = record_file(name)
    data = owned(name)
    if data:
        try:
            fd = os.pidfd_open(data["pid"])
            try:
                # Der Dateideskriptor bleibt an diesen Prozess gebunden, auch bei PID-Wiederverwendung.
                if owned(name) == data:
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                    waiter = select.poll()
                    waiter.register(fd, select.POLLIN)
                    if not waiter.poll(15000):
                        raise RuntimeError(f"{name}: Nach SIGTERM noch aktiv. Siehe .serie/{name}/dienst.log.")
            finally:
                os.close(fd)
        except ProcessLookupError:
            pass
    record.unlink(missing_ok=True)
    print(f"{name}: {'beendet' if data else 'kein eigener Prozess'}")


def test(name):
    if not owned(name):
        return False, f"{name} ist nicht durch diesen Projektordner gestartet."
    base = SERVICES[name].url
    cmd = ["teil1/pruefen.py", base] if name == "teil1" else ["teil2/pruefen.py", "--url", base]
    run = subprocess.run([sys.executable, *cmd], cwd=ROOT, env=environment(name),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return run.returncode == 0, run.stdout.strip()


@contextmanager
def lock():
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / "verwaltung.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "start", "status", "test", "stop"):
        command = commands.add_parser(action)
        command.add_argument("ziel", choices=(*PUBLIC, "alle"))
    token = commands.add_parser("token", help="Lokales Demo-Token für Teil 2 ausgeben, z. B. nordlicht-person.")
    token.add_argument("profil", help="Demoprofil aus teil2/demo_token.py, z. B. nordlicht-person oder uferwerk-finanz")
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or not hasattr(os, "pidfd_open"):
        parser.error("Die Prozessverwaltung benötigt Linux mit pidfd und Python ab 3.9.")
    os.umask(0o077)
    with lock():
        if args.action == "token":
            return subprocess.run([sys.executable, str(ROOT / "teil2/demo_token.py"), args.profil],
                                  env=environment("teil2")).returncode
        names = PUBLIC if args.ziel == "alle" else (args.ziel,)
        if args.action in ("build", "start"):
            for name in names:
                if args.action == "build" or not SERVICES[name].dll.exists():
                    build(SERVICES[name].project)
        if args.action == "start":
            new = []
            try:
                for name in names:
                    if start(name):
                        new.append(name)
            except BaseException:
                for name in reversed(new):
                    stop(name)
                raise
        elif args.action == "stop":
            for name in reversed(names):
                stop(name)
        elif args.action == "status":
            for name in names:
                data = owned(name)
                status = f"läuft (PID {data['pid']})" if data else "beendet"
                print(f"{name:10} {SERVICES[name].url}  {status}")
        elif args.action == "test":
            with ThreadPoolExecutor(max_workers=len(names)) as pool:
                tasks = {n: pool.submit(test, n) for n in names}
                passed = True
                for n, task in tasks.items():
                    good, info = task.result()
                    print(f"[{n}] {'OK' if good else 'FEHLER'}\n{info}", flush=True)
                    passed &= good
            return 0 if passed else 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        print(f"FEHLER: {error}", file=sys.stderr)
        sys.exit(1)
