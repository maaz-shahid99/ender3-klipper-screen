// Relay for the knob screens of Creality's Ender 3 family, 115200 baud
//
//            board TX, RX          press  rotation    buzzer
// default    PB10 PB11 (USART3)    PB14   PB15 PB12   PB13    4.2.2, 4.2.7
// S1         PA2  PA3  (USART2)    PB14   PB15 PB12   PB13    CR-FDM24S1_301
// V3SE       PA2  PA3  (USART2)    PB1    PA11 PA12   PB0     CR4NS200320C13/C14
// SKR3       PA9  PA10 (USART1)    PB5    PD6  PB8    PA15    BTT SKR Mini E3 V3.0
//
// The host sends opaque screen bytes; this file never parses them. Every byte
// is accounted for (sent/dropped counters), so the host can keep a window and
// never overrun the buffer. Knob state is reported as running counters, so a
// lost report is repaired by the next one. It keeps working after a Klipper
// shutdown, and draws "No connection" by itself when the host goes quiet.
//
// Ring buffer and USART setup follow Klipper's own serial.c / serial_irq.c.
//
// This file may be distributed under the terms of the GNU GPLv3 license.

#include "autoconf.h"
#include "board/armcm_boot.h" // armcm_enable_irq
#include "board/gpio.h" // gpio_in_setup
#include "board/io.h" // barrier
#include "board/irq.h" // irq_disable
#include "board/misc.h" // timer_from_us
#include "command.h" // DECL_COMMAND
#include "internal.h" // enable_pclock
#include "sched.h" // DECL_TASK

#if CONFIG_BLUEPRINT_LCD_S1
  DECL_CONSTANT_STR("RESERVE_PINS_blueprint_lcd",
                    "PA2,PA3,PB12,PB13,PB14,PB15");
#elif CONFIG_BLUEPRINT_LCD_V3SE
  DECL_CONSTANT_STR("RESERVE_PINS_blueprint_lcd",
                    "PA2,PA3,PA11,PA12,PB0,PB1");
#elif CONFIG_BLUEPRINT_LCD_SKR3
  DECL_CONSTANT_STR("RESERVE_PINS_blueprint_lcd",
                    "PA9,PA10,PA15,PB5,PB8,PD6");
#else
  DECL_CONSTANT_STR("RESERVE_PINS_blueprint_lcd",
                    "PB10,PB11,PB12,PB13,PB14,PB15");
#endif

#if CONFIG_BLUEPRINT_LCD_S1 || CONFIG_BLUEPRINT_LCD_V3SE
  // On a 4.2.x board PA2 is the BED HEATER, and an idle serial port holds its
  // pin high. In case this firmware ends up on the wrong board, the port stays
  // off until the host asks for it. Klipper only does that after it accepted
  // printer.cfg, and it refuses one that uses PA2 for something else.
  #define WAIT_FOR_HOST 1
  #define LCD_USART USART2
  #define LCD_IRQn USART2_IRQn
  #define GPIO_TX GPIO('A', 2)
  #define GPIO_RX GPIO('A', 3)
#elif CONFIG_BLUEPRINT_LCD_SKR3
  // With the old 128 x 64 screen still plugged in, PA9 is a contact of its knob
  // that closes to ground. So here too the port stays off until Klipper has
  // accepted a printer.cfg that no longer uses these pins.
  #define WAIT_FOR_HOST 1
  #define LCD_USART USART1
  #define LCD_IRQn USART1_IRQn
  #define GPIO_TX GPIO('A', 9)
  #define GPIO_RX GPIO('A', 10)
#else
  #define WAIT_FOR_HOST 0
  #define LCD_USART USART3
  #define LCD_IRQn USART3_IRQn
  #define GPIO_TX GPIO('B', 10)
  #define GPIO_RX GPIO('B', 11)
#endif
#if CONFIG_BLUEPRINT_LCD_V3SE
  #define GPIO_PRESS GPIO('B', 1)
  #define GPIO_KNOB_A GPIO('A', 11)
  #define GPIO_KNOB_B GPIO('A', 12)
  #define GPIO_BUZZER GPIO('B', 0)
#elif CONFIG_BLUEPRINT_LCD_SKR3
  #define GPIO_PRESS GPIO('B', 5)
  #define GPIO_KNOB_A GPIO('D', 6)
  #define GPIO_KNOB_B GPIO('B', 8)
  #define GPIO_BUZZER GPIO('A', 15)
#else
  #define GPIO_PRESS GPIO('B', 14)
  #define GPIO_KNOB_A GPIO('B', 15)
  #define GPIO_KNOB_B GPIO('B', 12)
  #define GPIO_BUZZER GPIO('B', 13)
