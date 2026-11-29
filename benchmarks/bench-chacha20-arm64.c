#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <sodium.h>

#include "chacha20_arm64.h"

static double
cpu_seconds(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &now))
        exit(2);
    return now.tv_sec + now.tv_nsec / 1e9;
}

int
main(void)
{
    if (sodium_init() < 0)
        return 1;

    uint8_t key[crypto_stream_chacha20_ietf_KEYBYTES];
    uint8_t nonce[crypto_stream_chacha20_ietf_NONCEBYTES];
    uint8_t input[1400], output[1400];
    const size_t loops = 50000;
    const size_t sizes[] = {1200, 1280, 1400};
    randombytes_buf(key, sizeof(key));
    randombytes_buf(nonce, sizeof(nonce));
    randombytes_buf(input, sizeof(input));

    puts("payload_bytes,trial,libsodium_mib_per_cpu_s,neon_mib_per_cpu_s");
    for (size_t j = 0; j < sizeof(sizes) / sizeof(*sizes); j++) {
        size_t size = sizes[j];
        for (int trial = 1; trial <= 3; trial++) {
            volatile unsigned int checksum = 0;
            double begin = cpu_seconds();
            for (size_t i = 0; i < loops; i++) {
                nonce[0] = (uint8_t)i;
                if (crypto_stream_chacha20_ietf_xor(output, input, size, nonce, key))
                    return 1;
                checksum += output[i % size];
            }
            double sodium_elapsed = cpu_seconds() - begin;

            begin = cpu_seconds();
            for (size_t i = 0; i < loops; i++) {
                nonce[0] = (uint8_t)i;
                if (chacha20_ietf_datagram_xor(output, input, size, nonce, key))
                    return 1;
                checksum += output[i % size];
            }
            double neon_elapsed = cpu_seconds() - begin;
            (void)checksum;
            double mib = size * loops / 1048576.0;
            printf("%zu,%d,%.2f,%.2f\n", size, trial,
                   mib / sodium_elapsed, mib / neon_elapsed);
        }
    }
    return 0;
}
