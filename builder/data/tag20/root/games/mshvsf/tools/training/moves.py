"""The moves the dummy can answer with (row REVERSAL MOVE): slot of the command in the fighter's object,
last step (twice the number of directions) and buttons, from the command tables in the fighters' code
(calls of 0x80042018, 0x80042c88 and 0x800437d0). Slot 0: buttons only."""

MOVES = [
    {},  # APOCALYPSE
    {"OPTIC BLAST": (0x180, 6, "p"), "OPTIC SWEEP": (0x1a8, 6, "p"), "GENE SPLICE": (0x198, 6, "p"),
     "CYCLONE KICK": (0x1b8, 6, "k"), "RAPID PUNCH": (0x1b0, 8, "p"), "NECK BREAKER DROP": (0x1a0, 8, "k"),
     "+MEGA OPTIC BLAST": (0x190, 6, "pp"), "+SUPER OPTIC BLAST": (0x188, 6, "pp")},  # CYCLOPS
    {"SHIELD SLASH": (0x1a0, 6, "p"), "STARS AND STRIPES": (0x198, 6, "p"), "CHARGING STAR": (0x1a8, 6, "k"),
     "BACKFLIP": (0x1b0, 10, "p"), "+FINAL JUSTICE": (0x188, 6, "pp"), "+HYPER CHARGING STAR": (0x190, 6, "kk"),
     "+HYPER STARS AND STRIPES": (0x180, 6, "pp")},  # CAPTAIN AMERICA
    {"GAMMA SLAM": (0x1a8, 6, "p"), "GAMMA TORNADO": (0x190, 10, "p"), "GAMMA CHARGE": (0x180, 8, "k"),
     "GAMMA CHARGE UP": (0x198, 8, "k"), "+GAMMA WAVE": (0x1a0, 6, "pp"), "+GAMMA CRUSH": (0x188, 6, "pp")},  # HULK
    {"BERSERKER BARRAGE": (0x1a0, 6, "p"), "TORNADO CLAW": (0x198, 6, "p"), "DRILL CLAW": (0, 0, "b+d"),
     "+BERSERKER BARRAGE X": (0x190, 6, "pp"), "+BERSERKER CHARGE": (0x1a8, 6, "pp"), "+WEAPON X": (0x188, 6, "pp"),
     "+FATAL CLAW": (0x180, 6, "kk")},  # WOLVERINE
    {"MYSTIC SMASH": (0x190, 8, "k"), "MYSTIC STARE": (0x188, 8, "p"), "DEVITALIZATION": (0x198, 10, "k"),
     "+CHAOS SPLIT": (0x1a8, 6, "kk"), "+CHAOS DIMENSION": (0x1a0, 6, "pp")},  # SHUMA-GORATH
    {"CARBONADIUM COIL": (0x188, 6, "p"), "OMEGA STRIKE": (0x198, 6, "k"), "+OMEGA DESTROYER": (0x180, 6, "pp")},  # OMEGA RED
    {"WEB BALL": (0x188, 6, "p"), "WEB THROW": (0x198, 10, "p"), "SPIDER STING": (0x180, 6, "p"),
     "WEB SWING": (0x190, 6, "k"), "+MAXIMUM SPIDER": (0x1a0, 6, "pp"), "+CRAWLER ASSAULT": (0x1a8, 6, "kk")},  # SPIDER-MAN
    {"DARK THUNDER": (0x190, 10, "p"), "INFERNO": (0x198, 10, "p"), "+ARMAGEDDON": (0x180, 6, "pp"),
     "+HEART OF DARKNESS": (0x188, 6, "kk"), "+JUDGMENT DAY": (0x1a8, 6, "pp")},  # BLACKHEART
    {"HADOUKEN": (0x180, 6, "p"), "SHORYUKEN": (0x188, 6, "p"), "TATSUMAKI SENPUUKYAKU": (0x190, 6, "k"),
     "+SHINKUU HADOUKEN": (0x1a8, 6, "pp"), "+SHIN SHORYUKEN": (0x1b8, 6, "pp"),
     "+SHINKUU TATSUMAKI": (0x1b0, 6, "kk")},  # RYU
    {"HADOUKEN": (0x180, 6, "p"), "SHORYUKEN": (0x188, 6, "p"), "TATSUMAKI SENPUUKYAKU": (0x190, 6, "k"),
     "+SHOURYUU REPPA": (0x1b0, 6, "pp"), "+SHINRYUUKEN": (0x1b8, 6, "kk"),
     "+SHIPPUU JINRAI KYAKU": (0x1c8, 6, "kk")},  # KEN
    {"KIKOUKEN": (0x180, 10, "p"), "SEN'EN SHUU": (0x190, 10, "k"), "TENSHOU KYAKU": (0x188, 6, "k"),
     "+KIKOUSHOU": (0x198, 6, "pp"), "+SENRETSU KYAKU": (0x1a0, 6, "kk"), "+HAZAN TENSHOU KYAKU": (0x1a8, 6, "kk")},  # CHUN-LI
    {"YOGA FIRE": (0x180, 6, "p"), "YOGA FLAME": (0x188, 10, "p"), "YOGA BLAST": (0x190, 10, "k"),
     "YOGA TELEPORT": (0x198, 6, "ppp"), "FLYING": (0x1c8, 6, "kk"), "+YOGA INFERNO": (0x1b8, 6, "pp"),
     "+YOGA STRIKE": (0x1c0, 6, "kk")},  # DHALSIM
    {"DOUBLE LARIAT": (0, 0, "ppp"), "QUICK DOUBLE LARIAT": (0, 0, "kkk"), "BANISHING FLAT": (0x190, 6, "p"),
     "SCREW PILEDRIVER": (0x198, 8, "p"), "FLYING POWERBOMB": (0x1a0, 10, "k"),
     "AERIAL RUSSIAN SLAM": (0x1b0, 6, "k"), "+FINAL ATOMIC BUSTER": (0x1a8, 8, "pp")},  # ZANGIEF
    {"PSYCHO SHOT": (0x180, 10, "p"), "PSYCHO FIELD": (0x1c0, 10, "p"), "DOUBLE KNEE PRESS": (0x188, 10, "k"),
     "HEAD PRESS": (0x1a0, 8, "k"), "SOMERSAULT SKULL DIVER": (0x1a8, 8, "p"), "BISON WARP": (0x1d0, 6, "pp"),
     "FLYING": (0x1c8, 6, "kk"), "+PSYCHO CRUSHER": (0x1b8, 6, "pp"), "+KNEE PRESS NIGHTMARE": (0x1b0, 6, "kk")},  # M.BISON
    {"GOU HADOUKEN": (0x180, 6, "p"), "GOU SHORYUKEN": (0x188, 6, "p"), "TATSUMAKI ZANKUUKYAKU": (0x190, 6, "k"),
     "ASHURA SENKUU": (0x1b0, 6, "ppp"), "+MESSATSU GOU SHOURYUU": (0x1d0, 6, "pp"),
     "+MESSATSU GOU HADOU": (0x1a8, 6, "pp")},  # AKUMA
    {"SHOUOU KEN": (0x180, 6, "p"), "HADOUKEN": (0x190, 6, "p"), "SHUNPUU KYAKU": (0x188, 6, "k"),
     "+MIDARE ZAKURA": (0x198, 6, "pp"), "+SHINKUU HADOUKEN": (0x1a8, 6, "pp"), "+HARU ICHIBAN": (0x1b0, 6, "kk")},  # SAKURA
    {"SUPER FANTASTIC TREASURE": (0x188, 6, "p"), "POWERFUL ROLLING ARMS": (0x198, 6, "k"),
     "GREAT FIGHTING JUMP": (0x1a8, 6, "p"), "+HYPER STRONG MIRACLE TREASURE": (0x180, 6, "pp"),
     "+ULTRA VARIETY PRIVATE MEMORIES": (0x190, 6, "kk"), "+ULTIMATE GRAND CHAMPION JUMP": (0x1a0, 6, "pp")},  # NORIMARO
    {"GADOUKEN": (0x180, 6, "p"), "KOURYUUKEN": (0x188, 6, "p"), "DANKUUKYAKU": (0x190, 6, "k"),
     "PREMIUM SIGN": (0x1d0, 6, "k"), "+SHINKUU GADOUKEN": (0x198, 6, "pp"), "+KOURYUU REKKA": (0x1a0, 6, "kk"),
     "+HISSHOU BURAIKEN": (0x1a8, 6, "kk")},  # DAN
    {"CYBER GOU HADOUKEN": (0x180, 6, "p"), "CIRCUIT GOU SHORYUKEN": (0x188, 6, "p"),
     "LIGHTNING ZANKUUKYAKU": (0x190, 6, "k"), "ASHURA SENKUU": (0x1b0, 6, "ppp"),
     "+SCRAMBLE GOU PUNCH": (0x1d0, 6, "pp"), "+HIGH MEGA GOU BEAM": (0x1a8, 6, "pp")},  # CYBER-AKUMA
    {"DOUBLE LARIAT": (0, 0, "ppp"), "QUICK DOUBLE LARIAT": (0, 0, "kkk"), "VODKA FIRE": (0x1b8, 6, "p"),
     "SCREW PILEDRIVER": (0x198, 8, "p"), "FLYING POWERBOMB": (0x1a0, 10, "k"),
     "AERIAL RUSSIAN SLAM": (0x1b0, 6, "k"), "+FINAL ATOMIC BUSTER": (0x1a8, 8, "pp"),
     "+SIBERIAN BLIZZARD": (0x1c0, 8, "kk")},  # MECH-ZANGIEF
    {"HADOUKEN": (0x190, 6, "p"), "SHOUOU KEN": (0x180, 6, "p"), "SHUNPUU KYAKU": (0x188, 6, "k"),
     "ASHURA WARP": (0x1d0, 6, "ppp"), "+SHINKUU HADOUKEN": (0x1b8, 6, "pp"), "+MIDARE ZAKURA": (0x198, 6, "kk"),
     "+HARU ICHIBAN": (0x1b0, 6, "kk")},  # DARK SAKURA
    {"SONIC BOOM": (0x180, 8, "p"), "SOMERSAULT SHELL": (0x188, 8, "k"), "+SHADOW BREAK": (0x190, 6, "pp"),
     "+CROSS SHADOW BLITZ": (0x1a0, 6, "kk"), "+SHADOW JUSTICE": (0x198, 6, "kk")},  # SHADOW
]
MOVES += [MOVES[2], MOVES[8], MOVES[7]]       # U.S. AGENT, MEPHISTO, ARMORED SPIDER-MAN
