// Exercise upstream 8-bit scalar SAD/SATD kernels in an integer-pel search.
#include "common/pixel.c"
#include "region.h"

enum { W = 160, H = 112 };
static pixel a[W*H], b[W*H];
int main(void) {
    for (int y = 0; y < H; ++y)
        for (int x = 0; x < W; ++x) {
            a[y*W+x] = (x*3 + y*7 + (x*y >> 5)) & 255;
            b[y*W+x] = ((x+2)*3 + (y+1)*7 + ((x+2)*(y+1) >> 5) + ((x^y)&7)) & 255;
        }
    unsigned sum = 0;
    REGION_BEGIN();
    for (int y = 16; y < H-16; y += 16)
        for (int x = 16; x < W-16; x += 16) {
            pixel *cur = a+y*W+x, *ref = b+y*W+x;
            int best = INT_MAX, offset = 0;
            for (int dy = -3; dy <= 3; ++dy)
                for (int dx = -3; dx <= 3; ++dx) {
                    int d = dy*W + dx;
                    int score = x264_pixel_sad_16x16(cur, W, ref+d, W);
                    if (score < best) { best = score; offset = d; }
                }
            sum += best + x264_pixel_satd_16x16(cur, W, ref+offset, W);
        }
    REGION_END();
    printf("block sum %u\n", sum);
    return 0;
}
