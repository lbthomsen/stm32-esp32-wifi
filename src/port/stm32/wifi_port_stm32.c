/*
 * wifi_port_stm32.c - the STM32 HAL port of the Wi-Fi host library
 * (see wifi_port.h for the interface, wifi_port_stm32.h for what it needs).
 *
 * The DMA streams (DMA2 stream 0 = SPI1_RX, stream 3 = SPI1_TX, channel 3)
 * are set up here rather than in CubeMX, so regenerating the project can't
 * undo them. Don't also enable SPI1 DMA in CubeMX. Transfer buffers must be
 * in SRAM, not CCM: the DMA can't reach CCM.
 *
 * TIM7 is driven through its registers (the HAL TIM module isn't enabled in
 * the projects): a basic timer, 1 us ticks, one-pulse mode.
 */

#include "wifi_port.h"
#include "wifi_port_stm32.h"

#define LINK_IRQ_PRIORITY   0       // same as the EXTIs (CubeMX), so they never nest

static SPI_HandleTypeDef *spi;
static DMA_HandleTypeDef dma_rx;
static DMA_HandleTypeDef dma_tx;
static wifi_port_event_cb_t event_cb;

/* --- Time, concurrency, identity ---------------------------------------- */

uint32_t wifi_port_millis(void) {
    return HAL_GetTick();
}

void wifi_port_delay_ms(uint32_t ms) {
    HAL_Delay(ms);
}

uint32_t wifi_port_hires(void) {
    return DWT->CYCCNT;
}

uint32_t wifi_port_hires_per_us(void) {
    return SystemCoreClock / 1000000;
}

uint32_t wifi_port_irq_save(void) {
    uint32_t primask = __get_PRIMASK();
    __disable_irq();
    return primask;
}

void wifi_port_irq_restore(uint32_t state) {
    __set_PRIMASK(state);
}

uint32_t wifi_port_unique_id(void) {
    return HAL_GetUIDw0() ^ HAL_GetUIDw1() ^ HAL_GetUIDw2();
}

const char* wifi_port_name(void) {
    return "stm32";
}

/* --- GPIO ------------------------------------------------------------------ */

int wifi_port_hs(void) {
    return HAL_GPIO_ReadPin(SPI1_HS_GPIO_Port, SPI1_HS_Pin) == GPIO_PIN_SET;
}

int wifi_port_dr(void) {
    return HAL_GPIO_ReadPin(SPI1_DR_GPIO_Port, SPI1_DR_Pin) == GPIO_PIN_SET;
}

int wifi_port_hs_edge_pending(void) {
    return __HAL_GPIO_EXTI_GET_IT(SPI1_HS_Pin) != 0;
}

