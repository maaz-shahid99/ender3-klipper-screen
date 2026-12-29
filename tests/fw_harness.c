// Runs firmware/blueprint_lcd.c on a PC with a fake board
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdarg.h>
#include <assert.h>
#define DECL_CONSTANT_STR(a,b)
#define DECL_CONSTANT(a,b)
#define DECL_COMMAND_FLAGS(a,b,c)
#define DECL_TASK(a)
#define DECL_INIT(a)
#define DECL_SHUTDOWN(a)
#if CONFIG_MACH_STM32G0
typedef struct{volatile uint32_t ISR,RDR,TDR,BRR,CR1,CR3;}U;
#define STAT ISR
#define OUT TDR
#define PCLK 64000000
#else
typedef struct{volatile uint32_t SR,DR,BRR,CR1;}U;
#define STAT SR
#define OUT DR
#define PCLK 36000000
#endif
static U port1, port2, port3;
#define USART1 (&port1)
#define USART2 (&port2)
#define USART3 (&port3)
enum{USART_CR1_UE=1,USART_CR1_RE=2,USART_CR1_TE=4,USART_CR1_RXNEIE=8,USART_CR1_TXEIE=16,USART_SR_RXNE=1,USART_SR_ORE=2,USART_SR_TXE=4,USART3_IRQn=0,USART2_IRQn=0,USART1_IRQn=0,USART_ISR_RXNE_RXFNE=32,USART_ISR_TXE_TXFNF=128,USART_CR1_RXNEIE_RXFNEIE=32,USART_CR1_TXEIE_TXFNFIE=128,USART_CR3_OVRDIS=4096};
#define DIV_ROUND_CLOSEST(a,b) (((a)+(b)/2)/(b))
#define GPIO(p,n) (((p)-'A')*16+(n))
#define GPIO_FUNCTION(x) (x)
struct gpio_in{int p;};struct gpio_out{int p;};static uint8_t pin[64];
struct gpio_in gpio_in_setup(int p,int u){pin[p]=1;return (struct gpio_in){p};}
struct gpio_out gpio_out_setup(int p,int v){return (struct gpio_out){p};}
int gpio_in_read(struct gpio_in g){return pin[g.p];} static int buzz_edges; void gpio_out_write(struct gpio_out g,int v){buzz_edges+=v;}
static int wired; void gpio_peripheral(int a,int b,int c){wired++;} void enable_pclock(uint32_t x){} uint32_t get_pclock_frequency(uint32_t x){return PCLK;}
#define armcm_enable_irq(a,b,c)
#define barrier()
#define irq_disable()
#define irq_enable()
struct timer{struct timer*next;uint_fast8_t(*func)(struct timer*);uint32_t waketime;};enum{SF_DONE,SF_RESCHEDULE};
struct task_wake{uint8_t w;}; void sched_wake_task(struct task_wake*t){t->w=1;} int sched_check_wake(struct task_wake*t){int r=t->w;t->w=0;return r;}
static struct timer*T[4]; static uint32_t now; uint32_t timer_read_time(void){return now;} uint32_t timer_from_us(uint32_t us){return us;}
int timer_is_before(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;} void sched_add_timer(struct timer*t){for(int i=0;i<4;i++)if(!T[i]){T[i]=t;return;}assert(0);}
static void*ptrs[8]; void*command_decode_ptr(uint32_t v){return ptrs[v];}
static uint32_t st_sent,st_drop,st_fb; static int kpos,kpress,kdown; static char out[200000]; static int outn;
void sendf(const char*f,...){va_list a;va_start(a,f);if(strstr(f,"_state")){st_sent=va_arg(a,uint32_t);st_drop=va_arg(a,uint32_t);st_fb=va_arg(a,int);}else if(strstr(f,"_knob")){kpos=va_arg(a,int);kpress=va_arg(a,int);kdown=va_arg(a,int);}va_end(a);}
#include "fw_body.c"
#define u3 (*LCD_USART)
static double acc;
static void step_us(int us){for(int k=0;k<us;k+=5){now+=5;for(int i=0;i<4;i++)if(T[i]&&(int32_t)(now-T[i]->waketime)>=0){if(T[i]->func(T[i])==SF_DONE)T[i]=0;}
 acc+=5*11520/1e6; if(acc>=1){acc-=1;if(u3.CR1&LCD_TX_IRQ){u3.STAT=LCD_CAN_WRITE;uint32_t t=lcd.tail;BLUEPRINT_USART_IRQHandler();if(lcd.tail!=t)out[outn++]=u3.OUT;u3.STAT=0;}}
 if(k%200==0)blueprint_lcd_task();}}
