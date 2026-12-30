"""Capcom PS1 fighting-game sprite engine (X-Men vs. SF .NSP, MSHvSF / MvC .DSP, Children of the Atom / SFA banks).

Parsers and exact models of the games' tile RLE decoder (dsp, nsp), the re-encoders and their MIPS decoders:
  XVM1 (nsp_mid) / XVH1 (nsp_huff) / XVG1 (nsp_fast2)    XvSF .NSP pixel sections
  DSM1 (dsm, dsmdec.S) / DSH1 (dsh, dshdec.S) / DSX (dsx, dsxdec.S) / DSA1 (dsa, dsadec.S)   .DSP pixel sections
  tile_codec      COTA-style 8x8 4bpp banks (DSM1 / DSX) used by the COTA, SFA, SFA2 and MSH builds
  dsmpatch        EXE patch (dispatch + RLE rewrite + DSM1) placed into dead code (deadscan)
  dlib / cost     assembler wrapper, unicorn runner, R3000 load-delay checker, Beetle cycle model
  dsmtest / dsatest / dsx verify   unicorn tests of the MIPS decoders against the Python models
  hot / ingame / tilecheck         in-game checks through an emulator object (paths.make_emu)
Game file locations: paths.py (config keys DSP_ROOT, DSP_WORK, DSP_DISC, DSP_DISC_DIR, DSP_OBJ, NSP_DIR, DSP_EMU).
The encoders need numba (`uv run --with numba ...`); the MIPS decoders need the MIPS toolchain (config MIPS_PREFIX).
The stock RLE (dsp.decode_tiles: DSP / NSP decode_all, dsp.stock_rle_encode) runs in C when pepa's C kernels are
available (pepa/ck/capcom_dsp.c; docs/web.md "C kernels").
"""
