# SPDX-License-Identifier: GPL-2.0-or-later
# Runs uncached, from a page that is never a target. Everything of the old kernel is lost here.
	.set	noreorder
	.set	noat
	.set	mips32r2
	.section .rodata
	.align	2
	.globl	stub_start
	.globl	stub_table
	.globl	stub_end
stub_start:
	mtc0	$0, $12			# interrupts off
	ehb
	bal	1f
	nop
stub_table:
	.word	0			# first table, filled in by ramboot
1:	lw	$16, 0($31)

	# write all dirty lines back to RAM and drop them: 32 KiB data cache
	lui	$8, 0x8000
	ori	$9, $8, 0x8000
2:	cache	0x01, 0($8)
	addiu	$8, $8, 32
	bne	$8, $9, 2b
	nop
	sync

	# watchdog to its longest period (about 20 s): a start that hangs before the new kernel takes
	# over returns to the stock system by itself; then hold Wi-Fi, Ethernet and USB in reset so that no DMA hits the new image
	lui	$17, 0xb806
	li	$8, -1
	sw	$8, 12($17)
	li	$8, 3
	sw	$8, 8($17)
	lw	$8, 8($17)
	lw	$18, 0x1c($17)
	li	$9, 0x00002a20		# GE1 MAC, WMAC, GE0 MAC, USB host
	or	$8, $18, $9
	sw	$8, 0x1c($17)
	lw	$8, 0x1c($17)

3:	lw	$8, 0($16)		# source, or the next table when the target is 1
	lw	$9, 4($16)
	beqz	$8, 6f
	addiu	$16, $16, 8
	li	$10, 1
	beq	$9, $10, 5f
	addiu	$11, $8, 4096
4:	lw	$12, 0($8)
	lw	$13, 0($9)
	sw	$12, 0($9)
	sw	$13, 0($8)
	addiu	$8, $8, 4
	bne	$8, $11, 4b
	addiu	$9, $9, 4
	b	3b
	nop
5:	b	3b
	move	$16, $8

	# Wi-Fi out of reset, Ethernet and USB as well: the new kernel resets them again itself
6:	lui	$8, 0x0010
7:	bnez	$8, 7b
	addiu	$8, $8, -1
	li	$9, 0xffffd5df
	and	$8, $18, $9
	sw	$8, 0x1c($17)
	lw	$8, 0x1c($17)
	lui	$8, 0x0010
8:	bnez	$8, 8b
	addiu	$8, $8, -1

	# 64 KiB instruction cache
	lui	$8, 0x8000
	lui	$9, 0x8001
9:	cache	0x00, 0($8)
	addiu	$8, $8, 32
	bne	$8, $9, 9b
	nop
	ehb
	move	$4, $0
	move	$5, $0
	move	$6, $0
	move	$7, $0
	lui	$25, 0x8180
	jr	$25
	nop
stub_end:
