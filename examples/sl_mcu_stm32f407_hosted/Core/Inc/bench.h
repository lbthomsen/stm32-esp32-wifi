/*
 * bench.h - benchmark helpers shared by both examples (same file in each).
 *
 * The benchmark runs over the HTTP server (ESP-AT allows only one TCP
 * server, so both examples use port 80 for it):
 *   GET  /bench/tx?n=N   reply with N bytes of bench_pattern() (STM32 -> PC)
 *   POST /bench/rx?n=N   read an N byte body, check it against the pattern,
 *                        reply "rx <bytes> <ms> <bad>" (PC -> STM32)
 *   GET  /bench/stats    plain text key=value lines: boot timing, SPI clock
 *                        and the transport's counters
 * bench/wifi_bench.py on the PC drives it.
 */

#ifndef BENCH_H_
#define BENCH_H_

#include <stdint.h>
#include <stddef.h>

#define BENCH_MAX_BYTES (64u * 1024u * 1024u)

typedef enum {
    BENCH_ESP_READY = 0,    // coprocessor / ESP-AT answered after reset
    BENCH_WIFI_JOINED,      // associated with the access point
    BENCH_GOT_IP,           // DHCP lease
    BENCH_EVENT_COUNT
} bench_event_t;

typedef enum {
    BENCH_NONE = 0,
    BENCH_TX,
    BENCH_RX,
    BENCH_STATS
} bench_request_t;

// Note the HAL tick of an event (first time only; 0 = not yet).
void bench_mark(bench_event_t ev);
uint32_t bench_tick(bench_event_t ev);

// Byte `index` of the test data: printable ASCII, period 94.
static inline uint8_t bench_pattern(uint32_t index) {
    return (uint8_t) ('!' + index % 94u);
}

// Fill buf with the pattern bytes starting at `index`.
void bench_fill(uint8_t *buf, size_t len, uint32_t index);

// Count the bytes of data that don't match the pattern starting at `index`.
uint32_t bench_check(const uint8_t *data, size_t len, uint32_t index);

// Parse a request line's method and path. Returns the request type and the
// n= byte count (clamped to BENCH_MAX_BYTES) in *n.
bench_request_t bench_parse(const char *method, const char *path, uint32_t *n);

// SPI1 clock in Hz, from the prescaler actually programmed.
uint32_t bench_spi_hz(void);

#endif /* BENCH_H_ */
