"""pepa systems.ps1.codec.runtime {dsm2,dsm3,dsm4,dsm5,dsm5w,g3,g4} ORIGIN OUTPUT.bin"""
import argparse
from dataclasses import dataclass
from pathlib import Path

from pepa.systems.ps1.codec import toolchain



@dataclass(frozen=True)
class Decoder:
    source: str
    end_symbol: str
    defines: tuple[str, ...] = ()
    alignment: int = 4
    workspace: int = 0  # zeroed bytes following the assembled routine


SPECS = {
    "dsm2": Decoder("dsm.S", "dsm2_end"),
    "dsm3": Decoder("dsm.S", "dsm2_end", ("DSM3",)),
    "dsm4": Decoder("dsm4.S", "dsm4_end"),
    "dsm5": Decoder("dsm5.S", "dsm5_end"),                     # row bytes a multiple of 8
    "dsm5w": Decoder("dsm5.S", "dsm5_end", ("DSM5_ANYW",)),    # any even row bytes
    "g3": Decoder("groups.S", "G2RAM", alignment=128, workspace=2384),
    "g4": Decoder("groups.S", "G2RAM", ("G4",), alignment=128, workspace=2384),
}


def build(codec, origin, outdir=None):
    """Assemble a decoder. The caller reserves any following workspace."""
    spec = SPECS[codec]
    if origin % spec.alignment:
        raise ValueError(f"{codec} requires {spec.alignment}-byte alignment")
    source = Path(__file__).with_name(spec.source)
    code, symbols = toolchain.assemble(str(source), origin, outdir, spec.defines)
    code = code[:symbols[spec.end_symbol] - origin]
    if toolchain.hazards(code, origin):
        raise ValueError("load delay in compiled runtime")
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codec", choices=SPECS)
    parser.add_argument("origin", type=lambda s: int(s, 0))
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    args.output.write_bytes(build(args.codec, args.origin))


if __name__ == "__main__":
    main()
