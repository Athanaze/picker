// Host-driven transactions through production TinyUSB, DCD, app and controller.
// The fixture injects flags and DMA packets, not electrical USB or a CPU model.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "board.h"

static _Alignas(4) uint8_t mmio[0x24000], core[0x10000];
static uint32_t uid[3] = {0x12345678,0xabcdef01,0x0123abcd};
static unsigned relays;
void *test_reg(uint32_t addr) {
    if (addr==GPIOB+16) { // apply prior atomic set/reset before another write
        uint32_t prior;
        memcpy(&prior,mmio+(addr-0x40000000u),sizeof prior);
        relays |= (prior>>7)&3;
        relays &= ~((prior>>23)&3);
    }
    if (addr == 0x1ffff7e8) return uid;
    if (addr-0x40000000u < sizeof(mmio)) return mmio + (addr-0x40000000u);
    assert(addr-0xe0000000u < sizeof(core));
    return core + (addr-0xe0000000u);
}
uint8_t *test_packet(unsigned ep);
#define USB8(off) R8(0x40023400u+(off))
#define TX(ep) R16(0x40023420u+4*(ep))
#define CTRL(ep) R16(0x40023422u+4*(ep))

static void poll(unsigned flags) {
    USB8(6) = flags;
    BSHR(GPIOB) = 0;
    app_poll();
    (void)BSHR(GPIOB);
}
static void ms(unsigned count) {
    while (count--) {
        SYS_CYCLES += 48000;
        poll(0);
    }
}
static void packet(unsigned token, const void *bytes, unsigned n) {
    assert(n <= 64);
    if (n) memcpy(test_packet(token & 15),bytes,n);
    R16(0x40023408) = n;
    USB8(7) = token;
    poll(2);
}
static void setup(unsigned type, unsigned req, unsigned value, unsigned length) {
    const uint8_t bytes[] = {type,req,value,value>>8,0,0,length,length>>8};
    packet(0x30,bytes,8);
}
static void ack(unsigned ep) {
    assert((CTRL(ep)&3)==0);
    packet(0x20|ep,NULL,0);
}
static void control_out(unsigned type, unsigned req, unsigned value) {
    setup(type,req,value,0);
    assert(TX(0)==0 && (CTRL(0)&64));
    ack(0);
}
static void status_out(void) {
    assert(!(CTRL(0)&12) && (CTRL(0)&128));
    packet(0x40,NULL,0);
}
static void enumerate(void) {
    poll(1);
    setup(0x80,6,0x100,18);
    assert(TX(0)==18 && test_packet(0)[12]==0 && test_packet(0)[13]==2);
    ack(0);
    status_out();
    setup(0,5,7,0);
    assert(!USB8(3));
    ack(0);
    assert(USB8(3)==7);
    setup(0x80,6,0x303,255);
    assert(TX(0)==50);
    for (unsigned i=0; i<24; ++i) {
        assert(test_packet(0)[2*i+2]=="12345678ABCDEF010123ABCD"[i]);
        assert(!test_packet(0)[2*i+3]);
    }
    ack(0);
    status_out();
    setup(0x80,6,0x200,255);
    assert(TX(0)==64 && (CTRL(0)&64));
    ack(0);
    assert(TX(0)==11 && !(CTRL(0)&64));
    ack(0);
    status_out();
    control_out(0,9,1);
    const uint8_t line[] = {0,194,1,0,0,0,8};
    setup(0x21,0x20,0,sizeof(line));
    assert(!(CTRL(0) & 12));
    packet(0x40,line,sizeof(line));
    ack(0);
    control_out(0x21,0x22,3);
    assert(!(CTRL(2)&12));
}

