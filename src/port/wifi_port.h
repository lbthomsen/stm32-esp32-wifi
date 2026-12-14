/*
 * wifi_port.h - what the Wi-Fi host library needs from the platform.
 *
 * The library (esp_hosted/ and esp_at/) is plain C11 with no MCU headers,
 * no RTOS and no dynamic memory. Everything chip specific is behind the
 * functions below. A port implements all of them in one C file
 * (port/<platform>/wifi_port_<platform>.c) and adds its own init function,
 * which the application calls before the library's init.
 *
 * Ports: stm32 (STM32 HAL: SPI with DMA, EXTI, one timer, the DWT counter).
 *
 * The link to the ESP is an SPI master with four GPIOs:
 *   CS  (out)  chip select, driven by the library through wifi_port_cs()
 *   HS  (in)   handshake from the ESP, rising edges reported as events
 *   DR  (in)   data ready from the ESP (ESP-Hosted only), rising edges reported
 *   EN  (out)  the ESP's reset, open drain
 * The SPI mode and clock are the port's (or the application's) business:
 * ESP-Hosted uses mode 3, ESP-AT mode 0.
 *
 * Context: wifi_port_event_cb_t runs in interrupt context. All other library
 * code runs from the application's main loop. The port must deliver events
 * at one interrupt priority (they must not nest).
 */

#ifndef WIFI_PORT_H_
#define WIFI_PORT_H_

#include <stdint.h>
#include <stddef.h>

/* --- Time ------------------------------------------------------------------ */

// Milliseconds since start, wrapping at 2^32.
uint32_t wifi_port_millis(void);

void wifi_port_delay_ms(uint32_t ms);

// A fast free running counter for short waits and edge timing, wrapping at
// 2^32 (a CPU cycle counter, or a 1 MHz timer), and its rate.
uint32_t wifi_port_hires(void);
uint32_t wifi_port_hires_per_us(void);

/* --- Concurrency --------------------------------------------------------- */

// Mask the link interrupts (or all interrupts) and return the previous state.
uint32_t wifi_port_irq_save(void);
void wifi_port_irq_restore(uint32_t state);

// Orders memory accesses between the main loop and the interrupt side.
#define WIFI_PORT_BARRIER() __atomic_thread_fence(__ATOMIC_SEQ_CST)

/* --- Identity -------------------------------------------------------------- */

// A 32 bit value unique to this chip (folded from its unique ID).
uint32_t wifi_port_unique_id(void);

// Short lower case platform name, used for the DHCP hostname ("<name>-<id>").
const char* wifi_port_name(void);

/* --- SPI link to the ESP ------------------------------------------------- */

typedef enum {
    WIFI_PORT_EVT_HS_RISE,      // HS went high
    WIFI_PORT_EVT_DR_RISE,      // DR went high
    WIFI_PORT_EVT_TIMER,        // the one-shot timer expired
    WIFI_PORT_EVT_XFER_DONE,    // the transfer started by wifi_port_spi_xfer() finished
    WIFI_PORT_EVT_XFER_ERROR,   // ...or failed
} wifi_port_event_t;

typedef void (*wifi_port_event_cb_t)(wifi_port_event_t evt);

// Set up the link (DMA, edge interrupts, timer) and send events to cb.
// Leaves CS high and the SPI clock at its idle level.
void wifi_port_link_init(wifi_port_event_cb_t cb);

// Turn the link's edge interrupts on or off (pending edges are cleared on).
void wifi_port_link_irq_enable(int on);

int wifi_port_hs(void);             // 1 when HS is high
int wifi_port_dr(void);             // 1 when DR is high
int wifi_port_hs_edge_pending(void); // an HS edge whose event hasn't been delivered yet
void wifi_port_cs(int level);       // 0 = selected
void wifi_port_en(int level);       // 0 = ESP held in reset

// Start a full duplex transfer of len bytes; ends with XFER_DONE or
// XFER_ERROR. The buffers must stay valid (and DMA reachable) until then.
// Returns 0 if started.
int wifi_port_spi_xfer(const uint8_t *tx, uint8_t *rx, uint16_t len);

// Stop a running transfer (no event follows).
void wifi_port_spi_abort(void);

// The SPI clock in Hz (for status output).
uint32_t wifi_port_spi_hz(void);

// One-shot timer: TIMER event in about us microseconds. Does nothing if the
// timer is already running.
void wifi_port_timer_start(uint32_t us);

#endif /* WIFI_PORT_H_ */