#endif
DECL_CONSTANT("BLUEPRINT_LCD_VERSION", 1);

// The STM32G0 has a newer kind of serial port, with other register names
#if CONFIG_MACH_STM32G0
  #define LCD_STATUS LCD_USART->ISR
  #define LCD_READ LCD_USART->RDR
  #define LCD_WRITE LCD_USART->TDR
  #define LCD_GOT_BYTE USART_ISR_RXNE_RXFNE
  #define LCD_CAN_WRITE USART_ISR_TXE_TXFNF
  #define LCD_RX_IRQ USART_CR1_RXNEIE_RXFNEIE
  #define LCD_TX_IRQ USART_CR1_TXEIE_TXFNFIE
  #define LCD_PIN_FUNCTION GPIO_FUNCTION(1)
#else
  #define LCD_STATUS LCD_USART->SR
  #define LCD_READ LCD_USART->DR
  #define LCD_WRITE LCD_USART->DR
  #define LCD_GOT_BYTE (USART_SR_RXNE | USART_SR_ORE)
  #define LCD_CAN_WRITE USART_SR_TXE
  #define LCD_RX_IRQ USART_CR1_RXNEIE
  #define LCD_TX_IRQ USART_CR1_TXEIE
  #define LCD_PIN_FUNCTION GPIO_FUNCTION(7)
#endif

#define TX_SIZE 1024 // power of two
#define RX_SIZE 32
#define QUIET_MS 9000
DECL_CONSTANT("BLUEPRINT_LCD_BUFFER", TX_SIZE);

#define CR1_FLAGS (USART_CR1_UE | USART_CR1_RE | USART_CR1_TE   \
                   | LCD_RX_IRQ)

static struct {
    uint8_t tx[TX_SIZE], rx[RX_SIZE];
    volatile uint32_t head, tail; // running byte counts
    volatile uint8_t rx_len, open;
    uint32_t acked, dropped, dropped_acked;
    // knob
    struct gpio_in enc, a, b;
    uint8_t ab, btn, btn_raw, btn_count;
    int8_t quarter;
    volatile int16_t pos;
    volatile uint16_t presses;
    volatile uint8_t knob_dirty;
    // host supervision
    volatile uint32_t quiet;
    volatile uint8_t want_fallback;
    uint8_t in_fallback, fallbacks;
    uint8_t tick;
    // buzzer
    struct gpio_out buzz;
    uint8_t buzz_on;
    volatile uint32_t buzz_left;
    struct timer poll, buzzer;
} lcd;

static struct task_wake lcd_wake;


/****************************************************************
 * Screen serial port
 ****************************************************************/

void
BLUEPRINT_USART_IRQHandler(void)
{
    uint32_t sr = LCD_STATUS;
    if (sr & LCD_GOT_BYTE) {
        uint8_t d = LCD_READ;
        if (lcd.rx_len < RX_SIZE)
            lcd.rx[lcd.rx_len++] = d;
    }
    if (sr & LCD_CAN_WRITE && LCD_USART->CR1 & LCD_TX_IRQ) {
        uint32_t tail = lcd.tail;
        if (tail == lcd.head) {
            LCD_USART->CR1 = CR1_FLAGS;
        } else {
            LCD_WRITE = lcd.tx[tail & (TX_SIZE - 1)];
            lcd.tail = tail + 1;
        }
    }
}

// Queue all of the data or none of it
static int
lcd_queue(const uint8_t *data, uint_fast16_t len)
{
    uint32_t head = lcd.head, i;
    if (!lcd.open)
        return -1;
    if (TX_SIZE - (head - lcd.tail) < len)
        return -1;
    for (i = 0; i < len; i++)
        lcd.tx[(head + i) & (TX_SIZE - 1)] = data[i];
    barrier();
    lcd.head = head + len;
    LCD_USART->CR1 = CR1_FLAGS | LCD_TX_IRQ;
    return 0;
}

void
command_blueprint_lcd_send(uint32_t *args)
{
    uint8_t len = args[0], *data = command_decode_ptr(args[1]);
    lcd.quiet = 0;
    lcd.in_fallback = 0;
    if (lcd_queue(data, len))
        lcd.dropped += len;
}
DECL_COMMAND_FLAGS(command_blueprint_lcd_send, HF_IN_SHUTDOWN,
                   "blueprint_lcd_send data=%*s");

static void
lcd_report(void)
{
    lcd.acked = lcd.tail;
    lcd.dropped_acked = lcd.dropped;
    sendf("blueprint_lcd_state sent=%u dropped=%u fallbacks=%c"
          , lcd.acked, lcd.dropped, lcd.fallbacks);
}