static void send(const char *cmd) {
    assert(!(CTRL(2)&12));
    packet(0x42,cmd,strlen(cmd));
    for (unsigned i=0; i<65; ++i) poll(0);
    assert((CTRL(3)&3)==0 && TX(3)>4 && TX(3)<64);
}
static void command(const char *cmd, const char *prefix) {
    send(cmd);
    if (TX(3)<strlen(prefix) || memcmp(test_packet(3),prefix,strlen(prefix))) {
        fprintf(stderr,"unexpected %.*s for %s",TX(3),test_packet(3),cmd);
        assert(0);
    }
    ack(3);
}
#define off() assert(!PWM1 && !PWM2 && !relays)
static void arm(void) {
    command("CFG 255 0 255 1000 2000 800 1600\n","CAM1 0");
    command("ARM\n","CAM1 0 0 1 1");
    command("SET 1550 850 3\n","CAM1 0 0 1 1");
    assert(PWM1==1550 && PWM2==850 && relays==3);
}
// A terminal can close after OUT and before retrieving the bulk IN reply.
// While that reply was live, only a new USB session may accept commands.
static void recover_abandoned_in(void) {
    off();
    assert(USB8(0)==6 && !(AFIO_CTLR&128) && !TX(3) && (CTRL(3)&3)==2);
    packet(0x23,NULL,0); // delayed ACK cannot satisfy a DFU request
    ms(99);
    assert(USB8(0)==6 && !R32(0xe000ed10));
    ms(1);
    assert(USB8(0)==0x29 && (AFIO_CTLR&128) && !USB8(3));
    assert(!R32(0x40022004) && !R32(0x40022028) && !R32(0xe000ed10));
    assert(!TX(3) && (CTRL(3)&3)==2);
    enumerate();
    off();
}
// Exercise every subset of normally closed switches on J7 through J14.
// Start from released contacts, then evaluate the first raw sample before debounce.
static void check_nc_masks(void) {
    const unsigned ports[] = {GPIOA,GPIOB,GPIOA,GPIOA,GPIOA,GPIOB,GPIOB,GPIOB};
    const unsigned pins[] = {6,0,4,5,7,3,4,6};
    for (unsigned closed=0; closed<256; ++closed) {
        INDR(GPIOA) = INDR(GPIOB) = 0xffff;
        for (unsigned i=0; i<8; ++i)
            if (closed & BIT(i)) INDR(ports[i]) &= ~BIT(pins[i]);
        assert(switches()==closed);
        for (unsigned enabled=0; enabled<256; ++enabled) {
            Controller c = {.armed=true, .configured=true, .closed=enabled,
                .limits={.enabled=enabled, .nc=enabled, .trip=enabled},
                .pulse={1200,1600}, .relays=3};
            controller_sample(&c,switches(),true);
            assert(c.tripped==(enabled & ~closed) && c.armed==!c.tripped);
            board_apply(&c);
            (void)BSHR(GPIOB);
            if (c.tripped) {
                assert(c.fault==END_STOP);
                off();
            } else assert(PWM1==1200 && PWM2==1600 && relays==3);
        }
    }
    Controller idle={0};
    board_apply(&idle);
    (void)BSHR(GPIOB);
    off();
    puts("PASS 256 switch states x 256 NC trip masks on both PWM and relay outputs");
}
int main(void) {
    R32(GPIOC+0x1c) = R32(GPIOC+4) = 0x44444444;
    INDR(GPIOA) = INDR(GPIOB) = 0xffff;
    SYS_CYCLES = 0xfff00000; // cross low-word rollover during boot
    app_init();
    off();
    assert(AFIO_CTLR==0xcc && USB8(0)==0x29 && USB8(12)==0x40 && USB8(13)==0x48);
    assert(R32(GPIOC+4)==0x44444444 && R32(GPIOC+0x1c)==0x44444484);
    assert(TIM2(0x44)==0x8000 && TIM2(0x28)==47 && TIM2(0x2c)==19999);
    assert((R32(GPIOA)&255)==0x99);
    assert((R32(GPIOB)>>28)==1 && (R32(GPIOB+4)&255)==0x11);
    assert(!power_present());
    INDR(GPIOB) &= ~BIT(12);
    // Explicit physical nets, independent of the firmware table.
    unsigned ports[] = {GPIOA,GPIOB,GPIOA,GPIOA,GPIOA,GPIOB,GPIOB,GPIOB};
    unsigned pins[] = {6,0,4,5,7,3,4,6};
    for (unsigned i=0; i<8; ++i) {
        INDR(ports[i]) &= ~BIT(pins[i]);
        assert(switches()==BIT(i));
        assert(((R32(ports[i])>>(4*pins[i]))&15)==8);
        INDR(ports[i]) |= BIT(pins[i]);
    }
    check_nc_masks();
    INDR(GPIOA) = INDR(GPIOB) = 0xffff;
    INDR(GPIOB) &= ~BIT(12);
    enumerate();
    ms(100);
    packet(2,"BAD",3); // duplicate DATA toggle ignored
    command("GET\n","CAM1 0 0 1 0");
    arm();
    INDR(GPIOB) &= ~BIT(6);
    ms(1);
    off();
    command("GET\n","CAM1 0 5 1 0 0 0 128");
    INDR(GPIOB) |= BIT(6);
    arm();
    ms(349);
    assert(PWM1 && PWM2 && relays);
    ms(1);
    off();
    command("GET\n","CAM1 0 7");
    arm();
    INDR(GPIOB) |= BIT(12);
    ms(1);
    off();
    INDR(GPIOB) &= ~BIT(12);
    ms(100);
    arm();
    send("SET 1200 900 3\n");
    control_out(0x21,0x22,0); // DTR down before SET status IN
    recover_abandoned_in();
    command("GET\n","CAM1 0 8 1 0 0 0 0 0 0 0\n");
    arm();
    send("GET\n");
    poll(1); // USB reset itself already discards all outstanding transfers
    off();
    assert(USB8(0)==0x29 && !TX(3) && (CTRL(3)&3)==2);
    enumerate();
    arm();
    control_out(0x21,0x22,0);
    off();
    assert(USB8(0)==0x29); // no pending reply, normal DTR reconnect
    control_out(0x21,0x22,3);
    arm();
    USB8(5)=4;
    poll(4);
    off();
    USB8(5)=0;
    poll(4);
    arm();
    poll(1);
    off();
    enumerate();
    arm();
    SYS_CYCLES += 3*CYCLES_MS;
    poll(0);
    off();
    ms(100);
    arm();
    command("DFU\n","CAM1 9 9");
    off();
    send("DFU\n");
    control_out(0x21,0x22,0); // interrupted before receiving DFU reply
    recover_abandoned_in();
    command("GET\n","CAM1 0 0 1 0 0 0 0 0 0 0\n");
    send("DFU\n");
    ms(99);
    SYS_CYCLES += CYCLES_MS; // ACK observed on the expiry tick
    ack(3);
    assert(USB8(0)==0x29 && !R32(0xe000ed10));
    command("GET\n","CAM1 0 0 1 0 0 0 0 0 0 0\n");
    send("DFU\n");
    SYS_CYCLES += 3*CYCLES_MS; // sample overrun and ACK on the same poll
    ack(3);
    assert(USB8(0)==0x29 && !R32(0xe000ed10));
    command("GET\n","CAM1 0 0 0 0 0 0 0 0 0 0\n");
    send("DFU\n");
    ms(99);
    assert(USB8(0)==0x29 && !R32(0xe000ed10));
    ms(1); // unclaimed DFU reply expires
    recover_abandoned_in();
    command("GET\n","CAM1 0 0 1 0 0 0 0 0 0 0\n");
    command("STOP\n","CAM1 0");
    command("DFU\n","CAM1 0 0 1 0");
    assert(!(AFIO_CTLR&0x8f) && USB8(0)==6);
    ms(99);
    assert(!R32(0xe000ed10));
    ms(1);
    assert(R32(0x40022004)==0xcdef89ab && R32(0x40022028)==0xcdef89ab);
    assert(R32(0x4002200c)==BIT(14) && R32(0x40022010)==BIT(7));
    assert(!R32(0x40022008)); // option byte key untouched
    assert(R32(0xe000ed10)==BIT(31));
    puts("PASS X035 register fixture, CDC enumeration, GPIO, PWM, trips, abandoned IN recovery and ISP handoff");
}
