Synthetic incoming 0x062 (Skills Update) packets for `test_p062.lua`, hex of the whole packet as the `incoming chunk`
event passes it (4-byte header included). Built to the layout in Windower `addons/libs/packets/fields.lua`
(incoming 0x062, lines 3121-3138): craft skills at 0xE0, one 16-bit word per craft (skill ids 48-57), Rank bits 0-4,
Level bits 5-14, Capped bit 15. They are not live captures.

- `p062-ranks.hex`   the crafts of the example character (Alchemy 9 Amateur, Cooking 10 Recruit, Woodworking 1, Leathercraft 1)
- `p062-capped.hex`  Alchemy 10 Amateur capped, Cooking 20 Recruit capped
- `p062-bitedges.hex` field edges (rank 31, level 1023, capped) to check the bit split
- `p062-zeros.hex`   an all-zero buffer: must be refused (never report zeros)
- `p062-short.hex`   truncated before the craft block: must be refused