static void
lcd_open(void)
{
    if (lcd.open)
        return;
    enable_pclock((uint32_t)LCD_USART);
    uint32_t pclk = get_pclock_frequency((uint32_t)LCD_USART);
    uint32_t div = DIV_ROUND_CLOSEST(pclk, 115200);
    LCD_USART->BRR = div; // whole part and sixteenths are already in place
#if CONFIG_MACH_STM32G0
    LCD_USART->CR3 = USART_CR3_OVRDIS; // a missed byte must not block the port
#endif
    LCD_USART->CR1 = CR1_FLAGS;
    armcm_enable_irq(BLUEPRINT_USART_IRQHandler, LCD_IRQn, 0);
    gpio_peripheral(GPIO_RX, LCD_PIN_FUNCTION, 1);
    gpio_peripheral(GPIO_TX, LCD_PIN_FUNCTION, 0);
    lcd.quiet = 0;
    lcd.open = 1;
}

void
command_blueprint_lcd_query(uint32_t *args)
{
    lcd_open();
    lcd_report();
    lcd.knob_dirty = 1; // the host needs a starting position for the knob
}
DECL_COMMAND_FLAGS(command_blueprint_lcd_query, HF_IN_SHUTDOWN,
                   "blueprint_lcd_query");


/****************************************************************
 * What the board draws by itself when the Pi goes quiet
 ****************************************************************/

#define TAIL 0xCC, 0x33, 0xC3, 0x3C
#if CONFIG_BLUEPRINT_LCD_V3SE
static const uint8_t fallback_screen[] = {        // 240 x 320, other commands
    TAIL,                                         // end any half-sent command
    0xAA, 0x5F, 0x30, TAIL,                       // backlight
    0xAA, 0x40, 0x9E, 0x1E, 0x09, 0x6C, TAIL,     // colours
    0xAA, 0x52, TAIL,                             // clear to blueprint navy
    0xAA, 0x59, 0x00, 0x08, 0x00, 0x6E, 0x00, 0xE7, 0x00, 0xC8, TAIL,
    0xAA, 0x98, 0x00, 0x2A, 0x00, 0x80, 0x00, 0x02, 0x03, 0xFE, 0xC9,
    0x09, 0x6C,
    'N','o',' ','c','o','n','n','e','c','t','i','o','n', TAIL,
    0xAA, 0x98, 0x00, 0x30, 0x00, 0xA2, 0x00, 0x02, 0x02, 0xEF, 0x9F,
    0x09, 0x6C,
    'W','a','i','t','i','n','g',' ','f','o','r',' ','t','h','e',' ','P','i',
    TAIL,
};
#else
static const uint8_t fallback_screen[] = {
    TAIL,                                     // end any half-sent command
    0xAA, 0x30, 0x20, TAIL,                   // backlight, a TJC takes 6 to 40
    0xAA, 0x01, 0x09, 0x6C, TAIL,             // clear to blueprint navy
    0xAA, 0x05, 0x00, 0x9E, 0x1E, 0x00, 0x10, 0x00, 0xA0,
    0x00, 0xFF, 0x01, 0x30, TAIL,             // frame
    0xAA, 0x11, 0x05, 0xFE, 0xC9, 0x09, 0x6C, 0x00, 0x20, 0x00, 0xB8,
    'N','o',' ','c','o','n','n','e','c','t','i','o','n', TAIL,
    0xAA, 0x11, 0x02, 0xEF, 0x9F, 0x09, 0x6C, 0x00, 0x20, 0x00, 0xE8,
    'W','a','i','t','i','n','g',' ','f','o','r',' ','t','h','e',' ','P','i',
    TAIL,
    0xAA, 0x3D, TAIL,
};
#endif


/****************************************************************
 * Knob, buzzer and housekeeping
 ****************************************************************/

// A late timer makes Klipper stop the printer. Nothing here is that urgent, so
// when the board was busy just skip ahead.
static uint_fast8_t
lcd_reschedule(struct timer *t, uint32_t ticks)
{
    uint32_t next = t->waketime + ticks, now = timer_read_time();
    if (timer_is_before(next, now + timer_from_us(10)))
        next = now + ticks;
    t->waketime = next;
    return SF_RESCHEDULE;
}

