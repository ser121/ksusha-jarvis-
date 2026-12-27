"""Synthetic neutral triangle only. No user model or actual image decoding."""
import copy
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest

from avatar.preflight import inspect_glb, read_glb, Rejected


def fixture():
    binary=struct.pack("<9f3H",0,0,0,1,0,0,0,1,0,0,1,2)
    doc={"asset":{"version":"2.0"},"buffers":[{"byteLength":len(binary)}],
         "bufferViews":[{"buffer":0,"byteOffset":0,"byteLength":36},
                        {"buffer":0,"byteOffset":36,"byteLength":6}],
         "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3"},
                      {"bufferView":1,"componentType":5123,"count":3,"type":"SCALAR"}],
         "meshes":[{"primitives":[{"attributes":{"POSITION":0},"indices":1}]}],
         "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0}
    return doc,binary


def pack(doc,binary,raw_json=None):
    raw_json=json.dumps(doc,separators=(",",":")).encode() if raw_json is None else raw_json
    raw_json+=b" "*(-len(raw_json)%4);binary+=b"\x00"*(-len(binary)%4)
    chunks=struct.pack("<I4s",len(raw_json),b"JSON")+raw_json+struct.pack("<I4s",len(binary),b"BIN\x00")+binary
    return struct.pack("<4sII",b"glTF",2,12+len(chunks))+chunks


class PreflightTests(unittest.TestCase):
    def test_synthetic_glb_report_not_approval(self):
        doc,bin=fixture();raw=pack(doc,bin);result=inspect_glb(raw)
        self.assertEqual(result["triangles_instanced"],1);self.assertEqual(result["draw_calls_instanced"],1)
        self.assertEqual(result["bytes"],len(raw))
        self.assertTrue(result["preflight_only"])
        self.assertFalse(result["renderer_approved"]);self.assertFalse(result["rig_verified"])

    def test_headers_chunk_bounds_and_duplicate_or_nonfinite_json(self):
        doc,bin=fixture();raw=pack(doc,bin)
        for bad in (raw[:-1],b"bad!"+raw[4:],raw[:4]+struct.pack("<I",1)+raw[8:],
                    raw[:12]+struct.pack("<I",0xffffffff)+raw[16:],raw+b"\x00"*4):
            with self.assertRaises(Rejected):inspect_glb(bad)
        text=json.dumps(doc).encode()
        for bad in (text[:-1]+b',"asset":{"version":"2.0"}}',text[:-1]+b',"x":1e999}',
                    text[:-1]+b',"x":NaN}'):
            with self.assertRaises(ValueError):inspect_glb(pack(doc,bin,bad))

    def test_external_uri_all_forms_and_extensions_rejected(self):
        doc,bin=fixture()
        for uri in ("https://example.invalid/x.bin","../asset.bin","file:///tmp/x","data:bad"):
            candidate=copy.deepcopy(doc);candidate["buffers"][0]["uri"]=uri
            with self.assertRaises(Rejected):inspect_glb(pack(candidate,bin))
        for key in ("extensionsUsed","extensionsRequired","extensions"):
            candidate=copy.deepcopy(doc);candidate[key]=["KHR_draco_mesh_compression"]
            with self.assertRaises(Rejected):inspect_glb(pack(candidate,bin))

    def test_accessor_bounds_false_indices_and_nonfinite_binary(self):
        doc,bin=fixture()
        for mutate in (lambda d:d["accessors"][0].update(count=9999),
                       lambda d:d["accessors"][0].update(byteOffset=1),
                       lambda d:d["accessors"][0].update(sparse={}),
                       lambda d:d["meshes"][0]["primitives"][0].update(mode=1)):
            candidate=copy.deepcopy(doc);mutate(candidate)
            with self.assertRaises(Rejected):inspect_glb(pack(candidate,bin))
        with self.assertRaises(Rejected):inspect_glb(pack(doc,bin[:-2]+struct.pack("<H",3)))
        with self.assertRaises(Rejected):inspect_glb(pack(doc,struct.pack("<f",float("nan"))+bin[4:]))

    def test_instance_budget_hierarchy_and_joint_limit(self):
        doc,bin=fixture()
        candidate=copy.deepcopy(doc);candidate["nodes"]=[{"mesh":0} for _ in range(16)]
        candidate["scenes"][0]["nodes"]=list(range(16))
        with self.assertRaisesRegex(Rejected,"instance_budget"):inspect_glb(pack(candidate,bin))
        candidate["nodes"]=[{"mesh":0,"children":[1]},{"children":[0]}]
        candidate["scenes"][0]["nodes"]=[0]
        with self.assertRaises(Rejected):inspect_glb(pack(candidate,bin))
        candidate=copy.deepcopy(doc);candidate["skins"]=[{"joints":[0]*81}]
        with self.assertRaises(Rejected):inspect_glb(pack(candidate,bin))

    def test_png_dimensions_preflight_no_decoding(self):
        doc,bin=fixture()
        # A synthetic IHDR header, not a valid or decoded PNG.
        header=b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"+struct.pack(">II",2048,1024)+b"\x00"*9
        doc["bufferViews"].append({"buffer":0,"byteOffset":len(bin),"byteLength":len(header)})
        doc["images"]=[{"bufferView":2,"mimeType":"image/png"}]
        doc["buffers"][0]["byteLength"]=len(bin)+len(header)
        with self.assertRaisesRegex(Rejected,"texture_edge"):inspect_glb(pack(doc,bin+header))
        self.assertEqual(inspect_glb(pack(doc,bin+header),"balanced")["images"],1)
        doc["images"][0]["mimeType"]="image/jpeg"
        with self.assertRaises(Rejected):inspect_glb(pack(doc,bin+header),"balanced")

    def test_file_bounded_and_no_symlink_fifo_or_writes(self):
        doc,bin=fixture();raw=pack(doc,bin)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"fixture.glb";path.write_bytes(raw)
            self.assertEqual(read_glb(path,"economy")["bytes"],len(raw));self.assertEqual(path.read_bytes(),raw)
            alias=path.with_name("alias");alias.symlink_to(path)
            with self.assertRaises((Rejected,OSError)):read_glb(alias,"economy")
            fifo=path.with_name("fifo");os.mkfifo(fifo)
            with self.assertRaises((Rejected,OSError)):read_glb(fifo,"economy")
