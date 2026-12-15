# Benchmark: ESP-AT vs ESP-Hosted on the STM32F407

Both examples measured on the same bench on 2026-12-09, with the same benchmark service and the same PC-side script:

- `sl_mcu_stm32f407_at`: ESP-AT v5.0.1.0 over SPI, TCP/IP stack on the ESP32-C3.
- `sl_mcu_stm32f407_hosted`: ESP-Hosted v3.1.0 over SPI (full duplex), lwIP 2.2.1 on the STM32.

## Summary (SPI at 10.5 MHz, both examples as committed)

| | ESP-AT | ESP-Hosted |
|---|---:|---:|
| Ping RTT, 56 B (median / p95) | **2.1 / 6.0 ms** | 5.3 / 8.9 ms |
| Ping RTT, 1400 B (median / p95) | **3.0 / 6.8 ms** | 6.2 / 9.8 ms |
| Ping jitter (mean consecutive difference) | 1.4 ms | 1.4 ms |
| TCP connect (median) | **3.5 ms** | 5.5 ms |
| HTTP transaction, `GET /bench/tx?n=0` (median) | 35.2 ms | **18.5 ms** |
| TCP STM32 → PC, 1 MB (median) | 0.39 Mbit/s | **1.91 Mbit/s** |
| TCP PC → STM32, 1 MB (median) | 2.10 Mbit/s | **4.72 Mbit/s** |
| Boot to IP (F407 reset → DHCP lease, median of 5) | **2.36 s** | 3.79 s (10.0 s with lwIP's default DHCP ACD check) |
| Flash (text + data) | **29.4 KB** | 82.9 KB |
| Static RAM (data + bss) | **26.0 KB** | 75.8 KB |
| SPI errors during the full run | 0 | 0 |
| Failed transfers (all runs that day) | 5 of about 45 large STM32 → PC transfers, 1 of about 18 PC → STM32 | **none** |
| Highest working SPI clock (tested 5.25 / 10.5 / 21 / 42 MHz) | 10.5 MHz | **21 MHz** |

(KB = 1000 bytes. Mbit/s is payload bytes × 8 over the PC-side wall time, including the TCP connect.)

In short: ESP-AT answers pings faster and boots faster, because the ESP answers ICMP and runs DHCP itself without
touching SPI. It is also a third of the size. ESP-Hosted moves bulk data 2.2× (PC → STM32) to 5× (STM32 → PC)
faster, scales with the SPI clock, and had no failed transfers.

## Bench

- STM32F407VE (Streamline MCU blade, Backplane 5, Streamline Connect), 168 MHz, Debug build configuration.
- ESP32-C3 dev board on USB power, prebuilt images from `firmware/`.
- SPI1 at 10.5 MHz (APB2 84 MHz / 8) unless noted. SCK/MOSI/MISO pins at `GPIO_SPEED_FREQ_LOW` for the runs on this page (now `GPIO_SPEED_FREQ_HIGH`, see the README's pin speed note).
- Access point "stm32", RSSI -42 dBm at the C3. The PC (Linux) is wired to the same /16 network.
- No other traffic generated on purpose. The AP and network are shared with normal home traffic.

## What was measured, and how

The benchmark runs over each example's HTTP server on port 80, because ESP-AT allows only one TCP server. The
same endpoints are in both examples (`src/common/bench.h`, `src/common/bench.c`, each example's `http_server.c`):

| Endpoint | Purpose |
|---|---|
| `GET /bench/tx?n=N` | STM32 sends N bytes of a test pattern (printable ASCII, period 94). The PC checks every byte. |
| `POST /bench/rx?n=N` | PC sends N bytes of the same pattern. The STM32 checks every byte and replies `rx <bytes> <ms> <bad>`. |
| `GET /bench/stats` | key=value text: SPI clock, boot timing marks, the transport's counters. |

Boot timing marks are HAL ticks since the F407 reset (which resets the C3 through EN):
`esp_ready_ms` (ESP-AT "ready" / ESP-Hosted init event), `wifi_joined_ms` (AT+CWJAP OK / Wi-Fi CONNECTED event),
`got_ip_ms` (IP known to the host).

PC side, in `bench/`:

```bash
python3 bench/wifi_bench.py <ip> --label esp_at --json bench/results/esp_at_10m5.json
```

```bash
python3 bench/boot_times.py <ip> -n 5 --json bench/results/esp_at_boot.json
```

`wifi_bench.py` runs, in order: 500 pings each at 56, 512 and 1400 bytes payload (50 ms interval);
100 HTTP transactions (`GET /bench/tx?n=0`, new connection each); then tx and rx at 16 KB, 256 KB and 1 MB,
5 times each. `--quick` cuts this to 50 pings, 20 transactions and 2 repeats (used for the clock sweep).
`boot_times.py` resets the F407 over SWD (OpenOCD) and polls `/bench/stats` until the IP mark appears.
Raw results are in `bench/results/*.json`.

## Results in detail (10.5 MHz)

### Ping (500 per size)

| Payload | ESP-AT min / median / p95 / max | loss | ESP-Hosted min / median / p95 / max | loss |
|---:|---|---:|---|---:|
| 56 B | 1.6 / 2.1 / 6.0 / 17.1 ms | 1.8 % | 4.7 / 5.3 / 8.9 / 16.4 ms | 2.0 % |
| 512 B | 1.8 / 2.4 / 6.1 / 16.9 ms | 6.4 % | 5.3 / 5.6 / 9.3 / 21.3 ms | 2.0 % |
| 1400 B | 2.4 / 3.0 / 6.8 / 15.8 ms | 5.6 % | 4.8 / 6.2 / 9.8 / 24.0 ms | 1.8 % |

With ESP-AT the C3's own lwIP answers the ping; the STM32 isn't involved. With ESP-Hosted every echo request and
reply crosses SPI and is answered by lwIP on the STM32, which adds about 3 ms at 10.5 MHz (about 1.5 ms at 21 MHz).
The 2-6 % loss is similar on both and comes with no SPI errors, so it looks like the radio link rather than SPI.

### HTTP transaction (100, new TCP connection each)

| | ESP-AT | ESP-Hosted |
|---|---:|---:|
| TCP connect, median | 3.5 ms | 5.5 ms |
| Full transaction (connect, request, reply, close), min / median | 33.2 / 35.2 ms | 17.0 / 18.5 ms |

The ESP-AT reply is an AT+CIPSEND followed by an AT+CIPCLOSE, each a command/response exchange over SPI. That's
where the 35 ms goes. Both examples had a few 1-2.5 s outliers, which are TCP SYN retransmissions (1 s) after a lost
packet. They line up with the ping loss.

### TCP throughput (Mbit/s, 5 runs each, min / median / max)

| Direction | Size | ESP-AT | ESP-Hosted |
|---|---:|---|---|
| STM32 → PC | 16 KB | 0.08 / 0.68 / 0.75 | 2.13 / 2.52 / 3.03 |
| STM32 → PC | 256 KB | 0.41 / 0.44 / 0.62 | 1.10 / 1.35 / 4.79 |
| STM32 → PC | 1 MB | 0.39 / 0.39 / 0.61 | 1.23 / 1.91 / 2.94 |
| PC → STM32 | 16 KB | 1.47 / 1.49 / 1.52 | 2.54 / 3.10 / 3.32 |
| PC → STM32 | 256 KB | 0.88 / 1.98 / 2.36 (4 of 5 ok) | 3.61 / 5.71 / 5.96 |
| PC → STM32 | 1 MB | 1.65 / 2.10 / 2.13 | 4.62 / 4.72 / 5.42 |

All data arrived intact: every byte was checked, and no run had a bad byte.

- **ESP-AT STM32 → PC** is limited by the AT protocol, not by SPI: each 2 KB chunk (`AT_SEND_MAX`) is an
  `AT+CIPSEND` → `>` → data → `SEND OK` exchange that takes 35-45 ms. Halving the SPI clock didn't change it.
  Forcing immediate ACKs on the PC (TCP_QUICKACK) didn't either, so it isn't delayed ACK. Larger chunks or ESP-AT's
  passthrough mode would be the way to speed it up.
- **ESP-AT PC → STM32** streams `+IPD` data as it arrives, about 2 Mbit/s at 10.5 MHz.
- **ESP-Hosted** is limited by the SPI frame rate (one Ethernet frame per 1600-byte transaction) and by lwIP's small
  windows (`TCP_WND` and `TCP_SND_BUF` = 4 × MSS). The STM32 → PC spread (1.1-4.8 Mbit/s) comes from Wi-Fi
  retransmissions hitting the 4-segment send window.

### Boot to IP (5 resets each, median; ms after F407 reset)

| Mark | ESP-AT | ESP-Hosted, ACD check on (lwIP default) | ESP-Hosted, ACD check off (committed) |
|---|---:|---:|---:|
| ESP ready | 1228 | 1054 | 1054 |
| Wi-Fi joined | 2355 | 3744 | 3756 |
| IP | **2360** | 10000 | 3794 |

- ESP-AT keeps the last network in its NVS and auto-joins as it boots. Our AT+CWJAP then rejoins once more (the
  known nit), so its "joined" mark is the second join. It still has the IP 2.4 s after reset.
- ESP-Hosted scans before connecting (about 2.7 s from ready to joined, the scan list goes to the console).
- With the check on, ESP-Hosted's IP was at exactly 10.0 s every time, because lwIP 2.2 turns on `LWIP_DHCP_DOES_ACD_CHECK` by default:
  before using the leased address it runs RFC 5227 conflict detection (ARP probes with 1-2 s gaps, then a 2 s announce
  wait). With `#define LWIP_DHCP_DOES_ACD_CHECK 0` in `lwipopts.h` the IP comes 40 ms after association.
  The example now has the check off. The other measurements
  were taken with the check still on; it only affects the time to the first IP.

### SPI clock sweep (quick runs: 2 repeats, 50 pings)

| SPI clock | ESP-AT | ESP-Hosted |
|---:|---|---|
| 5.25 MHz | ping 2.1 ms, tx 0.47, rx 1.98 Mbit/s (1 MB) | ping 9.1 ms, tx 0.98, rx 2.91 Mbit/s (1 MB) |
| 10.5 MHz | ping 2.1 ms, tx 0.39, rx 2.10 Mbit/s (1 MB, full run) | ping 5.3 ms, tx 1.91, rx 4.72 Mbit/s (1 MB, full run) |
| 21 MHz | **no link**: ESP-AT never sends "ready" (endless EN resets) | ping 3.6 ms, tx 1.88-3.88, rx 5.35-8.50 Mbit/s, 0 errors |
| 42 MHz | not tried | **no link**: no init event (above the C3 SPI slave's 40 MHz limit) |

ESP-Hosted runs cleanly at 21 MHz, so the pins at `GPIO_SPEED_FREQ_LOW` and the wiring handle 21 MHz. ESP-AT's
failure at 21 MHz looks specific to its SPI protocol on the C3 (the ESP "slave HD" protocol, mode 0, versus
ESP-Hosted's full duplex mode 3). Not investigated further.

### Footprint (Debug configuration, `arm-none-eabi-size`)

| | text | data | bss | Flash (text + data) | RAM (data + bss) |
|---|---:|---:|---:|---:|---:|
| ESP-AT | 29320 | 116 | 25908 | 29436 | 26024 |
| ESP-Hosted | 82828 | 116 | 75636 | 82944 | 75752 |
| Benchmark code's share, ESP-AT | +1632 | 0 | +96 | | |
| Benchmark code's share, ESP-Hosted | +1496 | 0 | +1664 | | |

Most of ESP-Hosted's extra RAM is lwIP: a 16 KB heap (`MEM_SIZE`), a 16 × 1536 byte pbuf pool, and the SPI frame
queues. The ESP-AT example's RAM is mostly the SPI rings and DMA buffers (4 × 4 KB).

### Reliability

- **ESP-Hosted:** no failed transfers and no SPI errors (checksum, header, HAL) in any run, at 5.25, 10.5 or 21 MHz.
- **ESP-AT:** the full 10.5 MHz run had no SPI errors, but across all runs that day 5 of about 45 large STM32 → PC
  transfers (256 KB-1 MB) failed. Either an AT+CIPSEND got no `SEND OK` within 5 s (wifi_at's liveness check then
  resets the ESP, and the link recovers in about 2.5 s), or ESP-AT answered `SEND ERROR` mid-stream.
  One PC → STM32 256 KB run stalled for over 5 s and the server closed the link. Neither has been tracked down yet.

## Changes made for the benchmark

- Both examples: `bench.c`/`bench.h` (same file in both), the `/bench/...` endpoints in `http_server.c`, and the
  boot timing marks. Benchmark requests aren't logged to the console, so the blocking UART doesn't skew the timing.
- ESP-AT `at_spi.c`: receive flow control. Before, a packet from the ESP that didn't fit in the 4 KB RX ring was
  cut short (counted as `rx_overflows`, data lost). Now the host leaves the packet with the ESP until the main loop
  has drained the ring (`rx_deferred` counts these), so TCP flow control holds back the sender instead. The full
  10.5 MHz run hit this 43 times (`rx_deferred`); each would have been lost data before.
- ESP-Hosted `http_server.c`: the connection's idle timer now restarts on every ACK, so a long reply isn't cut off
  after 5 s.

## ESP32-S3 (2026-12-14)

The same `sl_mcu_stm32f407_hosted` build with an ESP32-S3 running `firmware/esp32s3_esp_hosted.bin` instead
of the C3 (wiring in the README, "Moving from the C3 to the S3"). SPI 10.5 MHz, RSSI -41 dBm. Full run plus a
second throughput-only run; raw results in `bench/results/esp_hosted_s3_10m5.json` and `esp_hosted_s3_boot.json`.

| | ESP-Hosted, C3 (2026-12-09) | ESP-Hosted, S3 |
|---|---:|---:|
| Ping RTT, 56 B (median / p95) | 5.3 / 8.9 ms | 5.5 / 10.6 ms |
| Ping RTT, 512 B (median / p95) | 5.6 / 9.3 ms | 5.7 / 11.4 ms |
| Ping RTT, 1400 B (median / p95) | 6.2 / 9.8 ms | 6.2 / 14.4 ms |
| TCP connect (median) | 5.5 ms | 5.9 ms |
| HTTP transaction (median) | 18.5 ms | 19.9 ms |
| TCP STM32 → PC, 16 KB / 256 KB / 1 MB | 2.52 / 1.35 / 1.91 Mbit/s | 2.06-2.47 / 1.19-1.20 / 1.16-1.44 Mbit/s |
| TCP PC → STM32, 16 KB / 256 KB / 1 MB | 3.10 / 5.71 / 4.72 Mbit/s | 2.88-3.00 / 3.55-5.41 / 4.42-4.63 Mbit/s |
| Boot to IP (median of 5) | 3.79 s | 3.78 s |
| SPI errors, failed transfers | 0, 0 | 0, 0 |

Ping loss at 1400 B was 13 % in the full run and 2.5 % in a repeat (200 pings), so that was the air, not the
link. At 16 KB and 256 KB the S3 is close to the C3; only the 1 MB STM32 → PC transfer was clearly slower, in both S3 runs; the coprocessor configuration differs only in the
pins and CPU clock, and the two chips were not measured on the same day.

### ESP-AT on the S3 (unofficial build)

ESP-AT has no S3 support; `at_firmware/build_esp32s3.sh` links ESP-AT's ESP32-S2 AT core library into an S3
build (`firmware/esp32s3_esp_at.bin`). Same wiring, unchanged `sl_mcu_stm32f407_at`, SPI 10.5 MHz. Raw results
in `bench/results/esp_at_s3_10m5.json` and `esp_at_s3_boot.json`.

| | ESP-AT, C3 (2026-12-09) | ESP-AT, S3 |
|---|---:|---:|
| Ping RTT, 56 B (median / p95) | 2.1 / 6.0 ms | 2.1 / 8.4 ms |
| Ping RTT, 512 B (median / p95) | 2.4 / 6.1 ms | 2.3 / 6.9 ms |
| Ping RTT, 1400 B (median / p95) | 3.0 / 6.8 ms | 2.6 / 7.6 ms |
| TCP connect (median) | 3.5 ms | 3.1 ms |
| HTTP transaction (median) | 35.2 ms | 22.9 ms |
| TCP STM32 → PC, 16 KB / 256 KB / 1 MB | 0.68 / 0.44 / 0.39 Mbit/s | 1.05 / 0.47 / 0.55 Mbit/s |
| TCP PC → STM32, 16 KB / 256 KB / 1 MB | 1.49 / 1.98 / 2.10 Mbit/s | 2.05 / 2.53 / 2.76 Mbit/s |
| Boot to IP (median of 5) | 2.36 s | 1.63 s |
| Failed transfers | 5 of about 45 large STM32 → PC that day | 0 of 30 |
| SPI errors counted | 0 | 1 (no failed transfer) |

## Reproducing

1. Put the bench in the wanted mode (README, "Switching between the examples").
2. Find the STM32's IP on the console (or the DHCP server).
3. Run `wifi_bench.py` and `boot_times.py` as above.
4. For the clock sweep, change `hspi1.Init.BaudRatePrescaler` in `Core/Src/main.c` (`SPI_BAUDRATEPRESCALER_16` /
   `_8` / `_4` / `_2` = 5.25 / 10.5 / 21 / 42 MHz), rebuild and flash. `/bench/stats` reports the clock actually set.

With this hybridlink OpenOCD was only reliable at `adapter speed 480` once the examples were running heavy SPI
traffic, and `target/stm32f4x.cfg` raises the speed to 8 MHz in its reset-init handler. Add
`-c "stm32f4x.cpu configure -event reset-init { adapter speed 480 }"` to keep it down.
