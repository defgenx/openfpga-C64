# Full-system simulation (Verilator)

`core_top` (the real Pocket top: `core_bridge_cmd`, `c64_media`, `ddram_psram`, `c64_top`,
`autostart`, `hid_c64`, video) with the real C64 machine from C64_MiSTer, an Analogue APF host/target
model and a 16-bit SDR SDRAM model. It exercises the PRG / T64 / CRT / TAP path that `sim/media_tb.sv`
only covers against a model of the C64 side.

    make -C sim/system            # build (first time: converts the VHDL in Docker) and run all tests
    make -C sim/system prg        # boot + PRG only (also: boot, t64, crt, tap, turbo, zp, osk)
    make -C sim/system carts      # one cartridge of each supported mapping, CARTJOBS=4 at a time
    make -C sim/system TRACE=1 ARGS="+dump_from=637000 +dump_to=640000"   # FST in work/system.fst

A run takes ~2 minutes of wall time per simulated second of C64 time (boot is 0.58 s sim time).
Needs verilator >= 5.052, python3, docker with `hdlc/ghdl:yosys`.

## What is real, converted, stubbed

| Part | How |
|------|-----|
| core_top, core_bridge_cmd, c64_media, c64_top, ddram_psram/psram, autostart, hid_c64, osk, c64_video | real RTL, unmodified |
| sdram.v, cartridge.v, reu.v, mos6526.v, c1351, c1530, tape_subsystem/tap_scanner/tap_time_map/tape_counter, rtcF83, SID | real RTL (SID: copies in `work/sid` with `function(wire ..)` turned into `input`, which Verilator cannot parse) |
| fpga64_sid_iec (6510/T65, VIC-II, buslogic, keyboard, rgbcolor), video_sync | VHDL converted with `ghdl synth --out=verilog` (`gen_vhdl.py`, `ghdl_conv.sh`, `post_ghdl.py`). `cpu_6510.vhd` from `src/fpga/core` as in the core. Patches on the copy only: `work.T65` instantiation, static port actual, `when others` on a few case statements, ports renamed to the lower case c64_top.sv uses |
| kernal / chargen ROMs (`dprom`) | `dprom` replaced by generated Verilog ROMs (`work/dprom_*.v`) loaded with `$readmemh` from the `.mif` files converted by `gen_vhdl.py` |
| pll_c64 / pll_cfg | stub: PAL 31.526 MHz clk_sys (31720 ps), clk64 exactly 2x with coinciding rising edges, locked at 20 us. The reconfiguration is modelled: pll_cfg keeps K (register 7) and 'start' (register 2); the PLL drops `locked` for 60 us and then runs at 74.25 MHz x (7 + K/2^32) / 9 for clk64 (NTSC: 32.727 MHz clk_sys) |
| mf_datatable, altddio_out, scfifo | behavioural models (`stubs.sv`) |
| SDRAM chip | `sdram_model.sv`: 4 banks x 8192 x 1024 x 16, CL / BL from the mode register, DQM, auto-precharge; counts protocol errors (tRCD, closed bank, open-bank ACTIVE, mode register not set); `peek8` backdoor uses the controller's address map |
| iec_drive (1541 + 1581, Dolphin ROM, parallel port) | real RTL from `rtl/iec_drive`, `c1541_logic.sv` from `src/fpga/core` as in the core (`gen_drive.py`: ROM `.mif` -> `$readmemh`); its VHDL (`T65`, `iecdrv_via6522`) converted with GHDL like the C64 (`t65_drv_conv.v`, `via_drv.v`; `BCD_en` tied to its VHDL default 1) |
| sound_i2s | stubbed (no audio) |
| PSRAM (cram0) | real `ddram_psram`/`psram` on `psram_model.sv`: 8 MB async CellularRAM, multiplexed address, checks t_vp/t_avs/t_avh/t_cvs/t_wp/t_dw/t_aw and the 70/20 ns read access times (data is garbage before it is valid), `err` counter, peek8/poke8 backdoors |
| APF | `tb_system.sv`: bridge read/write, host commands (poll for 0x4F4B), datatable, target-command servicing (see below) |

## APF model: what was assumed

* Boot order: `0x0010` reset enter, `0x0011` reset exit, datatable (id/size per slot, size 0), `0x008F`
  (`+order=1` puts reset exit last). The task text gave this order; real APF may differ.
* Target commands are polled by reading `0xF8001000` every ~0.7 us; `0x0140` is acknowledged at once with `0x6F6B0000`.
* `0x0180` read: parameters from `0xF8001020..2C`, then `0x62750000`, then the data as 32 bit bridge
  writes (first byte in bits 31:24, one word every `+gap` = 2 clk_74a cycles, bytes past the length are 0), then `0x6F6B0000`.
* A file pick: datatable words `{id}`, `{size}` at `0xF8002000 + 8*slot`, then host command `0x008A`.
  `core_bridge_cmd` holds `dataslot_update` for 2 cycles; that is the template's behaviour, not a guess.
