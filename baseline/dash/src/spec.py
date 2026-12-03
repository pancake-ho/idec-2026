"""Unoptimized video-degradation baseline; V25H transformations are ALL disabled."""
NAME='YAHO-DASH-B0 v2.0'
C1=4;C2=8;CLASSES=3;FC_INPUTS=128;FC_LANES=48
SSIM_THRESHOLDS=(0.90,0.97)
BASELINE=dict(kernel=5,padding='valid',channels=[4,8],weight_bits=[8,8,8],
              activation_bits=[11,11],rounding='nearest_even',accumulator_bits=32)
DISABLED=dict(fixed_td_coefficients=False,pot1=False,sp2=False,coefficient_pruning=False,
              channel_pruning=False,a8_storage=False,lane_width_shaping=False,
              reduced_fc_score=False,codec_banks=False,lora=False,block_mask=False)
def counts():
    conv=4*12*12+8*4*4*4
    return dict(weights=4*25+8*4*25+3*128,biases=4+8+3,conv_requests=conv,
                fc_requests=3*3,total_requests=conv+9,
                direct_valid_products=conv*100+3*128,
                pfdw_valid_products=conv*49+3*128,
                candidate_3_6_conv_requests=3*144+6*3*16,
                candidate_3_6_sp2_fc_requests=3*2*2,
                baseline_pool_bytes=(4*144+8*16)*11//8,
                candidate_3_6_a8_pool_bytes=3*144+6*16)
