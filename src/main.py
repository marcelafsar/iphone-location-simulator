"""
Marcel Location Simulator
Premium iPhone GPS Location Simulator for Windows
Created by Marcel Afsar
"""

import sys
import os
import atexit
import signal
import subprocess
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QFont
from PyQt6.QtCore import QTimer

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from utils.logger import setup_logger
from utils.config_manager import ConfigManager
from gui.main_window import MainWindow
from utils.pmd3 import pmd3_base


# Global reference so atexit/signal handlers can reach it
_main_window = None
_cleanup_done = False

# PowerShell script that stops leftover `simulate-location play` processes.
# `wmic` is not installed by default on new Windows 11 versions.
# The script skips its own process, because its command line also has the pattern.
_WIN_KILL_PS = (
    "Get-CimInstance Win32_Process | "
    "Where-Object { $_.CommandLine -like '*simulate-location*play*' -and $_.ProcessId -ne $PID } | "
    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }"
)


def _kill_location_processes() -> list:
    """Stop all `simulate-location play` processes. Returns the stopped PIDs on Windows."""
    if sys.platform == "win32":
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WIN_KILL_PS],
            capture_output=True, text=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        return [line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()]
    subprocess.run(
        ["pkill", "-f", "simulate-location.*play"],
        capture_output=True, timeout=5
    )
    return []


def _cleanup_orphan_processes():
    """
    Kill any pymobiledevice3 simulate-location processes left over from a
    previous crashed/force-quit session.  This prevents GPS jitter caused by
    two competing location injectors running simultaneously.
    """
    try:
        pids = _kill_location_processes()
        for pid in pids:
            print(f"[Startup Cleanup] Killed orphaned simulate-location process PID {pid}")
        print("[Startup Cleanup] Cleaned up orphaned location processes")
    except Exception as e:
        # Not critical — just log and continue
        print(f"[Startup Cleanup] Could not scan for orphans: {e}")


def _clear_stale_simulation():
    """
    Attempt to send a simulate-location clear command via the tunneld.
    This restores the phone's real GPS if it was left in a spoofed state
    by a previous crash.  Runs silently — failure is fine (phone may not
    be plugged in yet).
    """
    import socket
    try:
        # Quick check if tunneld is even running
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.5)
        if sock.connect_ex(('127.0.0.1', 49151)) != 0:
            sock.close()
            return  # tunneld not running, nothing to clear
        sock.close()

        # Query tunneld for connected devices
        import requests as _req
        resp = _req.get("http://127.0.0.1:49151/", timeout=3)
        tunnels = resp.json()
        if not tunnels:
            return

        # Pick the first tunnel
        for udid, entries in tunnels.items():
            # tunneld returns a list of tunnels for each device
            info = entries[0] if isinstance(entries, list) and entries else entries
            if not isinstance(info, dict):
                break
            addr = info.get("tunnel-address") or info.get("address")
            port = info.get("tunnel-port") or info.get("port")
            if addr and port:
                cmd = [
                    *pmd3_base(), "developer", "dvt",
                    "simulate-location", "clear",
                    "--rsd", str(addr), str(port)
                ]
                subprocess.run(
                    cmd, capture_output=True, timeout=8,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                )
                print(f"[Startup Cleanup] Cleared stale GPS simulation on device {udid[:8]}...")
            break  # only first device
    except Exception:
        pass  # silent — phone might not be connected


def _emergency_cleanup(*args):
    """
    Last-resort cleanup invoked by atexit or OS signal.
    Kills any simulate-location play processes so the phone reverts to real GPS.
    """
    global _cleanup_done
    if _cleanup_done:
        return
    _cleanup_done = True

    try:
        config = ConfigManager()
        is_frozen = config.get('features.is_frozen', False)
    except Exception:
        is_frozen = False

    try:
        _kill_location_processes()
    except Exception:
        pass

    # Also try to clear the simulation on the device if not frozen
    if not is_frozen:
        try:
            _clear_stale_simulation()
        except Exception:
            pass


def _on_signal(signum, frame):
    """Ctrl+C / SIGTERM: clean up the phone, then close the application."""
    _emergency_cleanup()
    app = QApplication.instance()
    if app is not None:
        app.quit()
    else:
        sys.exit(0)


def main():
    """Application entry point"""
    
    # Initialize logger
    logger = setup_logger()
    logger.info("Starting Marcel Location Simulator...")

    # Load configuration first
    config = ConfigManager()
    is_frozen = config.get('features.is_frozen', False)

    # --- Phase 0: Clean up leftovers from any previous crash ---
    logger.info("Checking for orphaned processes from previous session...")
    _cleanup_orphan_processes()
    
    if not is_frozen:
        _clear_stale_simulation()
    else:
        logger.info("Device is marked as FROZEN. Skipping automatic startup GPS clear.")

    # Register safety nets so force-quit still cleans up the phone
    atexit.register(_emergency_cleanup)
    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)
    
    try:
        logger.info(f"Config loaded: {config.get('app.name')} v{config.get('app.version')}")
        
        # Initialize Qt Application
        app = QApplication(sys.argv)
        app.setApplicationName("Marcel Location Simulator")
        app.setApplicationVersion(config.get('app.version'))
        app.setOrganizationName("Marcel Afsar")
        
        # Set default font
        font = QFont("Segoe UI", 10)
        app.setFont(font)
        
        # Create and show main window
        global _main_window
        _main_window = MainWindow()
        _main_window.show()
        
        logger.info("Application started successfully")

        # Qt's event loop blocks Python signal handlers. A short timer
        # gives Python a chance to run them (Ctrl+C, SIGTERM).
        signal_timer = QTimer()
        signal_timer.timeout.connect(lambda: None)
        signal_timer.start(250)
        
        # Start event loop
        sys.exit(app.exec())
        
    except Exception as e:
        logger.error(f"Application startup error: {e}", exc_info=True)
        _emergency_cleanup()
        sys.exit(1)


if __name__ == "__main__":
    main()