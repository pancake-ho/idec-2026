"""Reuse the supplied V28A B-transform/controller; specialize for DASH coefficients.

Preserved: P0..P6 pipeline, 49 shared lanes, parallel FC SP2, sliding/ring buffers.
Adapted: four classes, embedded DASH biases, calibrated U8 saturation, proven widths.
"""
from pathlib import Path
import re
import numpy as np
from .integer import validate, range_report, bits_for, interval_scale
from .transforms import A, BLOCKS
from common import ROOT, write_json


def sx(name, width, target=32):
    if width == target:
        return '$signed(' + name + ')'
    return '$signed({{' + str(target - width) + '{' + name + '[' + str(width - 1) + ']}},' + name + '})'


def literal(value, width=32):
    return ('-' if value < 0 else '') + str(width) + "'sd" + str(abs(int(value)))


def bounds_sum(values):
    return sum(v[0] for v in values), sum(v[1] for v in values)


def lane_table(p, lane):
    rows = {o * 4: (int(p['q1_td'][o, 0, lane]), 0) for o in range(2)}
    rows.update({16 + o * 4 + i: (int(p['q2_td'][o, i, lane]), 0) for o in range(3) for i in range(2)})
    rows.update({32 + c: tuple(map(int, p['fc_terms'][c, lane])) if lane < 48 else (0, 0) for c in range(4)})
    return rows


def widths(p):
    proof = range_report(p)
    bm = np.array(proof['B_bounds'])
    cp = np.array(proof['conv_product_bounds'])
    cb = np.stack((cp[:, :, 0].min(0), cp[:, :, 1].max(0)), 1)
    aw, pw, tw, fb = [], [], [], []
    for lane in range(49):
        rows = lane_table(p, lane)
        fc = [interval_scale(0, 255, sum(v)) for k, v in rows.items() if k >= 32]
        f = (min(x[0] for x in fc), max(x[1] for x in fc))
        fb.append(f)
        alo, ahi = min(int(bm[lane, 0]), 0), max(int(bm[lane, 1]), 255 if lane < 48 else 0)
        aw.append(bits_for(alo, ahi))
        plo, phi = min(int(cb[lane, 0]), f[0]), max(int(cb[lane, 1]), f[1])
        pw.append(bits_for(plo, phi))
        partial = [interval_scale(0, 255, t) if key >= 32 else interval_scale(int(bm[lane, 0]), int(bm[lane, 1]), t)
                   for key, terms in rows.items() for t in terms]
        tw.append(max(aw[-1], pw[-1], bits_for(min(x[0] for x in partial), max(x[1] for x in partial))))
    hwidth, vwidth, offset = [], [], 0
    for _, _, kr, kc in BLOCKS:
        h = {}
        for row in range(kr + 1):
            for col in range(2):
                h[row, col] = bounds_sum([interval_scale(*map(int, cb[offset + row * (kc + 1) + j]), int(co))
                                          for j, co in enumerate(A[kc][col]) if co])
        v = [bounds_sum([interval_scale(*h[j, col], int(co)) for j, co in enumerate(A[kr][row]) if co])
             for row in range(2) for col in range(2)]
        hwidth.append(max(bits_for(*x) for x in h.values()))
        vwidth.append(max(bits_for(*x) for x in v))
        offset += (kr + 1) * (kc + 1)
    f4 = [bounds_sum(fb[i:i + 3]) for i in range(0, 48, 3)]
    f5 = [bounds_sum(f4[i:i + 4]) for i in range(0, 16, 4)]
    return dict(B_bits=aw, product_bits=pw, term_bits=tw, horizontal_bits=hwidth, vertical_bits=vwidth,
                fc_group3_bits=max(bits_for(*x) for x in f4), fc_group12_bits=max(bits_for(*x) for x in f5),
                proof_scope='All independent input bytes 0..255; includes separate SP2 partials')


def complexity(p):
    """Single explicit proxy; not estimated area/power, and no latency reduction claim."""
    w = widths(p)
    return dict(product_register_payload_bits=sum(w['product_bits']),
                nonzero_conv_coefficients=int(np.count_nonzero(p['q1_td']) + np.count_nonzero(p['q2_td'])),
                nonzero_fc_terms=int(np.count_nonzero(p['fc_terms'])),
                engine_requests_per_patch=288 + 96 + 4, fc_requests_per_patch=4,
                measured_ppa=False)


