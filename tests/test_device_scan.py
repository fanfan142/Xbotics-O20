from __future__ import annotations

from pathlib import Path

from xbotics_o20 import device_scan


def _write_usb_device(root: Path, name: str, *, busnum: str, devnum: str) -> None:
    item = root / name
    item.mkdir(parents=True)
    (item / "idVendor").write_text("a8fa\n", encoding="utf-8")
    (item / "idProduct").write_text("8598\n", encoding="utf-8")
    (item / "product").write_text("CANFD adapter\n", encoding="utf-8")
    (item / "manufacturer").write_text("Xbotics\n", encoding="utf-8")
    (item / "busnum").write_text(busnum, encoding="utf-8")
    (item / "devnum").write_text(devnum, encoding="utf-8")


def test_scan_sys_usb_skips_dev_path_when_busnum_or_devnum_is_missing(tmp_path, monkeypatch) -> None:
    sys_root = tmp_path / "sys"
    _write_usb_device(sys_root, "1-1", busnum="", devnum="004")
    _write_usb_device(sys_root, "1-2", busnum="2", devnum="7")
    dev_node = tmp_path / "dev" / "002" / "007"
    dev_node.parent.mkdir(parents=True)
    dev_node.write_bytes(b"")
    real_path = Path

    def fake_path(value):
        if str(value) == "/sys/bus/usb/devices":
            return sys_root
        if str(value) == "/dev/bus/usb":
            return tmp_path / "dev"
        return real_path(value)

    monkeypatch.setattr(device_scan, "Path", fake_path)

    devices = device_scan.scan_sys_usb()

    assert [item["path"] for item in devices] == [str(sys_root / "1-1"), str(sys_root / "1-2")]
    assert "dev_path" not in devices[0]
    assert devices[1]["dev_path"] == str(dev_node)
    assert devices[1]["id_vendor"] == "a8fa"
    assert devices[1]["writable"] in {"True", "False"}
