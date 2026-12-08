"""Package the actual current RTL, bitstream, full trace capture and provenance."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import zipfile
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('SHARED_PE_VALIDATION_DIR',ROOT/'rtl_shared_pe/build/validation_20261130'))
BUILD=Path(os.environ.get('SHARED_PE_BUILD','C:/fpga_build/shared_pe512_422ed3e8_10mhz'))


def sha(data):return hashlib.sha256(data).hexdigest()


def main():
    hardware=json.loads((OUT/'hardware_trace_validation.json').read_text())
    software=json.loads((OUT/'software_trace_validation.json').read_text())
    regression=json.loads((OUT/'physical_validation.json').read_text())
    transfer=json.loads((OUT/'board_transfer_manifest.json').read_text())
    clock=json.loads((OUT/'clock_validation.json').read_text())
    assert clock['status']=='PASS' and clock['nominal_clock_hz']==10000000
    assert abs(clock['calculated_clock_hz']-10000000)<=10000
    assert hardware['status']==software['status']==regression['status']=='PASS'
    assert hardware['hardware_revision']=='0x422ed3e8'
    assert hardware['nominal_clock_hz']==10000000
    assert hardware['response_words']==100480 and hardware['compute_launches']==3140
    assert hardware['fixture_sha256']==software['fixture_sha256']
    assert sha((OUT/'input/xprogram_xmac.json').read_bytes())==hardware['fixture_sha256']
    assert 'SHARED_PE_BITSTREAM_PASSED' in (OUT/'build.log').read_text()
    assert 'SHARED_PE_JTAG_PROGRAMMED' in (OUT/'program.log').read_text()
    timing=(OUT/'overlay/timing.rpt').read_text()
    assert 'All user specified timing constraints are met.' in timing
    clock_row=re.search(r'^clk_pl_0\s+\{[^}]+\}\s+([\d.]+)\s+([\d.]+)',timing,re.M)
    assert clock_row, 'Missing PL0 clock constraint'
    # The board preset accounts for its reference clock: nominal 10 MHz is
    # reported as 9.999 MHz / 100.009 ns, not exactly 10.000 / 100.000.
    assert abs(float(clock_row[1])-100)<=0.1 and abs(float(clock_row[2])-10)<=0.01
    assert 'Violations found: 0' in (OUT/'overlay/drc.rpt').read_text()
    assert 'ALL_AXI_SHARED_PE_TESTS_PASSED' in (ROOT/'rtl_shared_pe/build/axi_simulation/simulation.log').read_text()
    assert 'ALL_SHARED_PE_TESTS_PASSED' in (OUT/'core_sim/simulation.log').read_text()
    with np.load(OUT/'software_trace_words.npz') as expected, np.load(OUT/'hardware_trace_words.npz') as actual:
        for name in ('words','response_event_indices'):
            assert np.array_equal(expected[name],actual[name]),name
    bit_hash=sha((OUT/'overlay/shared_pe.bit').read_bytes())
    assert transfer['bitstream_sha256']==bit_hash
    files={}
    for path in sorted((ROOT/'rtl_shared_pe/rtl').glob('*.v')):
        data=path.read_bytes()
        assert data==(BUILD/'src'/path.name).read_bytes(),path.name
        assert sha(data)==transfer['rtl_hashes'][path.name]
        files[path.relative_to(ROOT).as_posix()]=data
    for name in ('board_validate.py','board_trace_validate.py','board_clock_10mhz.py'):
        assert sha((ROOT/'rtl_shared_pe/scripts'/name).read_bytes())==transfer['files'][name]
    scripts=['board_validate.py','board_trace_validate.py','board_clock_10mhz.py','prepare_trace_validation.py','run_trace_board.py',
             'package_trace_validation.py','build_zcu106.tcl','program_zcu106.tcl','run_sim.ps1',
             'run_axi_sim.ps1','simulate.tcl','synthesize.tcl']
    paths=[ROOT/'rtl_shared_pe/scripts'/name for name in scripts]
    paths+=list((ROOT/'rtl_shared_pe/sim').glob('*.sv'))
    paths+=[ROOT/'rtl_shared_pe/TRACE_VALIDATION_20261130.md',ROOT/'rtl_shared_pe/README.md',
            ROOT/'fpga_validation/serial_console.py']
    paths+=[ROOT/name for name in ('neuromorphic_x2.py','FIFO_IOC.py','L2_buffer.py','Mapper.py',
            'Scheduler.py','Mapped_inference.py','user.py','chip_demo.py','mapping512.m',
            'requirements-binary-mnist.txt','test_binary_mnist.py')]
    for path in paths:files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    for path in sorted((OUT/'input').iterdir()):
        files['artifacts/binary_mnist/'+path.name]=path.read_bytes()
    evidence=['software_trace_validation.json','software_trace_words.npz','hardware_trace_validation.json',
        'hardware_trace_words.npz','physical_validation.json','physical_vectors.json',
        'board_transfer_manifest.json','board_before.txt','board_after.txt','build.log','program.log',
        'board_validate.py.log','board_trace_validate.py.log','host_validation.json',
        'clock_configuration.json','clock_validation.json','board_clock_10mhz.py.log']
    for name in evidence:
        files['rtl_shared_pe/build/validation_20261130/'+name]=(OUT/name).read_bytes()
    for path in (OUT/'overlay').iterdir():
        if path.suffix in ('.bit','.hwh','.rpt'):
            files['rtl_shared_pe/build/validation_20261130/overlay/'+path.name]=path.read_bytes()
    files['rtl_shared_pe/build/axi_simulation/simulation.log']=(ROOT/'rtl_shared_pe/build/axi_simulation/simulation.log').read_bytes()
    files['rtl_shared_pe/build/validation_20261130/core_sim/simulation.log']=(OUT/'core_sim/simulation.log').read_bytes()
    manifest={'validation_date':'2026-12-01','trace_run_date':'2026-11-30','base_commit':software['base_commit'],
        'workspace_changes':subprocess.check_output(['git','status','--short','--','.'],cwd=ROOT,text=True),
        'bitstream_sha256':bit_hash,'hardware_revision':'0x422ed3e8',
        'physical_trace_replay':'PASS','response_words_checked':100480,'compute_launches':3140,
        'raw_word_mismatches':hardware['raw_word_mismatches'],'l2_mismatches':hardware['l2_mismatches'],
        'physical_pes':1,'ps_dot_product_fallback':False,
        'clock':clock,
        'postprocessing':hardware['postprocessing'],'threshold_check':hardware['threshold_check'],
        'files':{name:sha(data) for name,data in sorted(files.items())}}
    (OUT/'validation_revision.json').write_text(json.dumps(manifest,indent=2))
    files['validation_revision.json']=json.dumps(manifest,indent=2).encode()
    archive=ROOT/'rtl_shared_pe/dist/pe512_422ed3e8_full_trace_validated.zip'
    archive.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(files.items()):z.writestr(name,data)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name,digest in manifest['files'].items():assert sha(z.read(name))==digest
    digest=sha(archive.read_bytes())
    archive.with_suffix('.zip.sha256').write_text(digest+'  '+archive.name+'\n')
    print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'sha256':digest,'files':len(files)},indent=2))


if __name__=='__main__':main()