void wifi_port_cs(int level) {
    HAL_GPIO_WritePin(SPI1_CS_GPIO_Port, SPI1_CS_Pin, level ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void wifi_port_en(int level) {
    HAL_GPIO_WritePin(SPI1_RST_GPIO_Port, SPI1_RST_Pin, level ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void wifi_port_link_irq_enable(int on) {
    if (on) {
        __HAL_GPIO_EXTI_CLEAR_IT(SPI1_HS_Pin | SPI1_DR_Pin);
        HAL_NVIC_EnableIRQ(SPI1_HS_EXTI_IRQn);
        HAL_NVIC_EnableIRQ(SPI1_DR_EXTI_IRQn);
    } else {
        HAL_NVIC_DisableIRQ(SPI1_HS_EXTI_IRQn);
        HAL_NVIC_DisableIRQ(SPI1_DR_EXTI_IRQn);
    }
}

// HAL (EXTI interrupt): HS or DR rose.
void HAL_GPIO_EXTI_Callback(uint16_t gpio_pin) {
    if (!event_cb) {
        return;
    }
    if (gpio_pin == SPI1_HS_Pin) {
        event_cb(WIFI_PORT_EVT_HS_RISE);
    } else if (gpio_pin == SPI1_DR_Pin) {
        event_cb(WIFI_PORT_EVT_DR_RISE);
    }
}

/* --- One-shot timer (TIM7) ----------------------------------------------- */

static void timer_init(void) {
    __HAL_RCC_TIM7_CLK_ENABLE();
    // APB1 timers run at twice PCLK1 when the APB1 prescaler isn't 1
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq();
    if ((RCC->CFGR & RCC_CFGR_PPRE1) != RCC_HCLK_DIV1) {
        tim_clk *= 2;
    }
    TIM7->CR1 = TIM_CR1_OPM | TIM_CR1_URS;  // stop after one period; only overflow raises UIF
    TIM7->PSC = tim_clk / 1000000 - 1;      // 1 us per tick
    TIM7->ARR = 0xffff;
    TIM7->EGR = TIM_EGR_UG;                 // load PSC now (URS: no interrupt for this)
    TIM7->SR = 0;
    TIM7->DIER = TIM_DIER_UIE;
    HAL_NVIC_SetPriority(TIM7_IRQn, LINK_IRQ_PRIORITY, 0);
    HAL_NVIC_EnableIRQ(TIM7_IRQn);
}

void wifi_port_timer_start(uint32_t us) {
    if (TIM7->CR1 & TIM_CR1_CEN) {
        return;
    }
    TIM7->ARR = us ? (us > 0xffff ? 0xffff : us) : 1;
    TIM7->CNT = 0;
    TIM7->CR1 |= TIM_CR1_CEN;
}

void TIM7_IRQHandler(void) {
    TIM7->SR = 0;
    if (event_cb) {
        event_cb(WIFI_PORT_EVT_TIMER);
    }
}

/* --- SPI with DMA -------------------------------------------------------- */

int wifi_port_spi_xfer(const uint8_t *tx, uint8_t *rx, uint16_t len) {
    return HAL_SPI_TransmitReceive_DMA(spi, (uint8_t*) tx, rx, len) == HAL_OK ? 0 : -1;
}

void wifi_port_spi_abort(void) {
    HAL_SPI_Abort(spi);
}

uint32_t wifi_port_spi_hz(void) {
    uint32_t br = (spi->Instance->CR1 & SPI_CR1_BR) >> SPI_CR1_BR_Pos;
    // SPI1 (and SPI4..6) sit on APB2, SPI2/SPI3 on APB1
    uint32_t pclk = (spi->Instance == SPI1) ? HAL_RCC_GetPCLK2Freq() : HAL_RCC_GetPCLK1Freq();
    return pclk >> (br + 1);
}

// HAL (DMA interrupt): the transfer finished.
void HAL_SPI_TxRxCpltCallback(SPI_HandleTypeDef *hspi) {
    if (hspi == spi && event_cb) {
        event_cb(WIFI_PORT_EVT_XFER_DONE);
    }
}

// HAL: the transfer failed (DMA or SPI error).
void HAL_SPI_ErrorCallback(SPI_HandleTypeDef *hspi) {
    if (hspi == spi && event_cb) {
        event_cb(WIFI_PORT_EVT_XFER_ERROR);
    }
}

// The DMA stream interrupts (vector names from the startup file)
void DMA2_Stream0_IRQHandler(void) {
    HAL_DMA_IRQHandler(&dma_rx);
}

void DMA2_Stream3_IRQHandler(void) {
    HAL_DMA_IRQHandler(&dma_tx);
}

// DMA for SPI1: both directions byte wide, memory incrementing, normal
// (not circular) mode, no FIFO.
static void dma_init(void) {
    __HAL_RCC_DMA2_CLK_ENABLE();

    dma_rx.Instance = DMA2_Stream0;
    dma_rx.Init.Channel = DMA_CHANNEL_3;
    dma_rx.Init.Direction = DMA_PERIPH_TO_MEMORY;
    dma_rx.Init.PeriphInc = DMA_PINC_DISABLE;
    dma_rx.Init.MemInc = DMA_MINC_ENABLE;
    dma_rx.Init.PeriphDataAlignment = DMA_PDATAALIGN_BYTE;
    dma_rx.Init.MemDataAlignment = DMA_MDATAALIGN_BYTE;
    dma_rx.Init.Mode = DMA_NORMAL;
    dma_rx.Init.Priority = DMA_PRIORITY_HIGH;   // RX must never fall behind (overrun)
    dma_rx.Init.FIFOMode = DMA_FIFOMODE_DISABLE;
    HAL_DMA_Init(&dma_rx);
    __HAL_LINKDMA(spi, hdmarx, dma_rx);

    dma_tx.Instance = DMA2_Stream3;
    dma_tx.Init = dma_rx.Init;
    dma_tx.Init.Direction = DMA_MEMORY_TO_PERIPH;
    dma_tx.Init.Priority = DMA_PRIORITY_MEDIUM;
    HAL_DMA_Init(&dma_tx);
    __HAL_LINKDMA(spi, hdmatx, dma_tx);

    HAL_NVIC_SetPriority(DMA2_Stream0_IRQn, LINK_IRQ_PRIORITY, 0);
    HAL_NVIC_EnableIRQ(DMA2_Stream0_IRQn);
    HAL_NVIC_SetPriority(DMA2_Stream3_IRQn, LINK_IRQ_PRIORITY, 0);
    HAL_NVIC_EnableIRQ(DMA2_Stream3_IRQn);
}

/* --- Set-up ---------------------------------------------------------------- */

void wifi_port_stm32_init(SPI_HandleTypeDef *hspi) {
    spi = hspi;

    // The DWT cycle counter is wifi_port_hires().
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

void wifi_port_link_init(wifi_port_event_cb_t cb) {
    event_cb = cb;
    wifi_port_cs(1);
    dma_init();
    timer_init();

    // Enable the SPI now so SCK sits at its idle level before CS is ever
    // asserted. HAL would otherwise only enable it inside the first
    // transfer, with CS already low, and the ESP would see a spurious clock
    // edge that shifts the whole first frame by one bit.
    __HAL_SPI_ENABLE(spi);
}
