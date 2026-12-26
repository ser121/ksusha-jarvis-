"""Bounded local TLS byte relay to the dedicated #132 Unix socket only."""
import argparse
import asyncio
import os
from pathlib import Path
import signal
import stat
import sys

PORT=18132
VOLUME="k01-https-dns-preview-132-20261227_preview_data"
SOCKET="k01-preview.sock"
MAX_CLIENTS=12
MAX_DIRECTION_BYTES=16*1024*1024
MAX_SECONDS=480
IDLE_SECONDS=30


class Refused(ValueError):pass


def validated_socket(volume_dir):
    path=Path(volume_dir)
    if (not path.is_absolute() or path!=path.resolve()
            or path.parts[-3:]!=("volumes",VOLUME,"_data")):
        raise Refused("VOLUME_PATH")
    parent=path.lstat();sock=path/SOCKET;st=sock.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=10001
            or stat.S_IMODE(parent.st_mode)!=0o700 or not stat.S_ISSOCK(st.st_mode)
            or st.st_uid!=10001 or st.st_nlink!=1):
        raise Refused("SOCKET_IDENTITY")
    return sock,(st.st_dev,st.st_ino)


async def pump(reader,writer,*,limit=MAX_DIRECTION_BYTES,idle=IDLE_SECONDS):
    count=0
    while True:
        chunk=await asyncio.wait_for(reader.read(16384),idle)
        if not chunk:return count
        count+=len(chunk)
        if count>limit:raise Refused("CONNECTION_BYTE_BOUND")
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(),5)


async def close_writer(writer):
    if writer is not None:
        writer.close()
        try:await asyncio.wait_for(writer.wait_closed(),1)
        except (OSError,asyncio.TimeoutError):pass


async def run(volume_dir,seconds):
    if type(seconds) is not int or not 1<=seconds<=MAX_SECONDS:raise Refused("TIME_BOUND")
    sock,identity=validated_socket(volume_dir)
    active=set();stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        loop.add_signal_handler(sig,stop.set)

    async def handle(reader,writer):
        if len(active)>=MAX_CLIENTS:
            await close_writer(writer);return
        task=asyncio.current_task();active.add(task);up=None;copies=[]
        try:
            current,current_id=validated_socket(volume_dir)
            if current!=sock or current_id!=identity:raise Refused("SOCKET_REPLACED")
            upstream,up=await asyncio.wait_for(asyncio.open_unix_connection(str(sock)),2)
            if validated_socket(volume_dir)!=(sock,identity):raise Refused("SOCKET_REPLACED")
            copies=[asyncio.create_task(pump(reader,up)),asyncio.create_task(pump(upstream,writer))]
            done,pending=await asyncio.wait(copies,return_when=asyncio.FIRST_COMPLETED)
            for item in done:item.result()
        except (OSError,ValueError,asyncio.TimeoutError,ConnectionError):pass
        finally:
            for item in copies:item.cancel()
            if copies:await asyncio.gather(*copies,return_exceptions=True)
            await close_writer(up);await close_writer(writer);active.discard(task)

    # IPv4 loopback only; no all-interface bind, no HTTP interpretation.
    server=await asyncio.start_server(handle,host="127.0.0.1",port=PORT,limit=32768,backlog=MAX_CLIENTS,
                                      reuse_address=False)
    try:
        try:await asyncio.wait_for(stop.wait(),seconds)
        except asyncio.TimeoutError:pass
    finally:
        server.close();await server.wait_closed()
        for task in list(active):task.cancel()
        if active:await asyncio.gather(*active,return_exceptions=True)


class Parser(argparse.ArgumentParser):
    def error(self,message):self.exit(2,"RELAY_REFUSED: INVALID_ARGUMENTS\n")


def main():
    parser=Parser(allow_abbrev=False)
    parser.add_argument("--approved-private-preview",action="store_true")
    parser.add_argument("--volume-dir",required=True)
    parser.add_argument("--seconds",type=int,required=True)
    args=parser.parse_args()
    if not args.approved_private_preview:raise SystemExit("RELAY_REFUSED")
    try:asyncio.run(run(args.volume_dir,args.seconds))
    except (OSError,ValueError,RuntimeError):raise SystemExit("RELAY_REFUSED") from None


if __name__=="__main__":main()
