#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "controller.h"
static Controller c;
static Parser p;
static char out[REPLY_SIZE];
static const char *cfg = "CFG 255 0 255 1000 2000 800 1600";

static void off(void) {
    assert(!c.armed && !c.configured && !c.pulse[0] && !c.pulse[1] && !c.relays);
}
static void cmd(const char *s, Result result) {
    while (*s) assert(!controller_feed(&c,&p,(unsigned char)*s++,out));
    unsigned n = controller_feed(&c,&p,'\n',out);
    assert(n && n < sizeof(out) && out[n-1]=='\n');
    out[n]=0;
    assert(!strncmp(out,"CAM1 ",5));
    assert(out[5]==(int)result+'0');
    if (result != OK) off();
}
static void tick(unsigned n,unsigned v,bool power) {
    while (n--) controller_tick(&c,v,power);
}
static void setup(void) {
    c=(Controller){0};
    p=(Parser){0};
    tick(100,0,true);
    cmd(cfg,OK); cmd("ARM",OK);
    assert(!c.pulse[0] && !c.pulse[1] && !c.relays);
    cmd("SET 1300 900 3",OK);
    assert(c.armed && c.pulse[0] == 1300 && c.pulse[1] == 900 && c.relays == 3);
}
int main(void) {
    off();
    cmd("SET 1200 1500 3",NOT_ARMED);
    cmd("ARM",NO_CONFIG); cmd(cfg,OK);
    tick(99,0,true); cmd("ARM",NO_POWER);
    setup();
    tick(349,0,true); cmd("GET",OK); assert(c.armed);
    tick(1,0,true); off(); assert(c.fault==TIMEOUT);
    cmd("SET 1300 1400 3",NOT_ARMED); assert(c.fault==TIMEOUT);
    setup(); tick(349,0,true); cmd("SET 0 0 1",OK); tick(349,0,true);
    assert(c.armed && c.relays==1 && !c.pulse[0] && !c.pulse[1]);
    tick(1,0,false); off(); assert(c.fault==NO_POWER); tick(100,0,true); off();
    setup(); controller_stop(&c,LINK_LOST); off();
    for (unsigned i=0;i<8;i++) {
        setup(); tick(1,1u<<i,true); off();
        assert(c.fault == END_STOP && c.tripped == (1u<<i));
        tick(10,0,true); cmd("ARM",NO_CONFIG);
    }
    for (unsigned nc=0;nc<256;nc++) {
        c=(Controller){0};
        char buf[64];
        snprintf(buf,sizeof buf,"CFG 255 %u 255 500 2500 500 2500",nc);
        cmd(buf,OK);
        tick(100,nc,true); cmd("ARM",OK);
        cmd("SET 500 2500 2",OK);
        tick(1,nc^0x55,true); off(); assert(c.tripped==0x55);
        tick(4,nc^0x55,true); cmd(buf,OK); cmd("ARM",END_STOP);
    }
    setup(); cmd("STOP",OK); off();
    cmd("CFG 0 0 0 1000 2000 1000 2000",OK);
    tick(10,255,true); cmd("ARM",OK); cmd("SET 2000 1000 0",OK);
    tick(4,0,true); assert(c.closed==255); tick(1,0,true); assert(!c.closed);
    cmd("SET 999 0 1",BAD_RANGE);
    cmd("CFG 1 2 0 500 2500 500 2500",BAD_RANGE);
    cmd("CFG 1 0 2 500 2500 500 2500",BAD_RANGE);
    cmd("CFG 255 0 0 499 2500 500 2500",BAD_RANGE);
    cmd("CFG 255 0 0 500 500 500 2500",BAD_RANGE);
    cmd("CFG 255 0 0 500 501 500 2501",BAD_FRAME);
    setup(); cmd("SET 0 0 4",BAD_RANGE);
    setup(); cmd("SET 0 1601 1",BAD_RANGE);
    setup(); cmd(cfg,BUSY);
    const char *bad[]={"","STOPARM","ARMSET 900 500 1","SET 123  1000 0","GET ",
        "SET 0 0 2 extra","SET -1 0 2","set 1400 1400 1","SET 4294967296 0 2","SET 0 0 3\r"};
    for (unsigned i=0;i<sizeof bad/sizeof *bad;i++) {setup();cmd(bad[i],BAD_FRAME);}
    setup(); controller_feed(&c,&p,0,out); off(); cmd("ARM",BAD_FRAME);
    setup(); for (unsigned i=0;i<500;i++) controller_feed(&c,&p,'0',out);
    off(); cmd("ARM",BAD_FRAME);
    // Maintenance requires exact framing and an idle session. A rejection
    // stops the motion but never transfers control to the ROM.
    setup(); cmd("DFU",BUSY); off(); assert(!c.dfu_requested);
    cmd(cfg,OK); cmd("DFU",BUSY); off(); assert(!c.dfu_requested);
    cmd("DFU ",BAD_FRAME); cmd("DFU 1",BAD_FRAME); cmd("DFU\r",BAD_FRAME);
    assert(!c.dfu_requested);
    setup(); cmd("STOP",OK); cmd("DFU",OK); off(); assert(c.dfu_requested);
    cmd(cfg,BUSY); off(); assert(!c.dfu_requested);
    tick(1,0,false); cmd("DFU",OK); off(); assert(c.dfu_requested);
    // All switch polarity combinations, raw trips, debounce and session isolation.
    puts("OK controller state, watchdog lease, 256 NC masks, malformed/overflow inputs, idle-only DFU");
}
