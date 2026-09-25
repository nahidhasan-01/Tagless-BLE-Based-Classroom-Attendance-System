"""Download verified Android build tools into this project only."""
from pathlib import Path
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".android-tools"
def fetch(url):
    with urllib.request.urlopen(url, timeout=90) as response:
        return response.read()
def download(url, name, checksum, algorithm="sha256"):
    target = TOOLS / name
    print("Downloading " + name, flush=True)
    digest = hashlib.new(algorithm)
    with urllib.request.urlopen(url, timeout=120) as response, target.open("wb") as output:
        while block := response.read(1024 * 1024):
            output.write(block)
            digest.update(block)
    if digest.hexdigest().lower() != checksum.lower():
        raise RuntimeError("Checksum failed: " + name)
    return target
def extract(archive, destination, strip_prefix=False):
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(archive) as package:
        for member in package.infolist():
            parts = Path(member.filename).parts
            if strip_prefix:
                parts = parts[1:]
            if not parts:
                continue
            target = root.joinpath(*parts).resolve()
            if not target.is_relative_to(root):
                raise RuntimeError("Archive path escaped destination")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with package.open(member) as source, target.open("wb") as output:
                    while block := source.read(1024 * 1024):
                        output.write(block)
    archive.unlink()
def main():
    TOOLS.mkdir(exist_ok=True)
    java = TOOLS / "jdk" / "bin" / "java.exe"
    if not java.exists():
        url = "https://aka.ms/download-jdk/microsoft-jdk-21-windows-x64.zip"
        checksum = fetch(url + ".sha256sum.txt").decode().strip().split()[0]
        archive = download(url, "jdk.zip", checksum)
        extract(archive, TOOLS / "jdk", True)
    if not (TOOLS / "gradle-8.13" / "bin" / "gradle.bat").exists():
        checksum = fetch("https://services.gradle.org/distributions/gradle-8.13-bin.zip.sha256").decode().strip()
        archive = download("https://services.gradle.org/distributions/gradle-8.13-bin.zip", "gradle.zip", checksum)
        extract(archive, TOOLS)
    sdk = TOOLS / "sdk"
    if not (sdk / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat").exists():
        repository = ET.fromstring(fetch("https://dl.google.com/android/repository/repository2-1.xml"))
        for package in repository.findall("remotePackage"):
            if package.attrib.get("path") == "cmdline-tools;latest":
                for archive in package.findall("./archives/archive"):
                    if archive.findtext("host-os") == "windows":
                        complete = archive.find("complete")
                        archive_path = download("https://dl.google.com/android/repository/" + complete.findtext("url"), "android-tools.zip", complete.findtext("checksum"), "sha1")
                        extract(archive_path, sdk / "cmdline-tools" / "latest", True)
                        break
                break
        else:
            raise RuntimeError("Windows Android command-line tools not found")
    print("Verified Java, Gradle and Android command-line tools are ready.", flush=True)
if __name__ == "__main__":
    main()

