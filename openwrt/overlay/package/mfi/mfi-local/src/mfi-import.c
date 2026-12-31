// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * mfi-import - read the settings that the stock Ubiquiti firmware left in its "cfg" partition.
 *
 *   mfi-import <cfg partition> <system.cfg> <persistent.tgz>
 *
 * The partition holds two slots of 128 KiB. Each starts with a 24-byte header:
 *   be32 magic 0x12345678, be32 compressed length, be32 CRC-32 of system.cfg,
 *   be32 length of system.cfg, le32 type (1 = active, 2 = backup), 4 bytes unused
 * followed by one zlib stream: system.cfg, then a tar.gz of /etc/persistent.
 *
 * The partition is only ever opened for reading.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <zlib.h>

#define SLOT	0x20000
#define HDR	24
#define MAXOUT	(512 * 1024)

static uint32_t be32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3];
}

static int save(const char *name, const uint8_t *data, size_t len)
{
	int fd = open(name, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	int ok = fd >= 0 && write(fd, data, len) == (ssize_t)len;

	if (fd >= 0 && close(fd))
		ok = 0;
	return ok ? 0 : -1;
}

/* 0 = this slot was valid and has been written out */
static int import_slot(const uint8_t *s, uint8_t *out, char **argv)
{
	uint32_t clen = be32(s + 4), crc = be32(s + 8), cfglen = be32(s + 12);
	uLongf outlen = MAXOUT;

	if (clen < 16 || clen > SLOT - HDR)
		return -1;
	if (uncompress(out, &outlen, s + HDR, clen) != Z_OK)
		return -1;
	if (!cfglen || cfglen > outlen || crc32(0, out, cfglen) != crc)
		return -1;
	return save(argv[2], out, cfglen) || save(argv[3], out + cfglen, outlen - cfglen);
}

int main(int argc, char **argv)
{
	uint8_t *in = malloc(2 * SLOT), *out = malloc(MAXOUT);
	size_t have = 0;
	ssize_t n;
	int fd, type, i;

	if (argc != 4 || !in || !out)
		return 2;
	fd = open(argv[1], O_RDONLY);
	if (fd < 0)
		return 2;
	while (have < 2 * SLOT && (n = read(fd, in + have, 2 * SLOT - have)) > 0)
		have += n;
	close(fd);
	if (have != 2 * SLOT)
		return 2;

	for (type = 1; type <= 2; type++)
		for (i = 0; i < 2; i++) {
			const uint8_t *s = in + i * SLOT;

			if (be32(s) == 0x12345678 && s[16] == type && !import_slot(s, out, argv))
				return 0;
		}
	fprintf(stderr, "mfi-import: no valid stock settings found\n");
	return 1;
}
