// Pretend Creality 4.2.2: motors with positions, endstops, BLTouch, heaters, USART3 screen port
#include <fcntl.h>
#include <unistd.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
#include "autoconf.h"
#include "board/gpio.h"
#include "board/serial_irq.h"
#include "board/irq.h"
#include "command.h"
#include "sched.h"
DECL_ENUMERATION_RANGE("pin", "PA0", 0, 16);
DECL_ENUMERATION_RANGE("pin", "PB0", 16, 16);
DECL_ENUMERATION_RANGE("pin", "PC0", 32, 16);
DECL_CONSTANT("ADC_MAX", 4095);
static uint8_t v[64], over[64]; static double xyz[3] = { 60, 60, 20 }, T[2] = { 24, 23 };
static double on_since[64], width; static int deployed, touch, latched;
static double tnow(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static void pinset(int p, int n) {
    if (v[p] == n) return;
    v[p] = n; double t = tnow();
    if (n) on_since[p] = t;
    if (p == 34 && n) xyz[0] += (v[25] ? 1 : -1) / 80.;
    if (p == 24 && n) xyz[1] += (v[23] ? 1 : -1) / 80.;
    if (p == 22 && n) xyz[2] += (v[21] ? -1 : 1) / 400.;
    if (p == 16 && !n) { width = (t - on_since[p]) * 1e6;
        if (width < 900) deployed = 1, touch = latched = 0;
        else if (width < 1320) touch = 1;
        else deployed = touch = latched = 0; }
}
struct gpio_out gpio_out_setup(uint8_t pin, uint8_t val) { pinset(pin, val); return (struct gpio_out){ pin }; }
void gpio_out_reset(struct gpio_out g, uint8_t val) { pinset(g.pin, val); }
void gpio_out_toggle_noirq(struct gpio_out g) { pinset(g.pin, !v[g.pin]); }
void gpio_out_toggle(struct gpio_out g) { pinset(g.pin, !v[g.pin]); }
void gpio_out_write(struct gpio_out g, uint8_t val) { pinset(g.pin, !!val); }
struct gpio_in gpio_in_setup(uint8_t pin, int8_t pu) { return (struct gpio_in){ pin }; }
void gpio_in_reset(struct gpio_in g, int8_t pu) {}
uint8_t gpio_in_read(struct gpio_in g) {
    switch (g.pin) {
    case 5: return xyz[0] <= 0; case 6: return xyz[1] <= 0; case 7: return xyz[2] <= 0;
    case 17: if (deployed && xyz[2] <= 1.65) latched = 1; return latched || (touch && !deployed);
    } return !over[g.pin];   // knob: pulled up
}
struct gpio_pwm gpio_pwm_setup(uint8_t pin, uint32_t c, uint8_t val) { return (struct gpio_pwm){ pin }; }
void gpio_pwm_write(struct gpio_pwm g, uint8_t val) {}
struct gpio_adc gpio_adc_setup(uint8_t pin) { return (struct gpio_adc){ pin }; }
uint32_t gpio_adc_sample(struct gpio_adc g) { return 0; }
uint16_t gpio_adc_read(struct gpio_adc g) { return (g.pin == 37 ? T[0] : T[1]) / 400. * 4095; }
void gpio_adc_cancel_sample(struct gpio_adc g) {}
struct spi_config spi_setup(uint32_t b, uint8_t m, uint32_t r) { return (struct spi_config){}; }
void spi_prepare(struct spi_config c) {}
void spi_transfer(struct spi_config c, uint8_t r, uint8_t l, uint8_t *d) {}
void serial_init(void) { fcntl(0, F_SETFL, O_NONBLOCK | O_RDWR); fcntl(5, F_SETFL, O_NONBLOCK); }
DECL_INIT(serial_init);
extern uint8_t receive_buf[]; void *console_receive_buffer(void) { return receive_buf; }
static int txon; void serial_enable_tx_irq(void) { txon = 1; }
void command_reset(uint32_t *args) { execl("/proc/self/exe", "k", NULL); }
DECL_COMMAND_FLAGS(command_reset, HF_IN_SHUTDOWN, "reset");
void sim_poll(void) {
    static double last, rx; static int in; double t = tnow(); if (!last) last = t; double dt = t - last;
    if (dt < 40e-6) return;
    last = t; if (dt > .05) dt = .05;
    static uint8_t b[64]; static int n, k;
    rx += dt * 25000; if (rx > 60) rx = 60;          // USART1, 250000 baud
    while (rx >= 1) { if (k >= n) { n = read(0, b, sizeof b); k = 0; if (n <= 0) { n = 0; break; } } rx -= 1; serial_rx_byte(b[k++]); }
    static double tx; tx += dt * 25000; if (tx > 60) tx = 60;
    while (txon && tx >= 1) { uint8_t c; tx -= 1; if (serial_get_tx_byte(&c)) txon = 0; else if (write(0, &c, 1) != 1) {} }
    T[0] += dt * ((v[1] ? 14. : 0) - (T[0] - 24) * .02); T[1] += dt * ((v[2] ? 4. : 0) - (T[1] - 23) * .01);
    if (++in > 200) { in = 0; uint8_t p[2]; while (read(5, p, 2) == 2) over[p[0] & 63] = p[1];
        static double w; if (t - w > .2) { w = t; char s[120]; int l = snprintf(s, sizeof s, "%.2f %.2f %.3f %.1f %.1f %d\n", xyz[0], xyz[1], xyz[2], T[0], T[1], deployed); int f = open(getenv("SIM_STATE"), O_WRONLY | O_CREAT, 0600); if (write(f, s, l) < 0 || ftruncate(f, l)) {} close(f); } }
}
