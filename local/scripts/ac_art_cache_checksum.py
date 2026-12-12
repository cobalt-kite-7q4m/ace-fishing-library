"""ART checksums, following Android 9 CompactDexFile::CalculateChecksum.

Primary source: platform/art android-9.0.0_r1,
libdexfile/dex/compact_dex_file.cc and dex_file.cc, saved under research/.
"""
import re
import struct
import zlib


def inspect(data):
    rows=[]
    for hit in re.finditer(rb'cdex0[0-9]{2}\x00',data):
        offset=hit.start();size,header=struct.unpack_from('<II',data,offset+32)
        data_size,data_offset=struct.unpack_from('<II',data,offset+104)
        if header!=136 or size<header or offset+size>len(data) or offset+data_offset+data_size>len(data):
            raise ValueError('Compact DEX section bounds do not match Android 9 format')
        temp=bytearray(data[offset:offset+header]);temp[8:12]=bytes(4);temp[104:112]=bytes(8)
        checksum=zlib.adler32(temp)
        checksum=((checksum*31)&0xffffffff)^zlib.adler32(data[offset+header:offset+size])
        checksum=((checksum*31)&0xffffffff)^zlib.adler32(data[offset+data_offset:offset+data_offset+data_size])
        previous=struct.unpack_from('<I',data,offset+8)[0]
        rows.append({'dex_offset':offset,'checksum_offset':offset+8,'stored':previous,'computed':checksum,'match':previous==checksum})
    return rows


def refresh(data):
    rows=inspect(data)
    if not rows:
        for hit in re.finditer(rb'dex\n0[0-9]{2}\x00',data):
            o=hit.start();size=struct.unpack_from('<I',data,o+32)[0]
            if size<112 or o+size>len(data):raise ValueError('Standard DEX bounds invalid')
            rows.append({'dex_offset':o,'checksum_offset':o+8,'stored':struct.unpack_from('<I',data,o+8)[0],
                         'computed':zlib.adler32(data[o+12:o+size])})
    for row in rows:struct.pack_into('<I',data,row['checksum_offset'],row['computed'])
    return rows


if __name__=='__main__':
    import json,sys
    from pathlib import Path
    rows=inspect(Path(sys.argv[1]).read_bytes())
    print(json.dumps({'dex_sections':len(rows),'all_original_checksums_match':bool(rows) and all(x['match'] for x in rows),'checksums':rows}))
