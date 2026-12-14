#!/usr/bin/env python3
"""Observe the actual application tray tooltip through an isolated D-Bus watcher."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from gi.repository import Gio, GLib

EXPECTED = "7.0.0.3-naridal"
WATCHER = "org.kde.StatusNotifierWatcher"
INTERFACE = """
<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
</interface></node>
"""


def main():
    build = str(Path(sys.argv[1]).resolve(strict=True))
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                  "org.freedesktop.DBus", "RequestName",
                  GLib.Variant("(su)", (WATCHER, 0)), None,
                  Gio.DBusCallFlags.NONE, 5000, None)
    items = []

    def method(connection, sender, path, interface, name, parameters, invocation):
        if name == "RegisterStatusNotifierItem":
            address = parameters.unpack()[0]
            items.append((sender, address) if address.startswith("/")
                         else (address, "/StatusNotifierItem"))
        invocation.return_value(None)

    def get_property(connection, sender, path, interface, name):
        return {
            "IsStatusNotifierHostRegistered": GLib.Variant("b", True),
            "RegisteredStatusNotifierItems": GLib.Variant("as", []),
            "ProtocolVersion": GLib.Variant("i", 0),
        }[name]

    registration = bus.register_object("/StatusNotifierWatcher",
                                      Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0],
                                      method, get_property, None)
    context = GLib.MainContext.default()
    with tempfile.TemporaryDirectory(prefix="megasync-tray-version-") as directory:
        command = [
            "flatpak", "build", "--runtime", "--readonly", "--socket=x11",
            "--env=QT_QPA_PLATFORM=xcb",
            "--env=QT_QPA_PLATFORMTHEME=xdgdesktopportal",
            "--env=XDG_CONFIG_HOME=/tmp/megasync-tray-config",
            "--env=XDG_CACHE_HOME=/tmp/megasync-tray-cache",
            "--env=XDG_DATA_HOME=/tmp/megasync-tray-data",
            build, "/app/bin/megasync", "--debug",
        ]
        log_path = Path(directory) / "application.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            try:
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline:
                    while context.pending():
                        context.iteration(False)
                    if process.poll() is not None:
                        raise RuntimeError(f"Application exited with status {process.returncode}")
                    for service, path in items:
                        tooltip = bus.call_sync(
                            service, path, "org.freedesktop.DBus.Properties", "Get",
                            GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "ToolTip")),
                            None, Gio.DBusCallFlags.NONE, 5000, None,
                        ).unpack()[0]
                        text = "\n".join((tooltip[2], tooltip[3]))
                        print(f"Observed tray tooltip: {text!r}", flush=True)
                        if EXPECTED in text:
                            print("PASS: actual exported tray tooltip shows " + EXPECTED)
                            return
                    time.sleep(0.1)
                raise RuntimeError("No matching actual tray tooltip was exported")
            finally:
                os.killpg(process.pid, 15) if process.poll() is None else None
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, 9)
                    process.wait()
                print(log_path.read_text(), flush=True)
                bus.unregister_object(registration)


if __name__ == "__main__":
    main()