def engine(p, backend):
    validate(p)
    if backend not in ('mul', 'shift'):
        raise ValueError('mul/shift implementation required')
    source = (ROOT / 'source_v28a/pfdw_pipe49_shiftadd_engine_v28a.sv').read_text()
    start = source.index('    generate')
    stop = source.index('    endgenerate', start) + len('    endgenerate')
    w = widths(p)
    text = ['    generate']
    for lane in range(49):
        aw, pw, tw = w['B_bits'][lane], w['product_bits'][lane], w['term_bits'][lane]
        text += [f'        if(1) begin : G_LANE_{lane}',
                 f'            localparam integer AW={aw},PW={pw},TW={tw};',
                 '            logic signed [AW-1:0] p2_a_q;',
                 '            logic signed [PW-1:0] p3_p_q;',
                 f'            wire signed [TW-1:0] a_ext={sx("p2_a_q", aw, tw)};',
                 "            wire [5:0] key={p2_is_fc,p2_tag[15],p2_tag[3:0]};"]
        rows = lane_table(p, lane)
        if backend == 'shift':
            text += ['            logic signed [TW-1:0] term0,term1;',
                     '            wire signed [TW-1:0] product=$signed(term0)+$signed(term1);',
                     "            always_comb begin term0='0;term1='0;case(key)"]
            def expr(term):
                if not term:
                    return "'0"
                if abs(term) & (abs(term) - 1):
                    raise ValueError('Non-PoT term in shift engine')
                shift = abs(term).bit_length() - 1
                return ('-' if term < 0 else '') + '($signed(a_ext) <<< ' + str(shift) + ')'
            for key, terms in rows.items():
                text.append(f"                6'd{key}:begin term0={expr(terms[0])};term1={expr(terms[1])};end")
            text.append('                default:begin end endcase end')
        else:
            cw = bits_for(min(sum(x) for x in rows.values()), max(sum(x) for x in rows.values()))
            text += [f'            logic signed [{cw-1}:0] coefficient;',
                     '            wire signed [TW-1:0] product=$signed(a_ext)*$signed(coefficient);',
                     "            always_comb begin coefficient='0;case(key)"]
            for key, terms in rows.items():
                text.append(f"                6'd{key}:coefficient={literal(sum(terms), cw)};")
            text.append('                default:begin end endcase end')
        text += [f"            assign p3_p[{lane}]={sx('p3_p_q', pw)};",
                 '            always_ff @(posedge clk) begin',
                 f'                if(p1_valid) p2_a_q<=p2_a_comb[{lane}][AW-1:0];',
                 '                if(p2_valid) p3_p_q<=product[PW-1:0];',
                 '            end', '        end']
    text.append('    endgenerate')
    source = source[:start] + '\n'.join(text) + source[stop:]
    source = source.replace('pfdw_pipe49_shiftadd_engine_v28a', 'v28_dash_engine')
    source = source.replace('output logic signed [19:0]', 'output logic signed [31:0]')
    source = source.replace('output logic signed [15:0] fc_sum', 'output logic signed [31:0] fc_sum')
    for name, width in [('p4_fc_grp', w['fc_group3_bits']), ('p5_fc_grp4', w['fc_group12_bits'])]:
        source = re.sub(r'logic signed \[\d+:0\] ' + name + r'\[', f'logic signed [{width-1}:0] {name}[', source)
    for i, suffix in enumerate(('33', '32', '23', '22')):
        source = re.sub(r'logic signed \[\d+:0\] p4_h' + suffix + r'\[',
                        f"logic signed [{w['horizontal_bits'][i]-1}:0] p4_h{suffix}[", source)
        source = re.sub(r'logic signed \[\d+:0\] p5_b' + str(i) + r'\[',
                        f"logic signed [{w['vertical_bits'][i]-1}:0] p5_b{i}[", source)
    for j in range(4):
        terms = ['(' + sx(f'p5_b{i}[{j}]', w['vertical_bits'][i]) + f' >>> {shift})'
                 for i, shift in enumerate((2, 1, 1, 0))]
        source = re.sub(r'        y\[' + str(j) + r'\]=[^\n]+', f"        y[{j}]=" + '+'.join(terms) + ';', source)
    source = source.replace('logic signed [15:0] fc_mod16;', 'logic signed [31:0] fc_sum32;')
    source = re.sub(r'        fc_mod16=[^\n]+', '        fc_sum32=' + '+'.join(sx(f'p5_fc_grp4[{i}]', w['fc_group12_bits']) for i in range(4)) + ';', source)
    source = source.replace('fc_sum<=fc_mod16;', 'fc_sum<=fc_sum32;')
    for name in ('00', '01', '10', '11'):
        index = ('00', '01', '10', '11').index(name)
        source = source.replace(f'conv_y{name}<=y[{index}][19:0]', f'conv_y{name}<=y[{index}]')
    source = '// DASH specialization of supplied V28A: ' + backend + ', parallel FC SP2, signed32 outputs.\n' + source[source.index('`timescale'):]
    return source, w


