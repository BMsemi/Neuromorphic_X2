"""Set/check only ZCU106 PL0's divisors; preserve PLL, CPU and other PL clocks.

Register layout verified against the board's installed pynq.ps definitions.
Frequency evidence is register/Linux-derived, not an external scope measurement.
"""
import argparse
import json
import mmap
import os
from pathlib import Path
import numpy as np
from board_validate import PE


def run(set_clock=False, output='clock_validation.json'):
    from pynq.ps import ZU_CRL_REGISTERS, ZU_CRF_REGISTERS
    definition=ZU_CRL_REGISTERS['PL0_REF_CTRL']
    assert definition['address_offset']==0xC0
    assert [(definition['fields'][k]['bit_offset'],definition['fields'][k]['bit_width'])
            for k in ('DIVISOR0','DIVISOR1','SRCSEL','CLKACT')]==[(8,6),(16,6),(0,3),(24,1)]
    assert ZU_CRL_REGISTERS['IOPLL_CTRL']['address_offset']==0x20
    assert ZU_CRF_REGISTERS['ACPU_CTRL']['address_offset']==0x60
    pe=PE()
    assert pe.read(56)==0x53503531
    assert pe.read(8)==0 and not(pe.read(4)&4), 'PE must be idle for clock change'
    fd=os.open('/dev/mem',os.O_RDWR|os.O_SYNC)
    crl=mmap.mmap(fd,4096,flags=mmap.MAP_SHARED,prot=mmap.PROT_READ|mmap.PROT_WRITE,offset=0xFF5E0000)
    crf=mmap.mmap(fd,4096,flags=mmap.MAP_SHARED,prot=mmap.PROT_READ|mmap.PROT_WRITE,offset=0xFD1A0000)
    regs=np.ndarray((1024,),dtype=np.uint32,buffer=crl)
    cpu=np.ndarray((1024,),dtype=np.uint32,buffer=crf)
    def snapshot():
        return {'pl0':int(regs[0xC0//4]),'iopll':int(regs[0x20//4]),'cpu':int(cpu[0x60//4]),
                'other_pl':[int(regs[x//4]) for x in (0xC4,0xC8,0xCC)]}
    try:
        before=snapshot()
        assert before['pl0']&7==0 and before['pl0']&(1<<24), 'Expected enabled IOPLL-fed PL0'
        clock_text=Path('/sys/kernel/debug/clk/clk_summary').read_text()
        source=int(next(line.split()[4] for line in clock_text.splitlines() if line.split() and line.split()[0]=='pl0_ref_mux'))
        target=10000000
        if set_clock:
            old_div0=(before['pl0']>>8)&63
            _,_,d0,d1=min((abs(source/(a*b)-target),abs(a-old_div0),a,b)
                         for a in range(1,64) for b in range(1,64))
            mask=(63<<8)|(63<<16)
            regs[0xC0//4]=(before['pl0']&~mask)|(d0<<8)|(d1<<16)
        after=snapshot()
        d0=(after['pl0']>>8)&63;d1=(after['pl0']>>16)&63
        actual=source/(d0*d1)
        assert abs(actual-target)<=target*.001,(actual,target)
        for name in ('iopll','cpu','other_pl'):assert before[name]==after[name],name
        assert (before['pl0']&~((63<<8)|(63<<16)))==(after['pl0']&~((63<<8)|(63<<16)))
        assert pe.read(56)==0x53503531 and pe.read(8)==0
        after_text=Path('/sys/kernel/debug/clk/clk_summary').read_text()
        cached_leaf=int(next(line.split()[4] for line in after_text.splitlines() if line.split() and line.split()[0]=='pl0_ref'))
        report={'status':'PASS','nominal_clock_hz':target,'source_rate_hz_linux':source,
                'divisor0':d0,'divisor1':d1,'calculated_clock_hz':actual,
                'method':'PL0 register dividers and Linux source-rate report; not oscilloscope measurement',
                'changed_clock':set_clock,'before':before,'after':after,
                'cpu_pll_other_pl_unchanged':True,
                'linux_summary_leaf_hz':cached_leaf,
                'linux_summary_matches_dividers':cached_leaf==actual,
                'linux_summary_note':'Linux may cache the old leaf rate after direct divider writes; use the read-back PL0 divisors with the unchanged source rate.',
                'linux_clk_summary':'\n'.join(line for line in after_text.splitlines() if 'pl0_ref' in line)}
        Path(output).write_text(json.dumps(report,indent=2))
        print(json.dumps(report,indent=2),flush=True)
    finally:
        del regs,cpu
        crl.close();crf.close();os.close(fd);pe.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--set',action='store_true',dest='set_clock')
    p.add_argument('--output',default='clock_validation.json')
    args=p.parse_args();run(args.set_clock,args.output)
