"""Replay every saved event in order on one physical shared-FIFO PE.

Logical contexts are time-shared: save drained PL L2 values on PS, reset,
restore recorded configuration/weights when returning to a context. No tile
products execute on PS. Extra restoration writes are reported separately.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from board_validate import PE


def run(folder):
    folder=Path(folder)
    fixture_path=folder/'input/xprogram_xmac.json'
    reference=json.loads((folder/'software_trace_validation.json').read_text())
    fixture=json.loads(fixture_path.read_text())
    assert hashlib.sha256(fixture_path.read_bytes()).hexdigest()==reference['fixture_sha256']
    assert reference['base_commit'].startswith('422ed3e8')
    pe=PE()
    report={'status':'FAIL','physical_fpga':True,'scope':'full ordered XPROGRAM/XMAC packet replay',
        'created_utc':datetime.now(timezone.utc).isoformat(),
        'fixture_sha256':reference['fixture_sha256'],'base_commit':reference['base_commit'],
        'physical_pes':1,'ps_dot_product_fallback':False,'events_processed':0,
        'trace_bulk_words':0,'trace_compute_command_words':0,'compute_launches':0,
        'response_words':0,'configuration_restore_words':0,'weight_restore_words':0,
        'context_switches':0,'segments':[]}
    contexts={}
    active=None
    segment_sums=np.zeros(512,dtype=np.int64)
    captured=[]
    indices=[]
    started=time.monotonic()

    def finish_segment():
        if active is None:
            return
        pe.wait(lambda: pe.read(8)==0 and not(pe.read(4)&4),'quiescent context')
        actual=np.asarray(pe.l2(),dtype=np.int64)
        assert np.array_equal(actual,segment_sums), ('PL L2 segment mismatch',active)
        snap=pe.snapshot()
        assert snap['error']==0 and snap['discarded']==0
        assert snap['launches']*32==snap['responses_read']==snap['l2_words']
        contexts[active]['l2']+=actual
        contexts[active]['launches']+=snap['launches']
        contexts[active]['responses']+=snap['responses_read']
        report['segments'].append({'context':active,'ending_before_event':report['events_processed'],
                                   'registers':snap,'l2_words_checked':512})

    def switch(key):
        nonlocal active,segment_sums
        if key==active:
            return
        finish_segment()
        if active is not None:
            report['context_switches']+=1
        assert pe.read(8)==0, 'Never reset with unread or queued work'
        pe.write(0,1)
        pe.wait(lambda: pe.read(4)&1,'weight scrub')
        active=key
        segment_sums=np.zeros(512,dtype=np.int64)
        state=contexts.setdefault(key,{'configure':[],'weights':None,'l2':np.zeros(512,dtype=np.int64),
                                      'launches':0,'responses':0})
        for word in state['configure']:
            pe.command(word);report['configuration_restore_words']+=1
        if state['configure']:
            pe.wait(lambda: pe.read(4)&16,'restored configuration')
        if state['weights'] is not None:
            pe.write(20,0)
            for word in state['weights']:
                pe.write(24,word)
            report['weight_restore_words']+=len(state['weights'])

    try:
        report['magic']=hex(pe.read(56));report['abi_version']=hex(pe.read(60))
        assert pe.read(56)==0x53503531 and pe.read(60)==0x10000
        report['hardware_revision']=hex(pe.read(68))
        assert pe.read(68)==0x422ed3e8, 'New commit-tagged image is not loaded'
        report['nominal_clock_hz']=pe.read(72)
        assert pe.read(72)==10000000, 'Expected the 10 MHz build'
        for index,event in enumerate(fixture['execution_trace']):
            key=f"{event['layer']}:{event['pe']}"
            switch(key)
            state=contexts[key]
            words=event['words']
            if event['phase']=='setup':
                if event['operation']=='command':
                    assert not state['configure'] and len(words)==3
                    for word in words: pe.command(word)
                    pe.wait(lambda: pe.read(4)&16,'trace configuration')
                    state['configure']=list(words)
                elif event['operation']=='bulk_program':
                    assert len(words)==8192 and pe.read(4)&16
                    pe.write(20,0)
                    for word in words: pe.write(24,word)
                    state['weights']=list(words)
                    report['trace_bulk_words']+=len(words)
                else: raise ValueError(event['operation'])
            elif event['operation']=='command':
                assert pe.read(8)==0, ('pending bank before next launch',index)
                for word in words: pe.command(word)
                report['trace_compute_command_words']+=len(words)
            elif event['operation']=='response':
                pe.bank()
                actual=[pe.step() for _ in range(32)]
                captured.extend(actual);indices.append(index)
                if actual!=words:
                    raise AssertionError({'event':index,'actual':actual,'expected':words})
                for word in actual:
                    assert ((word>>23)&3)==2
                    segment_sums[(word>>14)&511]+=word&16383
                start=event['tile_column']*32
                for col in range(start,start+32):
                    pe.write(32,col)
                    assert pe.read(36)==segment_sums[col], ('L2 bank mismatch',index,col)
                report['compute_launches']+=1;report['response_words']+=32
                if report['compute_launches']%256==0:
                    print('PASS: %d / 3140 launches, %d ordered responses' %
                          (report['compute_launches'],report['response_words']),flush=True)
            else:
                raise ValueError(event['operation'])
            report['events_processed']=index+1
        finish_segment()
        report['context_sums']={k:v['l2'].tolist() for k,v in contexts.items()}
        report['context_counts']={k:{'launches':v['launches'],'responses':v['responses']} for k,v in contexts.items()}
        assert report['context_sums']==reference['expected_context_sums']
        assert report['context_counts']==reference['expected_context_counts']
        for a,b in [('events_processed','events'),('trace_bulk_words','trace_bulk_words'),
                    ('trace_compute_command_words','trace_compute_command_words'),
                    ('compute_launches','compute_launches'),('response_words','response_words')]:
            assert report[a]==reference[b],(a,report[a],reference[b])
        first=(contexts['0:0']['l2']+contexts['0:1']['l2'])[:128]
        second=contexts['1:0']['l2'][:10]
        assert first.tolist()==reference['first_layer'] and second.tolist()==reference['second_layer']
        params=reference['postprocessing']
        scores=second+np.asarray(params['score_offsets'],dtype=np.int64)
        assert scores.tolist()==fixture['final_scores']
        assert int(scores.argmax())==fixture['prediction']
        report.update(first_layer=first.tolist(),second_layer=second.tolist(),final_scores=scores.tolist(),
                      prediction=int(scores.argmax()),postprocessing=params,
                      threshold_check='NOT INDEPENDENTLY VERIFIED: trained model absent; FC1 inputs replayed from trace')
        if params['thresholds'] is not None:
            hidden=(first>=np.asarray(params['thresholds'])).astype(int)
            assert hidden.tolist()==reference['hidden_activations']
            report['threshold_check']='PASS: hardware FC0 sums and trained thresholds reproduce recorded hidden bits'
        report.update(status='PASS',raw_word_mismatches=0,l2_mismatches=0,responses_discarded=0,
                      elapsed_seconds=time.monotonic()-started)
        print('PHYSICAL_FULL_TRACE_PASSED',flush=True)
    except Exception as exc:
        report['error']=str(exc)
        raise
    finally:
        (folder/'hardware_trace_validation.json').write_text(json.dumps(report,indent=2))
        np.savez_compressed(folder/'hardware_trace_words.npz',words=np.asarray(captured,dtype=np.uint32),
                            response_event_indices=np.asarray(indices,dtype=np.uint32))
        pe.close()
    print(json.dumps({k:report[k] for k in ('status','hardware_revision','events_processed',
          'compute_launches','response_words','raw_word_mismatches','final_scores','prediction',
          'context_switches','configuration_restore_words','weight_restore_words','threshold_check')},indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',nargs='?',default='.')
    run(parser.parse_args().folder)
