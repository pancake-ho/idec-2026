#!/usr/bin/env python3
"""Inspect supplied source facts rather than trusting stale version comments."""
import re
from common import ROOT, write_json
from checks import sha


def inspect():
    source = ROOT / 'source_v28a'
    text = (source / 'pfdw_pipe49_shiftadd_engine_v28a.sv').read_text()
    lanes = re.split(r'if \(1\) begin : G_LANE_\d+', text)[1:]
    rows = {k: dict(total_rows=0, nonzero_first_term=0, nonzero_second_term=0) for k in ('conv1','conv2','fc')}
    for lane in lanes:
        chunk = lane.split('always_comb begin',1)[1].split('case(coeff0)',1)[0]
        a,b = chunk.split('end else if(!p2_tag[15]) begin')
        c,d = b.split('end else begin')
        for kind, t in [('fc',a),('conv1',c),('conv2',d)]:
            for v0,v1 in re.findall(r"coeff0=(-?12'sd\d+);coeff1=(-?12'sd\d+);",t):
                v0,v1 = int(v0.replace("12'sd",'')),int(v1.replace("12'sd",''))
                rows[kind]['total_rows'] += 1
                rows[kind]['nonzero_first_term'] += int(v0!=0)
                rows[kind]['nonzero_second_term'] += int(v1!=0)
    return dict(source='User-supplied final_v28a.zip',zip_sha256='795242f51cd6b1dd0abcd870ed634cfef98592cd82f49ca448f8cb5036d09611',
        files_sha256={p.name:sha(p) for p in sorted(source.iterdir()) if p.is_file()},
        selected_point=dict(weight_bits=[4,7,7],activation_bits=[8,8],prune=[32,0,0],channels=[1,2,3]),
        lanes=len(lanes),actual_coefficient_rows=rows,fc='parallel two-term SP2, one request per class',
        original_classes=10,drl_trainer_in_attachment=False,original_synthesis_equivalence_rerun=False,
        comments='Some original comments still mention V6/V24/V25; implementation source is V28A',
        application_changes=['DASH-trained parameters','four classes','train-derived activation scale',
            'signed32 bias/score with full U8 bounds','new offline PPO setting search; original DRL trainer absent'])


if __name__=='__main__':
    report=inspect()
    write_json(ROOT/'verification/source_audit.json',report)
    print('V28A_SOURCE_AUDIT',report['lanes'],report['actual_coefficient_rows'])
