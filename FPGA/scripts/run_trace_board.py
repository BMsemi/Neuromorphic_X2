"""Transfer frozen trace artifacts over UART and run the full physical replay.

Use --prepare while building the bitstream; program PL before running without
--prepare. SHARED_PE_VALIDATION_DIR selects the host evidence directory.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'fpga_validation'))
from serial_console import Console
OUT=Path(os.environ.get('SHARED_PE_VALIDATION_DIR',ROOT/'rtl_shared_pe/build/validation_20261130'))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare',action='store_true')
    p.add_argument('--port',default='COM17')
    p.add_argument('--remote',default='/home/xilinx/shared_pe_trace_422ed3e8_20261130')
    args=p.parse_args()
    files={name:ROOT/'rtl_shared_pe/scripts'/name for name in ('board_validate.py','board_trace_validate.py','board_clock_10mhz.py')}
    files.update({name:OUT/name for name in ('software_trace_validation.json',
                  'input/xprogram_xmac.json','input/revision.json')})
    manifest={'port':args.port,'remote_directory':args.remote,'files':{}}
    bit=OUT/'overlay/shared_pe.bit'
    if bit.exists():manifest['bitstream_sha256']=digest(bit.read_bytes())
    manifest['rtl_hashes']={f.name:digest(f.read_bytes()) for f in sorted((ROOT/'rtl_shared_pe/rtl').glob('*.v'))}
    with Console(args.port) as console:
        console.command('mkdir -p '+shlex.quote(args.remote+'/input'))
        for name,path in files.items():
            data=path.read_bytes()
            sha=digest(data)
            remote=args.remote+'/'+name
            # gzip preserves exact source bytes; the remote decompressed hash is checked.
            compressed=gzip.compress(data,mtime=0)
            existing=console.command('sha256sum '+shlex.quote(remote)+' 2>/dev/null || true')
            if sha not in existing:
                console.upload(compressed,remote+'.gz')
                console.command('gzip -dc '+shlex.quote(remote+'.gz')+' > '+shlex.quote(remote))
            assert sha in console.command('sha256sum '+shlex.quote(remote)),name
            manifest['files'][name]=sha
            print('Uploaded/verified %s (%d compressed bytes)'%(name,len(compressed)),flush=True)
        (OUT/'board_transfer_manifest.json').write_text(json.dumps(manifest,indent=2))
        if args.prepare:return
        for script, marker, outputs in (
            ('board_clock_10mhz.py','"status": "PASS"',('clock_validation.json',)),
            ('board_validate.py','PHYSICAL_SHARED_PE_TESTS_PASSED',('physical_validation.json','physical_vectors.json')),
            ('board_trace_validate.py','PHYSICAL_FULL_TRACE_PASSED',('hardware_trace_validation.json','hardware_trace_words.npz')),
        ):
            command='cd '+shlex.quote(args.remote)+' && sudo -n /usr/local/share/pynq-venv/bin/python3 -B -u '+script
            try:
                log=console.command(command,timeout=600,on_output=lambda s:print(s,end='',flush=True))
            except Exception as e:
                (OUT/(script+'.failure.log')).write_text(str(e))
                raise
            assert marker in log
            (OUT/(script+'.log')).write_text(log)
            for name in outputs:
                data=console.download(args.remote+'/'+name,timeout=60)
                assert digest(data) in console.command('sha256sum '+shlex.quote(args.remote+'/'+name))
                (OUT/name).write_bytes(data)
                print('Downloaded/verified '+name,flush=True)
        board=console.command("uname -a; sudo -n sh -c 'cat /sys/kernel/debug/clk/clk_summary' | grep --color=never pl0_ref")
        (OUT/'board_after.txt').write_text(board)
    with np.load(OUT/'software_trace_words.npz') as expected, np.load(OUT/'hardware_trace_words.npz') as actual:
        for key in ('words','response_event_indices'):
            assert np.array_equal(expected[key],actual[key]),key
    print('HOST_RECHECK_ALL_100480_WORDS_PASSED',flush=True)


if __name__=='__main__':main()
