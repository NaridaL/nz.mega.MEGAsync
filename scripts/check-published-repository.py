#!/usr/bin/env python3
"""Verify anonymous enumeration and AppStream search against the live signed remote."""

import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

APP_ID = "nz.mega.MEGAsync"
APP_REF = f"app/{APP_ID}/x86_64/test"
REMOTE_URL = "https://naridal.github.io/nz.mega.MEGAsync/megasync.flatpakrepo"


def run(*args, env):
    result = subprocess.run(args, env=env, check=True, text=True,
                            stdout=subprocess.PIPE)
    print(result.stdout, end="", flush=True)
    return result.stdout


def main():
    with tempfile.TemporaryDirectory(prefix="megasync-live-remote-") as directory:
        root = Path(directory)
        env = os.environ | {
            "FLATPAK_USER_DIR": str(root / "installation"),
            "XDG_CACHE_HOME": str(root / "cache"),
            "XDG_DATA_HOME": str(root / "data"),
        }
        run("flatpak", "remote-add", "--user", "naridal-megasync", REMOTE_URL, env=env)
        repo = root / "installation/repo"
        run("ostree", f"--repo={repo}", "config", "set",
            'remote "naridal-megasync".gpg-verify-summary', "true", env=env)
        refs = run("flatpak", "remote-ls", "--user", "--app", "--arch=x86_64",
                   "--columns=ref", "naridal-megasync", env=env).splitlines()
        if APP_REF not in refs:
            raise RuntimeError(f"Live remote does not enumerate {APP_REF}")
        run("flatpak", "update", "--user", "--appstream", "naridal-megasync", env=env)
        results = run("flatpak", "search", "--user", "--arch=x86_64",
                      "--columns=application,branch,remotes", APP_ID, env=env)
        if not any(line.split() == [APP_ID, "test", "naridal-megasync"]
                   for line in results.splitlines()):
            raise RuntimeError("Live AppStream search does not expose the test application")
        for ref, filename in (("appstream2/x86_64", "appstream.xml"),
                              ("appstream/x86_64", "appstream.xml.gz")):
            run("ostree", f"--repo={repo}", "pull", "naridal-megasync", ref, env=env)
            data = subprocess.check_output(
                ["ostree", f"--repo={repo}", "cat", f"naridal-megasync:{ref}", filename],
                env=env,
            )
            if filename.endswith(".gz"):
                import gzip
                data = gzip.decompress(data)
            catalog = ET.fromstring(data)
            component = next((item for item in catalog.findall("component")
                              if item.findtext("id") == APP_ID), None)
            if component is None:
                raise RuntimeError(f"{ref} lacks the application component")
            if component.findtext("launchable[@type='desktop-id']") != APP_ID + ".desktop":
                raise RuntimeError(f"{ref} has an incorrect desktop launchable")
            if component.findtext("bundle[@type='flatpak']") != APP_REF:
                raise RuntimeError(f"{ref} has an incorrect Flatpak ref")
            print(f"Verified signed live {ref}: component, desktop ID and bundle ref.")
        print("PASS: anonymous fresh client enumerates and searches MEGAsync/test "
              "from the live signed Pages repository.")


if __name__ == "__main__":
    main()
