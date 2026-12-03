# KNU IDEC CCDC - V25-H / ASAP7
# Fixed-model multiplierless PFDW:
# W566 + A88 + Conv PoT1 + temporal FC SP2 + M67 channel pruning.
export PLATFORM               = asap7

export SYNTH_HDL_FRONTEND      = slang
export SYNTH_MEMORY_MAX_BITS   = 4096



export ABC_AREA                 = 1
export CORE_UTILIZATION         = 40
export CORE_ASPECT_RATIO        = 1
export CORE_MARGIN              = 2
export PLACE_DENSITY            = 0.65
export TNS_END_PERCENT          = 100
export EQUIVALENCE_CHECK       ?= 1
export REMOVE_CELLS_FOR_EQY     = TAPCELL*
export DESIGN_NAME = chip_v28a_top
export DESIGN_NICKNAME = chip_v28a
export VERILOG_FILES = $(DESIGN_HOME)/src/chip_v28a/chip_v28a_top.v $(DESIGN_HOME)/src/chip_v28a/chip_pfdw_fc_v28a.sv $(DESIGN_HOME)/src/chip_v28a/pfdw_pipe49_shiftadd_engine_v28a.sv
export SDC_FILE = $(DESIGN_HOME)/asap7/chip_v28a/constraint.sdc
