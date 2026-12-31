// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * ramboot - start the trial image from RAM on the stock firmware (Linux 2.6.32, AR933x, 32 MB).
 *
 *   ramboot check <kernel size> <kernel md-sum> <rootfs size> <rootfs md-sum>  < kernel+rootfs
 *   ramboot go    ...same...
 *
 * Nothing is written to flash. The payload is read into locked pages, whose physical addresses
 * are found by tagging them and looking for the tags in /dev/mem. "check" verifies all of that and
 * stops. "go" also points the kernel's machine_restart() at a small stub and asks for a reboot: the
 * stub moves the pages into place and jumps to the image. The next reset or power cycle starts the
 * stock firmware again.
 *
 * The sums are plain FNV-1a, they only protect against a broken transfer.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define PAGE		4096u
#define RAM		0x02000000u
#define KERNEL_AT	0x01800000u	/* LZMA_TEXT_START of the loader */
#define ROOTFS_AT	0x01c00000u	/* reserved-memory node in the trial device tree */
#define SPARE		64
#define KSEG1		0xa0000000u
#define OPS		(PAGE / 8 - 1)

extern const uint32_t stub_start[], stub_table[], stub_end[];

static volatile uint8_t *mem;		/* all RAM, uncached */

static void die(const char *what)
{
	fprintf(stderr, "ramboot: %s (%s). Nothing was changed.\n", what, strerror(errno));
	exit(1);
}

static uint32_t fnv(uint32_t h, const volatile uint8_t *p, size_t n)
{
	while (n--)
		h = (h ^ *p++) * 16777619u;
	return h;
}

static uint32_t symbol(const char *want)
{
	char line[256], name[128], type;
	unsigned int addr, found = 0;
	FILE *f = fopen("/proc/kallsyms", "r");

	if (!f)
		return 0;
	while (fgets(line, sizeof(line), f))
		if (sscanf(line, "%x %c %127s", &addr, &type, name) == 3 && !strcmp(name, want)) {
			found = addr;
			break;
		}
	fclose(f);
	return found;
}

static void flush(void *p, size_t n)
{
	if (syscall(__NR_cacheflush, p, n, 3))
		die("cacheflush");
}

static int is_target(uint32_t phys, uint32_t kpages, uint32_t rpages)
{
	return (phys >= KERNEL_AT && phys < KERNEL_AT + kpages * PAGE) ||
	       (phys >= ROOTFS_AT && phys < ROOTFS_AT + rpages * PAGE);
}

