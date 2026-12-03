"""Prepare BASELINE flow inputs only. No hard-wiring of trained parameters."""
import argparse,json,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from integer import load,validate
from data import sha256
def main():
    p=argparse.ArgumentParser();p.add_argument('--weights',required=True);p.add_argument('--out',required=True)
    p.add_argument('--scope',choices=['top','engine'],default='top')
    p.add_argument('--clock-period',type=float,default=700);p.add_argument('--allow-synthetic',action='store_true');a=p.parse_args()
    w=Path(a.weights).resolve();out=Path(a.out).resolve();m=json.loads((w/'manifest.json').read_text())
    if any(m['optimization_applied'].values()):raise ValueError('Unoptimized baseline only')
    syn=m['provenance'].startswith('SYNTHETIC')
    if syn and not a.allow_synthetic:raise ValueError('Synthetic weights; use --allow-synthetic only for flow checks')
    validate(load(w/'weights_int.npz'))
    if a.clock_period<=0 or any(c.isspace() for c in str(out)):raise ValueError('positive period and output path without whitespace')
    out.mkdir(parents=True,exist_ok=True)
    target='baseline_top' if a.scope=='top' else 'baseline_engine49'
    ports='rst_n cfg_valid cfg_kind* cfg_addr* cfg_data* start in_valid pixel_in* out_ready' if a.scope=='top' else 'rst_n req_valid req_fc req_tag* req_tile* req_kernel* req_fca* req_fcw*'
    for f in (ROOT/'rtl').glob('*.sv'):shutil.copy2(f,out/f.name)
    shutil.copy2(w/'config_writes.mem',out/'config_writes.mem')
    sdc=f'''# Confirm the time unit of the first Liberty. Default 700 assumes ASAP7 ps.
create_clock -name core_clk -period {a.clock_period:g} [get_ports clk]
set_input_delay {a.clock_period*.2:g} -clock core_clk [get_ports {{{ports}}}]
set_output_delay {a.clock_period*.2:g} -clock core_clk [all_outputs]
set_clock_uncertainty {a.clock_period*.05:g} [get_clocks core_clk]
# Do NOT tie cfg ports or spatial registers to trained constants: that applies specialization.
'''
    (out/'constraint.sdc').write_text(sdc)
    files=' '.join(str(out/n) for n in ['baseline_booth.sv','baseline_engine49.sv','baseline_top.sv'])
    (out/'config.mk').write_text(f'''export PLATFORM = asap7
export DESIGN_NAME = {target}
export DESIGN_NICKNAME = yaho_dash_b0_{a.scope}
export SYNTH_HDL_FRONTEND = slang
export SYNTH_MEMORY_MAX_BITS = 65536
export VERILOG_FILES = {files}
export SDC_FILE = {out/'constraint.sdc'}
export ABC_AREA = 1
export CORE_UTILIZATION = 40
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN = 2
export PLACE_DENSITY = 0.65
''')
    (out/'vivado.tcl').write_text('set target_top '+target+'\nset timed_input_ports {'+ports+'}\n'+'''# Vivado 2024.1, run from this folder: vivado -mode batch -source vivado.tcl -tclargs PART
if {$argc != 1} {error "Pass FPGA PART"}
read_verilog -sv [glob *.sv]
synth_design -top $target_top -part [lindex $argv 0]
create_clock -name core_clk -period 10.0 [get_ports clk]
set_input_delay 2.0 -clock core_clk [get_ports $timed_input_ports]
set_output_delay 2.0 -clock core_clk [all_outputs]
opt_design
place_design
route_design
report_utilization -file utilization.rpt
report_timing_summary -file timing.rpt
report_power -file power_vectorless.rpt
write_checkpoint -force routed.dcp
''')
    (out/'run_manifest.json').write_text(json.dumps(dict(status='FLOW_INPUTS_ONLY_NOT_SYNTHESIZED',weights_sha256=sha256(w/'weights_int.npz'),
        synthetic=syn,clock_period=a.clock_period,unit='Confirm ASAP7 Liberty',scope=a.scope,target_top=target,runtime_weights_live=True,
        calibration_loading='Exclude one-time cfg loading from inference-only energy; report separately.'),indent=2)+'\n');print(out/'config.mk')
if __name__=='__main__':main()
