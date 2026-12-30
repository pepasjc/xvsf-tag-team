"""The moves the dummy can answer with (row REVERSAL MOVE): slot of the command in the fighter's object, last step
(twice the number of directions) and buttons, from the command tables in the fighters' code (calls of 0x800566d0;
the slots 0x1a8 and 0x208 to 0x238 are shared ones).  Commands that only work in the air are left out."""

# fighter: {command as in trn_commands.h: slot}
SLOTS = {
    1: {"236p": 0x1C0, "63214p": 0x1B0, "236k": 0x1E0, "214k": 0x1D0, "236pp": 0x1B8, "236kk": 0x1D8},
    2: {"236p": 0x1D0, "623p": 0x1C8, "236k": 0x1D8, "63214p": 0x1E0, "236pp": 0x1B8, "236kk": 0x1C0, "623pp": 0x1B0},
    3: {"236p": 0x1D8, "63214p": 0x1C0, "236pp": 0x1D0, "236kk": 0x1E0, "214pp": 0x1B8},
    4: {"236p": 0x1D0, "623p": 0x1C8, "214p": 0x1E8, "236pp": 0x1C0, "623pp": 0x1B8, "623kk": 0x1B0, "214pp": 0x1D8},
    5: {"236p": 0x1B0, "214p": 0x1B8, "623p": 0x1C0, "236pp": 0x1D0, "236kk": 0x1F8, "214kk": 0x1F0},
    6: {"236p": 0x1B0, "63214p": 0x1B8, "236k": 0x1D8, "236pp": 0x1C0, "236kk": 0x1C8},
    7: {"236p": 0x1B8, "623p": 0x1B0, "214k": 0x1C0, "63214p": 0x1C8, "236pp": 0x1D0, "236kk": 0x1D8, "214pp": 0x1E8},
    8: {"236p": 0x1B0, "214p": 0x1B8, "236k": 0x1D0, "214k": 0x1E0, "236kk": 0x1C0, "214kk": 0x1C8, "236pp": 0x1D8},
    9: {"236p": 0x1B0, "623p": 0x1B8, "214k": 0x1C0, "236pp": 0x1D8, "214kk": 0x1E0, "623pp": 0x1E8},
    10: {"236p": 0x1B8, "214p": 0x1C0, "236k": 0x1D8, "214k": 0x1E0, "236pp": 0x1B0, "236kk": 0x1D0},
    11: {"41236p": 0x1B0, "623k": 0x1B8, "63214k": 0x1C0, "236pp": 0x1C8, "236kk": 0x1D0, "623kk": 0x1D8},
    12: {"63214k": 0x1D8, "236pp": 0x1C8, "214pp": 0x1C0, "236kk": 0x1D0},
    13: {"623p": 0x1C0, "41236k": 0x1D0, "623k": 0x1E0, "421d": 0x1F0},
    14: {"236p": 0x1B0, "421p/k": 0x1B8, "623p": 0x1C8, "623k": 0x1D0, "214p": 0x1E0, "236k": 0x1E8, "214k": 0x398,
         "236pp": 0x1C0, "236kk": 0x1F0, "623pp": 0x200},
    15: {"236p": 0x1B8, "623p": 0x1C0, "63214p": 0x1C8, "236pp": 0x1E0, "236kk": 0x1D8, "623pp": 0x1E8},
    16: {"623p": 0x1B8, "236p": 0x1D0, "214k": 0x1E0, "236kk": 0x1C0, "214kk": 0x1C8, "236pp": 0x1D8},
    18: {"236p": 0x1B0, "63214p": 0x1B8, "236k": 0x1D8, "236pp": 0x1C0, "236kk": 0x1C8},
    19: {"236p": 0x1D8, "63214p": 0x1C0, "236pp": 0x1D0, "236kk": 0x1E0, "214pp": 0x1B8},
    20: {"236p": 0x1C0, "236k": 0x1E0, "236pp": 0x1B8, "236kk": 0x1D8},
    21: {"236p": 0x1B0, "623p": 0x1D8, "236k": 0x1C8, "63214k": 0x1C0, "236pp": 0x1B8, "236kk": 0x1E8},
    22: {"236p": 0x1B8, "623p": 0x1C0, "63214p": 0x1C8, "236pp": 0x1D0, "236kk": 0x1D8, "623pp": 0x1E8},
}


def moves(fighters):
    """For trnlib.moves_header: one {row name: (slot, last step, buttons)} a fighter. fighters: read_commands()."""
    out = []
    for i, cells in enumerate(fighters):
        own, slots = {}, SLOTS.get(i, {})
        for name, command in zip(cells[1::2], cells[2::2]):
            if name[0] == ">":
                continue                                # after another move only
            key = command.removeprefix("AIR OK ")
            if key in slots:
                motion = key.rstrip("pk/abcdef")
                # p/k: the punch alone. The game has its own move on LP + LK (0x800564b8), looked at before the commands
                btn = "p" if key.endswith("p/k") else key[len(motion):]
                own[name] = (slots[key], 2 * len(motion), btn)
        assert len(own) == len(slots), f"fighter {i}: {set(slots) - {c.removeprefix('AIR OK ') for c in cells[2::2]}}"
        out.append(own)
    return out
