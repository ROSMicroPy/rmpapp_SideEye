/* Host-only callback adapter for transaction parity with unmodified ST core. */
#include "vl53l9/vl53l9_platform.h"
#include <string.h>
typedef int (*io_cb)(int, unsigned, unsigned char *, unsigned);
static io_cb io;
static uint32_t ext_clock = 24000000;
void reference_clock(uint32_t hz) { ext_clock = hz; }
void reference_io(io_cb callback) { io = callback; }
int vl53l9_read(void *p, uint16_t a, uint8_t *v, uint32_t n) {
    for (unsigned i=0;i<n;i+=256) { unsigned s=n-i<256?n-i:256; if(io(0,a+i,v+i,s)) return -1; } return 0;
}
int vl53l9_write(void *p, uint16_t a, uint8_t *v, uint32_t n) {
    for (unsigned i=0;i<n;i+=256) { unsigned s=n-i<256?n-i:256; if(io(1,a+i,v+i,s)) return -1; } return 0;
}
int vl53l9_read8(void *p,uint16_t a,uint8_t *v){return vl53l9_read(p,a,v,1);}
int vl53l9_read16(void *p,uint16_t a,uint16_t *v){return vl53l9_read(p,a,(uint8_t*)v,2);}
int vl53l9_read32(void *p,uint16_t a,uint32_t *v){return vl53l9_read(p,a,(uint8_t*)v,4);}
int vl53l9_write8(void *p,uint16_t a,uint8_t v){return vl53l9_write(p,a,&v,1);}
int vl53l9_write16(void *p,uint16_t a,uint16_t v){return vl53l9_write(p,a,(uint8_t*)&v,2);}
int vl53l9_write32(void *p,uint16_t a,uint32_t v){return vl53l9_write(p,a,(uint8_t*)&v,4);}
int vl53l9_read_async(void *p,uint16_t a,volatile uint8_t *v,uint32_t n){return vl53l9_read(p,a,(uint8_t*)v,n);}
int vl53l9_wait_ms(void *p,uint32_t ms){return 0;}
int vl53l9_get_config_vdda(void *p,vl53l9_vdda_t *v){*v=VDDA_2V8;return 0;}
int vl53l9_get_config_vddio(void *p,vl53l9_vddio_t *v){*v=VDDIO_1V8;return 0;}
int vl53l9_get_config_ext_clock(void *p,uint32_t *v){*v=ext_clock;return 0;}
