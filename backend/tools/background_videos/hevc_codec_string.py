"""Prints the RFC 6381 codec string (e.g. hvc1.2.4.L150.90) of the first HEVC track in an MP4, from its hvcC box.

Usage: python3 -I hevc_codec_string.py <file.mp4>
"""
import sys


def codec_string(data: bytes, sample_entry: str = "hvc1") -> str:
    at = data.index(b"hvcC") + 4
    profile_byte = data[at + 1]
    profile_space = profile_byte >> 6
    tier_flag = (profile_byte >> 5) & 1
    profile_idc = profile_byte & 0x1F
    compat = int.from_bytes(data[at + 2:at + 6], "big")
    constraints = data[at + 6:at + 12]
    level_idc = data[at + 12]

    reversed_compat = int(f"{compat:032b}"[::-1], 2)
    space = "" if profile_space == 0 else "ABC"[profile_space - 1]
    parts = [sample_entry, f"{space}{profile_idc}", f"{reversed_compat:X}", f"{'HL'[tier_flag == 0]}{level_idc}"]
    trimmed = constraints.rstrip(b"\x00")
    parts += [f"{byte:X}" for byte in trimmed]
    return ".".join(parts)


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as file:
        head = file.read(4096)
    print(codec_string(head))
