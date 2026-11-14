"""Shutdown of UI-owned server trees; external servers are never targeted."""
import sys

from PySide6.QtCore import QProcess


def log_output(text):
    # taskkill writes using the Windows console encoding; redirected stdout
    # may not support the replacement characters produced by UTF-8 decoding.
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(encoding, errors="backslashreplace").decode(encoding), flush=True)


def _wait_finished(process, timeout):
    return (
        process.state() == QProcess.NotRunning
        or process.waitForFinished(timeout)
    )


def shutdown_server(control):
    # A direct caller must obey the same reconstruction guard as the window.
    if getattr(control, "generation_busy", False):
        return False

    control.restart_pending = False
    if not control.shutdown_status_monitor():
        return False

    process = control.process
    stopper = control.stop_process

    # Never reuse or destroy an in-flight taskkill QProcess.
    stop_in_flight = stopper.state() != QProcess.NotRunning
    if not _wait_finished(stopper, 8000):
        print("[ServerLifecycle] Encerramento auxiliar ainda em andamento.", flush=True)
        return False

    if stop_in_flight:
        # taskkill can finish before Qt observes the launcher's exit. Do not
        # issue a second taskkill against that same, already terminated PID.
        if not _wait_finished(process, 3000):
            return False

    if process.state() == QProcess.Starting:
        process.waitForStarted(3000)
        if process.state() == QProcess.Starting:
            return False

    if process.state() != QProcess.NotRunning:
        # Kill the launcher AND its descendants, not just the launcher.
        # A port lookup could target a server started outside this application.
        pid = process.processId()
        if sys.platform != "win32" or not pid:
            return False
        control.stopping = True
        stopper.setProgram("taskkill.exe")
        stopper.setArguments(["/PID", str(pid), "/T", "/F"])
        stopper.start()
        if not _wait_finished(stopper, 8000):
            print("[ServerLifecycle] taskkill não terminou: " + stopper.errorString(), flush=True)
            return False
        if (
            stopper.exitStatus() != QProcess.NormalExit
            or stopper.exitCode() != 0
        ):
            output = bytes(stopper.readAllStandardOutput()).decode("utf-8", errors="replace")
            log_output("[ServerLifecycle] Falha no taskkill: " + stopper.errorString() + " " + output)
            return False

    if not _wait_finished(process, 3000):
        return False

    control.starting = False
    control.stopping = False
    control.available = False
    return True


def resume_status_monitor(control):
    control._closing = False
    # A failed shutdown can leave taskkill active; let normal callbacks finish it.
    if control.stop_process.state() == QProcess.NotRunning:
        control.stopping = False
    control.timer.start()
    control.check_status()
    control._update_buttons()
