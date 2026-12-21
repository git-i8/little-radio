"""Install the bundled custom integration without editing any HA settings."""
import hashlib
import json
import logging
from pathlib import Path
import shutil
import tempfile

LOG = logging.getLogger("little_radio.install")
DOMAIN = "little_radio"
MARKER = ".little_radio_managed.json"
CONFIG = Path("/homeassistant")
BUNDLE = Path("/bundled_integration/little_radio")
OPTIONS = Path("/data/options.json")


class InstallError(RuntimeError):
    """Installation is unsafe or needs the owner's attention."""


def validate_dir(path):
    if path.is_symlink() or not path.is_dir():
        raise InstallError(f"Expected a real directory: {path.name}")


def fingerprints(path):
    """Identifies source files, refusing symbolic links and unexpected special files."""
    validate_dir(path)
    result = {}
    for child in sorted(path.rglob("*")):
        if child.is_symlink():
            raise InstallError("Symbolic link in Little Radio folder; no changes made.")
        if child.is_dir():
            continue
        if not child.is_file():
            raise InstallError("Unexpected special file in Little Radio folder.")
        rel = child.relative_to(path)
        if str(rel) == MARKER or "__pycache__" in rel.parts and child.suffix == ".pyc":
            continue
        result[rel.as_posix()] = hashlib.sha256(child.read_bytes()).hexdigest()
    return result


def manifest_version(path):
    try:
        manifest = json.loads((path / "manifest.json").read_text())
        if manifest["domain"] != DOMAIN:
            raise ValueError()
        version = tuple(int(s) for s in manifest["version"].split("."))
        if len(version) != 3:
            raise ValueError()
        return version
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise InstallError("Invalid Little Radio integration manifest.") from exc


def install(config=CONFIG, source=BUNDLE):
    validate_dir(config)
    files = fingerprints(source)
    version = manifest_version(source)
    parent = config / "custom_components"
    if not parent.exists() and not parent.is_symlink():
        parent.mkdir(mode=0o755)
    validate_dir(parent)
    dest = parent / DOMAIN

    exists = dest.exists() or dest.is_symlink()
    if exists:
        current = fingerprints(dest)
        # An identical unmanaged copy needs no change; don't claim ownership.
        if current == files:
            return "unchanged"
        marker = dest / MARKER
        if not marker.is_file():
            raise InstallError("An independently installed Little Radio integration already exists. Remove its files via its original installer, or disable bundled integration management in app Configuration.")
        try:
            recorded = json.loads(marker.read_text())
        except (ValueError, OSError) as exc:
            raise InstallError("Invalid Little Radio management marker; no files changed.") from exc
        if recorded != {"domain": DOMAIN, "files": current}:
            raise InstallError("Little Radio files were modified outside the app; no files changed.")
        if manifest_version(dest) >= version:
            raise InstallError("Refusing to replace an equal or newer integration with different files.")

    # A private staging directory on the same filesystem supports atomic renames.
    # Keep the previous integration until the new directory is in place.
    work = Path(tempfile.mkdtemp(prefix=".little-radio-install-", dir=parent))
    previous = work / "previous"
    staged = work / "new"
    try:
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (staged / MARKER).write_text(json.dumps({"domain": DOMAIN, "files": files}, sort_keys=True))
        if fingerprints(staged) != files:
            raise InstallError("Bundled files did not pass verification.")
        if exists:
            dest.rename(previous)
        try:
            staged.rename(dest)
        except BaseException:
            if exists and previous.exists() and not dest.exists():
                previous.rename(dest)
            raise
        if exists:
            shutil.rmtree(previous)
        return "updated" if exists else "installed"
    finally:
        # If interrupted during replacement, preserve the old copy as a recovery
        # directory instead of deleting it.
        if not previous.exists():
            shutil.rmtree(work, ignore_errors=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    options = json.loads(OPTIONS.read_text())
    if not options.get("install_integration", True):
        LOG.info("Bundled integration management disabled in Configuration.")
        return
    try:
        state = install()
    except (InstallError, OSError) as exc:
        LOG.error("Little Radio integration installation skipped: %s", exc)
        LOG.warning("Audio engine will still start. See Documentation for resolving an existing installation.")
        return
    if state == "unchanged":
        LOG.info("Little Radio integration files are already present.")
    else:
        LOG.info("Little Radio integration %s. Restart Home Assistant Core (not just the app) to load these files, then configure the discovered Little Radio device.", state)


if __name__ == "__main__":
    main()
