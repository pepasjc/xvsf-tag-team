/* ach_create.h: the achievements' file on a memory card (ach.c; XvSF: in the menu's module, xvsf/sync.c, the runtime's room is full) */
/* no file on either card: make one in slot 1, else slot 2 (header with the icon, our block) */
CREATE void create(void) {
	uint8_t buf[BLK_OFF + 0x80] __attribute__((aligned(4)));
	int k, fd = -1;
	for (k = 0; k < 2 && fd < 0; k++) fd = bios_open(path[k], (1 << 16) | 0x200);   /* create, 1 block */
	if (fd < 0) return;
	bios_close(fd);
	memset(buf, 0, sizeof(buf));
	buf[0] = 'S'; buf[1] = 'C'; buf[2] = 0x11; buf[3] = 1;   /* 1 icon frame, 1 block */
	memcpy(buf + 4, ach_file_title, 64);
	memcpy(buf + 0x60, ach_icon, 32 + 128);
	make_block(buf + BLK_OFF);
	fd = bios_open(path[k - 1], 2);
	if (fd >= 0) { bios_write(fd, buf, sizeof(buf)); bios_close(fd); }
}
