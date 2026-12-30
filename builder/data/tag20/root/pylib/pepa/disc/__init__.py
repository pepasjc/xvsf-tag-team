"""Generic CD image handling for every system: raw sectors (EDC/ECC), cue sheets,
ISO9660 read/patch/append/re-layout, CHD conversion.

    from pepa.disc import sector, cue, iso9660, chd
    img = iso9660.IsoImage("game.bin", writable=True)
    img.write_file("SLPS_001.54", data)
"""
