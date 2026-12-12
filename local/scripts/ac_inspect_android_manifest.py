"""Read the shipped binary Android manifest without unpacking game assets."""
from __future__ import annotations

import json
import struct
import zipfile
from ac_inspect_proxy_dex import APK, OUT


def read_manifest(data: bytes) -> dict:
    strings, stack, elements = [], [], []
    if struct.unpack_from("<HHI", data) != (3, 8, len(data)):
        raise ValueError("Unexpected Android binary XML header")
    position = 8
    while position < len(data):
        kind, header, size = struct.unpack_from("<HHI", data, position)
        if size < header or header < 8 or position + size > len(data):
            raise ValueError("Manifest chunk exceeds the XML buffer")
        if kind == 1:
            count, styles, flags, start, style_start = struct.unpack_from("<5I", data, position + 8)
            if count > size // 4:
                raise ValueError("Invalid manifest string count")
            for index in range(count):
                offset = struct.unpack_from("<I", data, position + header + index * 4)[0]
                cursor = position + start + offset
                if flags & 0x100:
                    def length8(cursor):
                        value = data[cursor]
                        return (((value & 127) << 8) | data[cursor + 1], cursor + 2) if value & 128 else (value, cursor + 1)
                    _, cursor = length8(cursor)
                    length, cursor = length8(cursor)
                    strings.append(data[cursor:cursor + length].decode("utf-8"))
                else:
                    length = struct.unpack_from("<H", data, cursor)[0]
                    cursor += 2
                    if length & 0x8000:
                        length = ((length & 0x7FFF) << 16) | struct.unpack_from("<H", data, cursor)[0]
                        cursor += 2
                    strings.append(data[cursor:cursor + length * 2].decode("utf-16-le"))
        elif kind == 0x102:
            extension = position + 16
            namespace, name, attr_start, attr_size, count = struct.unpack_from("<IIHHH", data, extension)
            tag = strings[name]
            attrs = {}
            for index in range(count):
                at = extension + attr_start + index * attr_size
                if attr_size < 20 or at + 20 > position + size:
                    raise ValueError("Manifest attribute exceeds the node")
                ns, key, raw, value_size, reserved, value_type, value = struct.unpack_from("<IIIHBBI", data, at)
                if value_type == 3:
                    decoded = strings[value]
                elif value_type == 0x12:
                    decoded = bool(value)
                elif value_type in {0x10, 0x11}:
                    decoded = value
                elif value_type in {1, 2}:
                    decoded = {"resource_reference": hex(value), "type": value_type}
                elif raw != 0xFFFFFFFF:
                    decoded = strings[raw]
                else:
                    decoded = {"type": value_type, "data": hex(value)}
                attrs[strings[key]] = decoded
            elements.append({"path": stack.copy(), "tag": tag, "attributes": attrs})
            stack.append(tag)
        elif kind == 0x103:
            if not stack:
                raise ValueError("Unbalanced manifest XML")
            stack.pop()
        position += size
    if stack:
        raise ValueError("Incomplete manifest XML")
    manifest = next(e for e in elements if e["tag"] == "manifest")
    application = next(e for e in elements if e["tag"] == "application")
    metadata = {e["attributes"]["name"]: e["attributes"].get("value", e["attributes"].get("resource"))
                for e in elements if e["tag"] == "meta-data" and e["path"] == ["manifest", "application"]}
    return {"package": manifest["attributes"]["package"], "application": application["attributes"],
            "application_metadata": metadata, "elements": elements}


def main() -> None:
    with zipfile.ZipFile(APK) as archive:
        result = read_manifest(archive.read("AndroidManifest.xml"))
    if result["package"] != "com.com2us.acefishing.normal.freefull.google.global.android.common":
        raise ValueError("Manifest package does not match the captured game")
    (OUT / "apk-manifest-analysis.private.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"package": result["package"], "application_class": result["application"].get("name"),
                      "appguard_metadata_names": [key for key in result["application_metadata"] if "appguard" in key.lower()],
                      "dex_protection_setting": result["application_metadata"].get("AppGuardDexOptz")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