* Real APF bridge timing (gaps between writes, polling period, latency of the SD card) is not modelled.

## Files

`tb_system.sv` testbench and APF model, `sdram_model.sv`, `stubs.sv`, `gen_vhdl.py` / `ghdl_conv.sh` /
`ghdl_docker.sh` / `post_ghdl.py` (VHDL conversion), `gen_sid.py`.
Everything generated is under `work/` (git-ignored).

## Tests

| target | what | sim time / wall time (several runs in parallel on a busy machine) |
|--------|------|------|
| `make` (boot, turbo, prg x2, t64, crt, tap) | default suite on one boot, with the real 1541/1581 present | 4 s / 8.5 min, 30 checks |
| ntsc | Video register = NTSC: PLL reconfig (K written, `locked` drops), C64 reset, 32.73 MHz, READY, PRG | 2 s / 4 min, 15 checks |
| disk | D64 picked (0x008A) at the prompt, G64 built by c64_media in PSRAM == `sim/gcr_ref.py`, autostart LOAD"*",8,1 + RUN, signature | 5 s / 16 min, 9 checks; signature 4.2 s after the mount |
| g64 | the same program as a G64: copied byte for byte into PSRAM | 5 s / 16 min, 9 checks |
| dboot | disk already in the datatable at boot (persisted disk, boot scan) | 4.4 s / 15 min, 6 checks |
| wb | program SAVEs "OUT" over IEC; the D64 held by the APF model must hold file, directory entry and BAM | 9 s / 25 min, 15 checks; flush 0.23 s after SAVE returns |
| wb2 | SAVE a 25-block "OUT", scratch it (`S0:OUT`), SAVE it again (default DolphinDOS kernal and drive ROM): closed PRG, 25 blocks, chain holds the second SAVE, sectors allocated in the BAM | 15 s / 55 min, 14 checks |
| wb4 | tracks 1-17 full in the BAM, SAVE "OUT" (600 bytes) with the DolphinDOS kernal and drive ROM: lands on track 19, closed PRG, 3 blocks, data, BAM | 9 s / 30 min, 15 checks |
| stop | SAVE "OUT" (600 bytes) after SEI, CIA1 IRQs off and `$91` = 0, as Wizball+'s high-score saver does, with the DolphinDOS kernal and drive ROM: closed PRG, 3 blocks, data, BAM (DolphinDOS's fast SAVE reads `$91` = 0 as STOP; `core/cpu_6510.vhd` hides that case) | 10 s / 48 min, 14 checks |
| d81 | the same disk as D81 (1581) | 5 s / 13 min, 9 checks |
| zp | a CPU write to `$00`/`$01` stores the VIC-II's phi1 byte in RAM, and the 6510 port takes the CPU's | 2 s / 4 min, 7 checks |
| carts | the 17 cartridges of `gen_crt.py` (8K, 16K, Ultimax, Ocean, Magic Desk, EasyFlash, Zaxxon, freezers...), one simulation each: each checks all its banks from C64 code | 0.4-1.5 s each, 3 checks each |
| osk | a Zaxxon-type cartridge waits for J through the KERNAL; pad 1 opens the on-screen keyboard and types it; the cartridge then checks its ROMH banks | 0.4 s / 1.5 min, 7 checks |
| seq | PRG, cartridge, PRG while the cartridge runs, cartridge (the third pick waits 4 s for the core to remove the cartridge) | 8 s / 30 min, 7 checks |

`+test=vice +prg=<hex> +prgsize=<bytes>` runs a VICE testprog and reads its `$D7FF` result (the programs are
not in the repo; `general/ram0001/test1.prg` covers `$00`/`$01`).

`gen_disk.py` writes the images and programs (`work/disk/*.hex`, `disk.vh`). The APF model also serves
Dataslot Write (0x0184): like the Pocket, it reads the core's write buffer one word ahead (file word *i* is
bridge word *i*+1) and updates the slot's file.

`+screen=1` prints the C64 screen text once per simulated second (useful while a LOAD runs).

Other plusargs (in `ARGS`):

* `+rom=<hex> [+romsize=<bytes>]`: picks a System ROM file (BASIC + KERNAL + 1541 ROM, one byte per
  line, default 49152 bytes) in slot 5 after the boot, before the test. ROM files are not in the repo.
  `make disk ARGS="+rom=work/rom/x.hex"` checks that a disk loads with that ROM set.
* `+disk_s=<n>`: how long the disk test waits for the program, in seconds of C64 time (default 120).
* `+drvwatch`: prints drive 8's CPU writes to `$4000-$7FFF` and what they land on (RAM board, or the
  RAM / VIA mirrors of a stock 1541).
* `+stdrom`: stock kernal and 1541 ROM instead of the built-in DolphinDOS pair.
c1581_drv.sv is copied with T65's open `rdy/abort_n/nmi_n/so_n` tied to 1: they rely on VHDL port defaults
that Verilator does not apply (without it the 1581 CPU is halted and LOAD hangs at SEARCHING FOR *).
