#include "controller.h"
static Controller c;
static Parser p;

void reset_sim(void) { c = (Controller){0}; p = (Parser){0}; }
void advance(unsigned ms, unsigned inputs, unsigned power) {
    while (ms--) controller_tick(&c,inputs,power);
}
unsigned feed(unsigned byte, char *buf) { return controller_feed(&c,&p,byte,buf); }
