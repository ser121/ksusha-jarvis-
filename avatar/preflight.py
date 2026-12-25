"""Narrow offline GLB v2 preflight, not a full Khronos/model/renderer validator.

No network, extraction, decoding or writes. Reject unsupported features rather
than guessing. No actual user asset is used by tests.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import struct

PROFILE = json.loads(Path(__file__).with_name("profile.json").read_text())
JSON_MAX = 1024 * 1024
COMPONENTS = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
WIDTHS = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}
MAX_ARRAY = 4096
MAX_NODES = 256


class Rejected(ValueError):
    """Fixed diagnostic codes only; no model content or path in output."""


def need(condition, reason):
    if not condition:
        raise Rejected(reason)


def integer(value, minimum=0, maximum=None):
    need(type(value) is int and value >= minimum and (maximum is None or value <= maximum),
         "integer_out_of_bounds")
    return value


def array(value, maximum=MAX_ARRAY):
    need(type(value) is list and len(value)<=maximum, "array_out_of_bounds")
    return value


def mapping(value):
    need(type(value) is dict, "object_required")
    return value


def reference(value, sequence):
    return sequence[integer(value, 0, len(sequence)-1)]


def _pairs(pairs):
    result = {}
    for key,value in pairs:
        need(key not in result, "duplicate_json_key")
        result[key]=value
    return result


def _constant(_):
    raise Rejected("nonfinite_json")


def _walk(value):
    # All URI forms are unsupported by this first self-contained subset,
    # including metadata URIs. No extension payloads are interpreted.
    remaining=50000
    def visit(node, depth):
        nonlocal remaining
        remaining-=1
        need(remaining>=0 and depth<=48,"json_complexity")
        if type(node) is dict:
            need("uri" not in node, "external_or_embedded_uri")
            need("extensions" not in node, "unsupported_extensions")
            for key, child in node.items():
                need(not any(0xD800<=ord(ch)<=0xDFFF for ch in key),"invalid_unicode")
                if key in ("extensionsUsed","extensionsRequired"):
                    need(child==[],"unsupported_extensions")
                visit(child,depth+1)
        elif type(node) is list:
            need(len(node)<=MAX_ARRAY,"array_out_of_bounds")
            for child in node: visit(child,depth+1)
        elif type(node) is float:
            need(math.isfinite(node),"nonfinite_json")
        elif type(node) is str:
            need(not any(0xD800<=ord(ch)<=0xDFFF for ch in node),"invalid_unicode")
    visit(value,0)


def parse_glb(raw, limit):
    need(type(raw) is bytes and 20<=len(raw)<=limit, "glb_size")
    magic,version,length=struct.unpack_from("<4sII",raw,0)
    need(magic==b"glTF" and version==2 and length==len(raw),"glb_header")
    chunks=[]
    offset=12
    while offset<len(raw):
        need(len(chunks)<2 and offset+8<=len(raw),"glb_chunks")
        size,kind=struct.unpack_from("<I4s",raw,offset)
        offset+=8
        need(size>0 and size%4==0 and offset+size<=len(raw),"glb_chunk_length")
        chunks.append((kind,memoryview(raw)[offset:offset+size]))
        offset+=size
    need(len(chunks)==2 and chunks[0][0]==b"JSON" and chunks[1][0]==b"BIN\x00","glb_json_bin_order")
    need(len(chunks[0][1])<=JSON_MAX,"json_size")
    try:
        document=json.loads(bytes(chunks[0][1]).decode("utf-8"), object_pairs_hook=_pairs,
                            parse_constant=_constant)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as error:
        raise Rejected("invalid_json") from error
    _walk(document)
    return mapping(document),chunks[1][1]


def _png_dimensions(payload):
    # Inspect only the signature and IHDR dimensions; never decode PNG.
    need(len(payload)>=33 and bytes(payload[:8])==b"\x89PNG\r\n\x1a\n" and
         bytes(payload[8:16])==b"\x00\x00\x00\x0dIHDR","png_header")
    width,height=struct.unpack_from(">II",payload,16)
    need(width>0 and height>0,"png_dimensions")
    return width,height


def inspect_glb(raw, tier="economy"):
    need(tier in PROFILE["mobile"],"unknown_profile")
    target=PROFILE["mobile"][tier]
    doc,binary=parse_glb(raw,target["max_download_bytes"])
    asset=mapping(doc.get("asset"))
    need(asset.get("version")=="2.0" and asset.get("minVersion","2.0")=="2.0","asset_version")
    buffers=array(doc.get("buffers"),1)
    need(len(buffers)==1,"one_embedded_buffer")
    size=integer(mapping(buffers[0]).get("byteLength"),1,len(binary))
    need(len(binary)-size<=3 and not any(binary[size:]),"bin_padding")
    binary=binary[:size]

    views=[]
    for entry in array(doc.get("bufferViews",[])):
        view=mapping(entry)
        need(integer(view.get("buffer"),0,0)==0,"buffer_index")
        start=integer(view.get("byteOffset",0),0,size)
        length=integer(view.get("byteLength"),1,size-start)
        stride=view.get("byteStride")
        if stride is not None:
            need(integer(stride,4,252)%4==0,"buffer_stride")
        views.append((start,length,stride))

    accessors=[]
    for entry in array(doc.get("accessors",[])):
        a=mapping(entry)
        need("sparse" not in a,"unsupported_sparse_accessor")
        start,length,stride=reference(a.get("bufferView"),views)
        component=a.get("componentType")
        kind=a.get("type")
        need(type(component) is int and component in COMPONENTS and type(kind) is str and kind in WIDTHS,"accessor_type")
        need(kind!="MAT4" or component==5126,"unsupported_matrix")
        unit=COMPONENTS[component];element=unit*WIDTHS[kind]
        offset=integer(a.get("byteOffset",0),0,length)
        count=integer(a.get("count"),1,MAX_ARRAY*100)
        step=stride if stride is not None else element
        need(step>=element and step%unit==0 and offset%unit==0 and (start+offset)%unit==0 and
             offset+(count-1)*step+element<=length,"accessor_buffer_bounds")
        accessors.append((component,kind,count,start+offset,step,element))

    images=array(doc.get("images",[]),32)
    total_pixels=0
    for entry in images:
        image=mapping(entry)
        need(image.get("mimeType")=="image/png","unsupported_image_codec")
        start,length,stride=reference(image.get("bufferView"),views)
        need(stride is None,"image_buffer_stride")
        w,h=_png_dimensions(binary[start:start+length])
        need(max(w,h)<=target["max_texture_edge"],"texture_edge")
        total_pixels+=w*h
        need(total_pixels<=4*target["max_texture_edge"]**2,"texture_pixel_budget")
    textures=array(doc.get("textures",[]),32)
    for texture in textures:
        reference(mapping(texture).get("source"),images)
    materials=array(doc.get("materials",[]),PROFILE["asset"]["max_materials"])

    meshes=[]
    checked_float=set(); remaining_values=4_000_000
    def finite_accessor(index):
        nonlocal remaining_values
        accessor=reference(index,accessors)
        component,kind,count,start,stride,element=accessor
        need(component==5126,"float_accessor_required")
        if index not in checked_float:
            checked_float.add(index)
            remaining_values-=count*WIDTHS[kind]
            need(remaining_values>=0,"inspection_work_budget")
            # Check actual finite float channels without fully decoding the asset.
            fmt="<"+"f"*WIDTHS[kind]
            for i in range(count):
                need(all(math.isfinite(v) for v in struct.unpack_from(fmt,binary,start+i*stride)),
                     "nonfinite_accessor")
        return accessor

    total_morph_slots=0; asset_triangles=asset_draws=0
    for mesh in array(doc.get("meshes",[]),128):
        triangles=draws=0
        primitive_morphs=[]
        for primitive in array(mapping(mesh).get("primitives"),target["max_draw_calls"]):
            primitive=mapping(primitive)
            need(integer(primitive.get("mode",4),4,4)==4,"triangles_only")
            attributes=mapping(primitive.get("attributes"))
            position=attributes.get("POSITION")
            comp,kind,vertices,*_=finite_accessor(position)
            need(kind=="VEC3","position_type")
            need(vertices<=target["max_triangles"]*3,"vertex_budget")
            for attr,index in attributes.items():
                other=reference(index,accessors)
                need(attr not in ("JOINTS_1","WEIGHTS_1") and not (attr.startswith(("JOINTS_","WEIGHTS_")) and attr not in ("JOINTS_0","WEIGHTS_0")),"skin_weight_budget")
                if attr in ("JOINTS_0","WEIGHTS_0"):need(other[1]=="VEC4","skin_weight_type")
                need(other[2]==vertices,"attribute_count")
                if other[0]==5126:finite_accessor(index)
            if "material" in primitive:reference(primitive["material"],materials)
            if "indices" in primitive:
                comp,kind,count,start,stride,element=reference(primitive["indices"],accessors)
                need(comp in (5121,5123,5125) and kind=="SCALAR" and stride==element,
                     "index_type")
                need(count%3==0 and count//3<=target["max_triangles"],"triangle_budget")
                fmt={5121:"<B",5123:"<H",5125:"<I"}[comp]
                remaining_values-=count
                need(remaining_values>=0,"inspection_work_budget")
                for i in range(count):
                    need(struct.unpack_from(fmt,binary,start+i*stride)[0]<vertices,"vertex_index_bounds")
            else:
                count=vertices
                need(count%3==0,"triangle_count")
            triangles+=count//3;draws+=1
            targets=array(primitive.get("targets",[]),PROFILE["asset"]["max_morph_targets"])
            primitive_morphs.append(len(targets))
            for morph in targets:
                for attr,index in mapping(morph).items():
                    need(attr in ("POSITION","NORMAL","TANGENT"),"morph_attribute")
                    accessor=finite_accessor(index)
                    need(accessor[1]=="VEC3" and accessor[2]==vertices,"morph_accessor")
        need(draws>0 and triangles<=target["max_triangles"] and draws<=target["max_draw_calls"],"mesh_budget")
        need(len(set(primitive_morphs))==1,"morph_count_mismatch")
        total_morph_slots+=primitive_morphs[0]
        asset_triangles+=triangles;asset_draws+=draws
        need(asset_triangles<=target["max_triangles"] and asset_draws<=target["max_draw_calls"],"unused_asset_budget")
        meshes.append((triangles,draws))
    need(meshes and total_morph_slots<=PROFILE["asset"]["max_morph_targets"],"mesh_or_morph_budget")

    nodes=array(doc.get("nodes",[]),MAX_NODES)
    parents={}
    for i,entry in enumerate(nodes):
        node=mapping(entry)
        for child in array(node.get("children",[]),MAX_NODES):
            integer(child,0,len(nodes)-1)
            need(child!=i and child not in parents,"node_parent_or_cycle")
            parents[child]=i
        if "mesh" in node:reference(node["mesh"],meshes)
    scenes=array(doc.get("scenes"),1)
    need(len(scenes)==1 and integer(doc.get("scene",0),0,0)==0,"single_scene_only")
    roots=array(mapping(scenes[0]).get("nodes"),MAX_NODES)
    visited=set();triangles=draws=0
    def visit(index):
        nonlocal triangles,draws
        integer(index,0,len(nodes)-1)
        need(index not in visited,"duplicate_or_cycle")
        visited.add(index)
        node=nodes[index]
        if "mesh" in node:
            t,d=reference(node["mesh"],meshes);triangles+=t;draws+=d
            need(triangles<=target["max_triangles"] and draws<=target["max_draw_calls"],"instance_budget")
        for child in node.get("children",[]):visit(child)
    for index in roots:
        integer(index,0,len(nodes)-1)
        need(index not in parents,"scene_root_has_parent")
        visit(index)
    need(len(visited)==len(nodes) and draws>0,"unreachable_or_empty_scene")

    skins=array(doc.get("skins",[]),8)
    joints_total=0
    for skin in skins:
        skin=mapping(skin)
        joints=array(skin.get("joints"),PROFILE["asset"]["max_joints"])
        need(joints and len(set(integer(j,0,len(nodes)-1) for j in joints))==len(joints),"skin_joints")
        joints_total+=len(joints)
        if "inverseBindMatrices" in skin:
            a=finite_accessor(skin["inverseBindMatrices"])
            need(a[1]=="MAT4" and a[2]==len(joints),"inverse_bind_matrices")
    need(joints_total<=PROFILE["asset"]["max_joints"],"joint_budget")
    for node in nodes:
        if "skin" in node:reference(node["skin"],skins)
    animations=array(doc.get("animations",[]),PROFILE["asset"]["max_animation_clips"])
    for animation in animations:
        animation=mapping(animation)
        samplers=array(animation.get("samplers"),256)
        for sampler in samplers:
            sampler=mapping(sampler)
            a=finite_accessor(sampler.get("input"))
            need(a[1]=="SCALAR","animation_time_type")
            last=-1
            remaining_values-=a[2]
            need(remaining_values>=0,"inspection_work_budget")
            for i in range(a[2]):
                timestamp=struct.unpack_from("<f",binary,a[3]+i*a[4])[0]
                need(0<=timestamp<=120 and timestamp>last,"animation_time_bounds")
                last=timestamp
            finite_accessor(sampler.get("output"))
        for channel in array(animation.get("channels"),256):
            channel=mapping(channel);reference(channel.get("sampler"),samplers)
            target_info=mapping(channel.get("target"))
            reference(target_info.get("node"),nodes)
            need(target_info.get("path") in ("translation","rotation","scale","weights"),"animation_target")
    return {"preflight_only":True,"renderer_approved":False,"rig_verified":False,
            "profile":tier,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),
            "triangles_instanced":triangles,"draw_calls_instanced":draws,"materials":len(materials),
            "images":len(images),"texture_pixels_header_only":total_pixels,"joint_slots":joints_total,"morph_slots":total_morph_slots,
            "animations":len(animations)}


def read_glb(path,tier):
    need(tier in PROFILE["mobile"],"unknown_profile")
    limit=PROFILE["mobile"][tier]["max_download_bytes"]
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 20<=before.st_size<=limit,"file_size_or_type")
        raw=bytearray()
        while True:
            chunk=os.read(fd,min(1024*1024,limit-len(raw)+1))
            if not chunk:break
            raw.extend(chunk);need(len(raw)<=limit,"file_size")
        after=os.fstat(fd)
        need((before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
             (after.st_size,after.st_mtime_ns,after.st_ctime_ns) and len(raw)==before.st_size,"file_changed")
        return inspect_glb(bytes(raw),tier)
    finally:os.close(fd)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",type=Path)
    parser.add_argument("--profile",choices=PROFILE["mobile"],default="economy")
    args=parser.parse_args()
    try:report=read_glb(args.file,args.profile)
    except (OSError,ValueError,TypeError,KeyError,IndexError,RecursionError) as error:
        reason=str(error) if isinstance(error,Rejected) else "malformed_or_unreadable"
        parser.exit(1,f"GLB preflight rejected: {reason}\n")
    print(json.dumps(report,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