int main(int argc, char **argv)
{
	uint32_t ksize, rsize, ksum, rsum, kp, rp, n, total, i, j, nonce, restart, moves = 0, table, first, used, spare_next;
	uint32_t *phys, *loc, old;
	uint8_t *buf;
	int fd, go;

	if (argc != 6)
		return 2;
	go = !strcmp(argv[1], "go");
	ksize = strtoul(argv[2], 0, 0);
	ksum = strtoul(argv[3], 0, 16);
	rsize = strtoul(argv[4], 0, 0);
	rsum = strtoul(argv[5], 0, 16);
	kp = (ksize + PAGE - 1) / PAGE;
	rp = (rsize + PAGE - 1) / PAGE;
	if (!ksize || !rsize || KERNEL_AT + kp * PAGE > ROOTFS_AT || ROOTFS_AT + rp * PAGE > RAM)
		die("the image does not fit");
	n = kp + rp;
	total = n + SPARE;

	fd = open("/dev/mem", O_RDWR | O_SYNC);
	if (fd < 0)
		die("/dev/mem");
	mem = mmap(0, RAM, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (mem == MAP_FAILED)
		die("mapping RAM");
	restart = symbol("machine_restart");
	if (restart < 0x80002000u || restart > 0x80400000u)
		die("machine_restart not found");

	buf = mmap(0, total * PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	phys = calloc(total, sizeof(*phys));
	loc = calloc(total, sizeof(*loc));
	if (buf == MAP_FAILED || !phys || !loc || mlockall(MCL_CURRENT | MCL_FUTURE))
		die("memory");

	/* where is every page? */
	nonce = (uint32_t)time(0) * 2654435761u ^ getpid();
	for (i = 0; i < total; i++) {
		uint32_t *p = (uint32_t *)(buf + i * PAGE);

		p[0] = nonce; p[1] = ~i; p[2] = i; p[3] = nonce ^ 0x5a5a1234u;
	}
	flush(buf, total * PAGE);
	for (i = 0; i < RAM; i += PAGE) {
		volatile uint32_t *p = (volatile uint32_t *)(mem + i);

		if (p[0] == nonce && p[3] == (nonce ^ 0x5a5a1234u) && p[2] < total && p[1] == ~p[2]) {
			if (phys[p[2]])
				die("page found twice");
			phys[p[2]] = i;
		}
	}
	for (i = 0; i < total; i++)
		if (!phys[i])
			die("page not found");

	/* payload */
	memset(buf, 0, total * PAGE);
	for (i = 0; i < ksize + rsize;) {
		uint8_t *at = i < ksize ? buf + i : buf + kp * PAGE + (i - ksize);
		size_t left = i < ksize ? ksize - i : ksize + rsize - i;
		ssize_t got = read(0, at, left > 65536 ? 65536 : left);

		if (got <= 0)
			die("payload is short");
		i += got;
	}
	flush(buf, total * PAGE);
	{
		uint32_t h = 2166136261u;

		for (i = 0; i < ksize; i += PAGE)
			h = fnv(h, mem + phys[i / PAGE], ksize - i < PAGE ? ksize - i : PAGE);
		if (h != ksum)
			die("kernel checksum");
		h = 2166136261u;
		for (i = 0; i < rsize; i += PAGE)
			h = fnv(h, mem + phys[kp + i / PAGE], rsize - i < PAGE ? rsize - i : PAGE);
		if (h != rsum)
			die("rootfs checksum");
	}

	/* stub and tables go to spare pages that nothing will be moved onto */
	spare_next = n;
#define NEXT_SPARE(v) do { \
		while (spare_next < total && is_target(phys[spare_next], kp, rp)) spare_next++; \
		if (spare_next >= total) die("no safe page left"); \
		(v) = phys[spare_next++]; \
	} while (0)
	NEXT_SPARE(j);
	NEXT_SPARE(first);
	for (i = 0; i < (uint32_t)(stub_end - stub_start); i++)
		((volatile uint32_t *)(mem + j))[i] = stub_start[i];
	((volatile uint32_t *)(mem + j))[stub_table - stub_start] = first | KSEG1;
	old = j;	/* the stub's page */

	/* Every move swaps two pages, so a target that still holds payload is not lost */
	memcpy(loc, phys, total * sizeof(*loc));
	table = first;
	used = 0;
	for (i = 0; i < n; i++) {
		uint32_t dst = i < kp ? KERNEL_AT + i * PAGE : ROOTFS_AT + (i - kp) * PAGE;
		volatile uint32_t *t = (volatile uint32_t *)(mem + table);

		if (loc[i] == dst)
			continue;
		if (used == OPS) {
			uint32_t next;

			NEXT_SPARE(next);
			t[2 * used] = next | KSEG1;
			t[2 * used + 1] = 1;
			table = next;
			used = 0;
			t = (volatile uint32_t *)(mem + table);
		}
		t[2 * used] = loc[i] | KSEG1;
		t[2 * used + 1] = dst | KSEG1;
		used++;
		moves++;
		for (j = i + 1; j < n; j++)
			if (loc[j] == dst) {
				loc[j] = loc[i];
				break;
			}
		loc[i] = dst;
	}
	((volatile uint32_t *)(mem + table))[2 * used] = 0;
	((volatile uint32_t *)(mem + table))[2 * used + 1] = 0;

	printf("payload verified: %u pages, %u moves, stub at 0x%08x, machine_restart at 0x%08x\n",
	       n, moves, old, restart);
	if (!go) {
		printf("check only, nothing was changed\n");
		return 0;
	}
	printf("starting the trial system from RAM\n");
	fflush(stdout);
	sync();
	sleep(1);
	{
		volatile uint32_t *p = (volatile uint32_t *)(mem + (restart & 0x1fffffff));
		uint32_t to = old | KSEG1;

		p[1] = 0x37390000u | (to & 0xffff);	/* ori t9, t9, lo */
		p[2] = 0x03200008u;			/* jr t9 */
		p[3] = 0;
		p[0] = 0x3c190000u | (to >> 16);	/* lui t9, hi */
		(void)p[0];
	}
	flush(buf, total * PAGE);
	syscall(__NR_reboot, 0xfee1dead, 672274793, 0x01234567, 0);
	die("reboot was refused, power-cycle the strip");
	return 1;
}