def core(p):
    source = (ROOT / 'source_v28a/chip_pfdw_fc_v28a.sv').read_text()
    body = source[source.index('    localparam ST_STREAM'):source.rindex('endmodule')]
    start = body.index('    // Layer-specific scale restoration')
    stop = body.index('    function automatic [2:0] add_mod7', start)
    helpers = ['    localparam integer C1_RESTORE_SHIFT=0,C2_RESTORE_SHIFT=0;']
    for function, key in [('get_b1', 'b1'), ('get_b2', 'b2'), ('get_fcb', 'bfc')]:
        helpers += [f'function automatic signed [31:0] {function}(input integer idx);begin case(idx)']
        helpers += [f'{i}:{function}={literal(v)};' for i, v in enumerate(p[key])]
        helpers += [f'default:{function}=0;endcase end endfunction']
    helpers += ["function automatic [7:0] quant_u8(input signed [31:0] raw,input integer shift);",
                'reg signed [63:0] base,rem,half;begin base=$signed(raw)>>>shift;',
                "if(shift>0)begin rem=$signed(raw)-(base<<<shift);half=64'sd1<<<(shift-1);",
                'if(rem>half||(rem==half&&base[0]))base=base+1;end',
                'if(base<0)quant_u8=0;else if(base>255)quant_u8=255;else quant_u8=base[7:0];end endfunction']
    for function, key in [('conv1_q', 's1'), ('conv2_q', 's2')]:
        helpers.append(f"function automatic signed [11:0] {function}(input signed [31:0] raw,bias32);begin {function}={{4'd0,quant_u8(raw+bias32,{int(p[key])})}};end endfunction")
    helpers += ['function automatic [7:0] max4_relu_a8(input signed [11:0] a,b,c,d);reg signed [11:0] m;begin',
                'm=a;if(b>m)m=b;if(c>m)m=c;if(d>m)m=d;max4_relu_a8=m[7:0];end endfunction',
                'logic signed [31:0] scores[0:3];integer score_clear;',
                'assign logits={scores[3],scores[2],scores[1],scores[0]};\n']
    body = body[:start] + '\n'.join(helpers) + body[stop:]
    body = body.replace('signed [19:0]', 'signed [31:0]').replace('signed [15:0] rsp_fc_sum', 'signed [31:0] rsp_fc_sum')
    body = body.replace('signed [11:0] best_score', 'signed [31:0] best_score').replace('signed [11:0] fc_score_now', 'signed [31:0] fc_score_now')
    body = body.replace('signed [16:0] fc_class_sum', 'signed [31:0] fc_class_sum')
    body = re.sub(r'    logic (?:signed )?\[\d+:0\] (fc_sum_mod16|fc_base12|fc_rem|fc_low9);\n', '', body)
    body = body.replace('pfdw_pipe49_shiftadd_engine_v28a u_engine', 'v28_dash_engine u_engine')
    for suffix in ('00', '01', '10', '11'):
        body = body.replace(f'rsp_y{suffix}[19:0]', f'rsp_y{suffix}[31:0]')
    start = body.index('        // Exact restore=4 FC score')
    stop = body.index('\n    end', start)
    body = body[:start] + '        fc_class_sum=$signed(rsp_fc_sum);\n        fc_score_now=fc_class_sum+get_fcb(rsp_fc_class);' + body[stop:]
    body = body.replace("fc_issue_count < 5'd10", "fc_issue_count < 5'd4")
    body = body.replace('fc_issue_class<9', 'fc_issue_class<3').replace('rsp_fc_class==9', 'rsp_fc_class==3')
    body = body.replace("4'd9", "2'd3").replace("best_score <= -12'sd2048;", "best_score <= 32'sh80000000;")
    body = body.replace("best_score<=-12'sd2048;", "best_score<=32'sh80000000;")
    body = body.replace('            decision <= 0;', '            for(score_clear=0;score_clear<4;score_clear=score_clear+1)scores[score_clear]<=0;\n            decision <= 0;')
    body = body.replace('            if(rsp_valid && rsp_is_fc) begin', '            if(rsp_valid && rsp_is_fc) begin\n                scores[rsp_fc_class]<=fc_score_now;')
    body = re.sub(r'//[^\n]*', '', body)
    return '''`timescale 1ps/1ps
// Supplied V28A streaming controller adapted to four DASH grades.
// One prime cycle, continuous 784 bytes, per-patch synchronous active-low reset.
module v28_dash_core(input logic clk,rst_n,input logic [7:0] data_in,
 output logic [1:0] decision,output logic valid_out_6,output wire [127:0] logits);
''' + body + 'endmodule\n'


def generate(p, folder, backend='shift'):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text, w = engine(p, backend)
    (folder / 'v28_dash_engine.sv').write_text(text)
    (folder / 'v28_dash_core.sv').write_text(core(p))
    (folder / 'v28_dash_top.sv').write_text('''`timescale 1ps/1ps
module v28_dash_top(input wire clk,rst_n,input wire [7:0] data_in,
 output wire [1:0] decision,output wire valid_out_6,output wire [127:0] logits);
 v28_dash_core u_core(clk,rst_n,data_in,decision,valid_out_6,logits);
endmodule
''')
    (folder / 'files.f').write_text('v28_dash_engine.sv\nv28_dash_core.sv\nv28_dash_top.sv\n')
    write_json(folder / 'widths.json', w)
    write_json(folder / 'numeric_contract.json', dict(weight_bits=p['weight_bits'].tolist(), prune=p['prune'].tolist(),
        conv='PoT1', fc='parallel SP2, one request per class', classes=4, fc_requests=4,
        activation='train-calibrated RNE, ReLU, saturate U8', bias_score='signed32, full U8 interval proof',
        legacy_MNIST_wrap_slice_reproduced=False, original_V28A_weights_reused=False, ppa='NOT_MEASURED'))
    return folder
