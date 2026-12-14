/*
 * at_spi.h - ESP-AT over SPI, host side transport (no RTOS).
 *
 * ESP-AT's SPI interface is the ESP "slave HD" (half duplex) protocol:
 * every transaction is an 8 bit command, an 8 bit address and 8 dummy bits,
 * followed by the data phase. A handshake line (HS) from the ESP says
 * "ask me": the host then reads the slave status and either reads the data
 * the ESP has for it or writes the data it asked to send.
 *
 * The transport moves a plain byte stream in both directions; the AT layer
 * on top splits it into lines. The transfers run from interrupts (HS edge
 * and SPI DMA completion, through wifi_port.h); the main loop only fills and
 * empties the rings.
 */

#ifndef AT_SPI_H_
#define AT_SPI_H_

#include <stdint.h>
#include <stddef.h>

#define AT_SPI_MAX_CHUNK        4092    // ESP-AT's DMA limit per transfer
#define AT_SPI_RX_RING_SIZE     4096
#define AT_SPI_TX_RING_SIZE     4096    // must hold a whole AT_SEND_MAX payload plus the command

typedef struct {
    uint32_t transactions;
    uint32_t rx_bytes;
    uint32_t tx_bytes;
    uint32_t seq_errors;
    uint32_t len_errors;
    uint32_t spi_errors;
    uint32_t rx_overflows;
    uint32_t stale_status;      // status reads that repeated an already read packet (skipped)
    uint32_t rx_deferred;       // packets left with the ESP until the RX ring had room
} at_spi_stats_t;

// Set up the link (wifi_port_link_init) and reset the ESP.
void at_spi_init(void);

// Pulse the ESP's EN pin and drop all buffered data.
void at_spi_reset_esp(void);

// Safety net for missed edges and stuck transfers; call from the main loop.
void at_spi_poll(void);

// Queue bytes for the ESP. Returns the number accepted (may be less than len).
size_t at_spi_write(const void *data, size_t len);
size_t at_spi_tx_free(void);

// Take bytes received from the ESP. Returns the number copied.
size_t at_spi_read(void *data, size_t max);

const at_spi_stats_t* at_spi_get_stats(void);

#endif /* AT_SPI_H_ */