static uint_fast8_t
lcd_poll_event(struct timer *t)
{
    // Rotation: count quarter steps, settle at the detent (both high)
    static const int8_t steps[16] = {
        0, -1, 1, 0,  1, 0, 0, -1,  -1, 0, 0, 1,  0, 1, -1, 0 };
    uint8_t ab = (!!gpio_in_read(lcd.a) << 1) | !!gpio_in_read(lcd.b);
    if (ab != lcd.ab) {
        lcd.quarter += steps[(lcd.ab << 2) | ab];
        lcd.ab = ab;
        if (ab == 3) {
            if (lcd.quarter >= 2 || lcd.quarter <= -2) {
                lcd.pos += lcd.quarter > 0 ? 1 : -1;
                lcd.knob_dirty = 1;
            }
            lcd.quarter = 0;
        }
    }
    // Button: same reading for 8 ms
    uint8_t btn = !gpio_in_read(lcd.enc);
    if (btn != lcd.btn_raw) {
        lcd.btn_raw = btn;
        lcd.btn_count = 0;
    } else if (btn != lcd.btn && ++lcd.btn_count >= 8) {
        lcd.btn = btn;
        if (btn)
            lcd.presses++;
        lcd.knob_dirty = 1;
    }
    // Host supervision
    if (++lcd.quiet >= QUIET_MS && !lcd.in_fallback && lcd.open) {
        lcd.in_fallback = 1;
        lcd.want_fallback = 1;
    }
    if (lcd.knob_dirty || lcd.want_fallback || ++lcd.tick >= 8) {
        lcd.tick = 0;
        sched_wake_task(&lcd_wake);
    }
    return lcd_reschedule(&lcd.poll, timer_from_us(1000));
}

static uint_fast8_t
lcd_buzzer_event(struct timer *t)
{
    if (!lcd.buzz_left) {
        gpio_out_write(lcd.buzz, 0);
        lcd.buzz_on = 0;
        return SF_DONE;
    }
    lcd.buzz_left--;
    gpio_out_write(lcd.buzz, lcd.buzz_left & 1);
    return lcd_reschedule(&lcd.buzzer, timer_from_us(185)); // about 2.7 kHz
}

void
command_blueprint_lcd_beep(uint32_t *args)
{
    uint32_t ms = args[0] > 500 ? 500 : args[0];
    irq_disable();
    lcd.buzz_left = ms * 1000 / 185;
    uint8_t start = !lcd.buzz_on && lcd.buzz_left;
    if (start)
        lcd.buzz_on = 1;
    irq_enable();
    if (start) {
        lcd.buzzer.waketime = timer_read_time() + timer_from_us(300);
        sched_add_timer(&lcd.buzzer);
    }
}
DECL_COMMAND_FLAGS(command_blueprint_lcd_beep, HF_IN_SHUTDOWN,
                   "blueprint_lcd_beep ms=%hu");

void
blueprint_lcd_task(void)
{
    if (!sched_check_wake(&lcd_wake))
        return;
    if (lcd.knob_dirty) {
        lcd.knob_dirty = 0;
        barrier();
        sendf("blueprint_lcd_knob pos=%hi presses=%hu down=%c"
              , (int16_t)lcd.pos, (uint16_t)lcd.presses, lcd.btn);
    }
    if (lcd.want_fallback && !lcd_queue(fallback_screen
                                        , sizeof(fallback_screen))) {
        lcd.want_fallback = 0;
        lcd.fallbacks++;
    }
    // Acknowledge progress: every 128 bytes, or when the buffer runs empty
    uint32_t tail = lcd.tail, done = tail - lcd.acked;
    if (done >= 128 || (done && tail == lcd.head)
        || lcd.dropped != lcd.dropped_acked)
        lcd_report();
    if (lcd.rx_len) {
        uint8_t buf[RX_SIZE], i;
        irq_disable();
        uint8_t n = lcd.rx_len;
        for (i = 0; i < n; i++)
            buf[i] = lcd.rx[i];
        lcd.rx_len = 0;
        irq_enable();
        sendf("blueprint_lcd_reply data=%*s", n, buf);
    }
}
DECL_TASK(blueprint_lcd_task);

static void
lcd_start_timers(void)
{
    lcd.buzz_on = 0;
    lcd.buzz_left = 0;
    lcd.poll.func = lcd_poll_event;
    lcd.poll.waketime = timer_read_time() + timer_from_us(5000);
    sched_add_timer(&lcd.poll);
    lcd.buzzer.func = lcd_buzzer_event;
}

void
blueprint_lcd_init(void)
{
    if (!WAIT_FOR_HOST)
        lcd_open();
    lcd.enc = gpio_in_setup(GPIO_PRESS, 1);
    lcd.a = gpio_in_setup(GPIO_KNOB_A, 1);
    lcd.b = gpio_in_setup(GPIO_KNOB_B, 1);
    lcd.buzz = gpio_out_setup(GPIO_BUZZER, 0);
    lcd.ab = 3;
    lcd_start_timers();
}
DECL_INIT(blueprint_lcd_init);

// Klipper clears all timers on a shutdown: the knob must survive that
void
blueprint_lcd_shutdown(void)
{
    gpio_out_write(lcd.buzz, 0);
    lcd_start_timers();
}
DECL_SHUTDOWN(blueprint_lcd_shutdown);
