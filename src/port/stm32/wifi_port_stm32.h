/*
 * wifi_port_stm32.h - the STM32 HAL port of the Wi-Fi host library.
 *
 * Needs from the CubeMX project (main.h):
 *   SPI1_CS, SPI1_HS, SPI1_DR, SPI1_RST pin defines (GPIO_Port and _Pin),
 *   HS and DR as rising edge EXTI inputs, CS as push-pull output, RST (EN)
 *   as open drain output, and the SPI peripheral set up as master.
 * Uses on its own (set up here, not in CubeMX):
 *   DMA2 stream 0 / stream 3, channel 3 (SPI1 RX / TX), TIM7, the DWT counter.
 * Defines DMA2_Stream0_IRQHandler, DMA2_Stream3_IRQHandler, TIM7_IRQHandler,
 * HAL_SPI_TxRxCpltCallback, HAL_SPI_ErrorCallback and HAL_GPIO_EXTI_Callback.
 *
 * Written for the STM32F4 with SPI1. Other STM32 families need the DMA
 * request set-up and the timer clock looked at.
 */

#ifndef WIFI_PORT_STM32_H_
#define WIFI_PORT_STM32_H_

#include "main.h"

// Call once, after the CubeMX init and before the library's init.
void wifi_port_stm32_init(SPI_HandleTypeDef *hspi);

#endif /* WIFI_PORT_STM32_H_ */
