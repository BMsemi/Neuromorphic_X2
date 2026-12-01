"""Freeze and independently replay the complete committed XPROGRAM/XMAC trace."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from neuromorphic_x2 import BinaryNeuromorphicX2 as Core
OUT = Path(os.environ.get('SHARED_PE_VALIDATION_DIR', ROOT/'rtl_shared_pe/build/validation_20261130'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def matrix(words):
    rows = np.asarray(words, dtype=np.uint32)
    bits = (rows[:, None] >> np.arange(32, dtype=np.uint32)) & 1
    return bits.reshape(16,16,32,32).transpose(0,2,1,3).reshape(512,512).astype(np.uint8)


def main():
    src = ROOT/'artifacts/binary_mnist'
    frozen = OUT/'input'
    frozen.mkdir(parents=True, exist_ok=True)
    for name in ('xprogram_xmac.json', 'revision.json', 'binary_mnist_report.json'):
        shutil.copyfile(src/name, frozen/name)
    rev = json.loads((frozen/'revision.json').read_text())
    assert digest(frozen/'xprogram_xmac.json') == rev['artifact_sha256']['xprogram_xmac.json']
    fixture = json.loads((frozen/'xprogram_xmac.json').read_text())
    saved_report = json.loads((frozen/'binary_mnist_report.json').read_text())
    cores, matrices, inputs, sums, counts = {}, {}, {}, {}, {}
    all_words, event_ids = [], []
    setups, commands, banks, oracle_words = 0,0,0,0
    for index, event in enumerate(fixture['execution_trace']):
        key = f"{event['layer']}:{event['pe']}"
        if key not in cores:
            cores[key] = Core()
            cores[key].record_trace = False
            sums[key] = np.zeros(512, dtype=np.int64)
            counts[key] = {'launches': 0, 'responses': 0}
        core, words = cores[key], event['words']
        if event['operation'] == 'bulk_program':
            assert event['phase'] == 'setup' and len(words) == 8192
            matrices[key] = matrix(words)
            core.program_weights(matrices[key])
            setups += len(words)
        elif event['operation'] == 'command':
            if event['phase'] == 'inference':
                assert not len(core.response_fifo)
                assert len(words) <= 32
                inputs[key] = np.zeros(512, dtype=np.int32)
                for word in words:
                    assert (word >> 30) == 2 and (word & 255) in (0,1)
                    inputs[key][(word >> 21) & 511] = word & 255
                commands += len(words)
            for word in words:
                core.write_command(word)
                assert core.step()
        elif event['operation'] == 'response':
            assert len(words) == 32
            actual = [core.read_response() for _ in words]
            assert actual == words, ('software mismatch', index)
            cols = np.arange(event['tile_column']*32, event['tile_column']*32+32)
            values = inputs[key] @ matrices[key][:,cols].astype(np.int32)
            oracle = [Core.pack_result(2, int(col), int(v)) for col,v in zip(cols,values)]
            assert oracle == words, ('independent integer mismatch', index)
            for word in actual:
                mode,col,value = Core.unpack_result(word)
                assert mode == 2
                sums[key][col] += value
            assert core.responses_discarded == 0 and not len(core.response_fifo)
            counts[key]['launches'] += 1
            counts[key]['responses'] += len(words)
            all_words.extend(actual);event_ids.append(index)
            banks += 1;oracle_words += len(words)
        else:
            raise ValueError(event['operation'])
    first = (sums['0:0']+sums['0:1'])[:128]
    second = sums['1:0'][:10]
    example = saved_report['example']
    assert first.tolist() == example['layer_sums'][0]
    assert second.tolist() == example['layer_sums'][1]
    assert fixture['final_scores'] == example['scores']
    for pe in example['pe_trace']:
        key=f"{pe['layer']}:{pe['pe']}"
        assert sums[key][:len(pe['partial_sums'])].tolist() == pe['partial_sums']
    # A packet trace supplies FC1 inputs but does not supply trained thresholds.
    offsets = (np.asarray(fixture['final_scores'])-second).tolist()
    optional = {}
    for name in ('binary_mnist_weights.npz','example_prediction.npz'):
        if (src/name).exists():
            assert digest(src/name) == rev['artifact_sha256'][name], name
            shutil.copyfile(src/name, frozen/name)
            optional[name] = digest(src/name)
    params = {'trained_model_available': 'binary_mnist_weights.npz' in optional,
              'score_offsets': offsets,
              'score_offsets_source': 'inferred from saved final scores minus saved FC1 sums; not independently verified',
              'thresholds': None}
    if params['trained_model_available']:
        with np.load(frozen/'binary_mnist_weights.npz',allow_pickle=False) as model:
            for key, source in [('0:0',model['weights_0'][:512]),('0:1',model['weights_0'][512:]),('1:0',model['weights_1'])]:
                assert np.array_equal(matrices[key][:source.shape[0],:source.shape[1]],source)
            assert model['output_offsets'].tolist() == offsets
            assert (first >= model['thresholds_0']).astype(int).tolist() == example['hidden_activations']
            params.update(thresholds=model['thresholds_0'].tolist(),score_offsets_source='hash-verified trained model')
    summary = {'status':'PASS','scope':'complete packet replay and independent per-tile integer oracle',
        'base_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        'fixture_sha256':digest(frozen/'xprogram_xmac.json'), 'events':len(fixture['execution_trace']),
        'trace_bulk_words':setups,'trace_compute_command_words':commands,'compute_launches':banks,
        'response_words':oracle_words,'expected_context_sums':{k:v.tolist() for k,v in sums.items()},
        'expected_context_counts':counts,'first_layer':first.tolist(),'second_layer':second.tolist(),
        'hidden_activations':example['hidden_activations'],'final_scores':fixture['final_scores'],
        'prediction':fixture['prediction'],'postprocessing':params,'optional_artifacts':optional,
        'input_hashes':{p.name:digest(p) for p in frozen.iterdir() if p.is_file()}}
    (OUT/'software_trace_validation.json').write_text(json.dumps(summary,indent=2))
    np.savez_compressed(OUT/'software_trace_words.npz',words=np.asarray(all_words,dtype=np.uint32),
                        response_event_indices=np.asarray(event_ids,dtype=np.uint32))
    print(json.dumps({k:summary[k] for k in ('status','events','trace_bulk_words','trace_compute_command_words',
          'compute_launches','response_words','final_scores','prediction','postprocessing')},indent=2))


if __name__ == '__main__':
    main()