static void turn(int d){int A=GPIO_KNOB_A,B=GPIO_KNOB_B;int f=d>0?A:B,s=d>0?B:A;
 pin[f]=0;step_us(1000);pin[f]=1;step_us(1000);pin[f]=0;step_us(3000);pin[s]=0;step_us(3000);pin[f]=1;step_us(3000);pin[s]=1;step_us(3000);}
static int send(uint8_t*d,int n){ptrs[1]=d;uint32_t a[2]={n,1};command_blueprint_lcd_send(a);return 0;}
int main(void){
 blueprint_lcd_init();
 // PA2 may be a heater on another board: nobody touches it before the host asks, whatever happens
 if(WAIT_FOR_HOST){uint8_t x[4]={0};send(x,4);step_us(20000000);blueprint_lcd_shutdown();memset(T,0,sizeof T);lcd_start_timers();step_us(1000000);
  assert(!wired&&!LCD_USART->CR1&&!outn&&!st_fb);lcd.dropped=0;puts("port stays off until asked");}
 else assert(wired==2);
 command_blueprint_lcd_query(0);assert(wired==2&&LCD_USART->CR1);{double baud=(double)PCLK/u3.BRR;assert(baud>114600&&baud<115800);}command_blueprint_lcd_query(0);assert(wired==2);step_us(20000);assert(!outn);uint32_t t0=now;
 // stream with a credit window: nothing lost, order kept
 static uint8_t src[60000];for(int i=0;i<60000;i++)src[i]=i*7+(i>>8);
 int s=0;while(s<60000){step_us(1000);while(s<60000&&s-(int)st_sent+48<=1000){int n=60000-s<48?60000-s:48;send(src+s,n);s+=n;}}
 step_us(200000);assert(outn==60000&&!memcmp(out,src,60000)&&st_drop==0&&st_sent==60000);puts("stream ok");
 printf("speed %.0f bytes/s\n",60000/((now-t0)/1e6));
 // overrun is dropped whole and reported
 for(int i=0;i<30;i++)send(src,48);step_us(300000);assert(st_drop==48*(30-21));assert((outn-60000)==48*21);puts("overrun ok");
 for(int i=0;i<5;i++)turn(1);int up=kpos;for(int i=0;i<8;i++)turn(-1);printf("knob %d then %d\n",up,kpos);assert(up==-kpos*5/3&&up*up==25);
 int E=GPIO_PRESS;pin[E]=0;step_us(3000);pin[E]=1;step_us(20000);assert(kpress==0);pin[E]=0;step_us(20000);assert(kpress==1&&kdown);pin[E]=1;step_us(20000);assert(!kdown);puts("button ok (3 ms bounce ignored)");
 uint32_t bz[1]={30};command_blueprint_lcd_beep(bz);step_us(60000);assert(buzz_edges>70&&buzz_edges<90);puts("buzzer ok");
 int b=outn;send(src,10);step_us(8500000);assert(st_fb==0&&outn==b+10);step_us(1000000);assert(st_fb==1&&outn==b+10+(int)sizeof(fallback_screen));step_us(9500000);assert(st_fb==1);puts("fallback ok, once");
 // shutdown: timers wiped, knob still works
 memset(T,0,sizeof T);blueprint_lcd_shutdown();int p=kpos;turn(1);assert(kpos-p==1||p-kpos==1);puts("knob after shutdown ok");
 FILE*f=fopen("fallback.bin","wb");fwrite(fallback_screen,1,sizeof fallback_screen,f);fclose(f);return 0;}
