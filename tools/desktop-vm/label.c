/* Apply the image's own SELinux file contexts to a fresh, offline ext4 image.
 * mke2fs -d cannot set these from the OCI tar stream. No mount or host policy. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <ext2fs/ext2fs.h>
#include <selinux/selinux.h>
#include <selinux/label.h>

static struct selabel_handle *labels;
static ext2_filsys fs;
static unsigned char *seen;
static unsigned long count;

static void check(errcode_t err, const char *path) {
    if (err) {
        fprintf(stderr, "%s: ext2fs error %ld\n", path, (long)err);
        exit(1);
    }
}

static void visit(ext2_ino_t ino, const char *path);

static int member(ext2_ino_t ino, int entry, struct ext2_dir_entry *de,
                  int offset, int blocksize, char *buf, void *parent) {
    if (entry == DIRENT_DOT_FILE || entry == DIRENT_DOT_DOT_FILE || !de->inode)
        return 0;
    char path[4096];
    int n = snprintf(path, sizeof(path), "%s/%.*s", (char *)parent,
                     ext2fs_dirent_name_len(de), de->name);
    if (n < 0 || (size_t)n >= sizeof(path))
        exit(2);
    visit(de->inode, path);
    return 0;
}

static void visit(ext2_ino_t ino, const char *path) {
    if (ino > fs->super->s_inodes_count)
        exit(3);
    if (seen[ino])
        return;
    seen[ino] = 1;
    struct ext2_inode inode;
    check(ext2fs_read_inode(fs, ino, &inode), path);
    char *label = NULL;
    if (selabel_lookup_raw(labels, &label, *path ? path : "/", inode.i_mode) == 0) {
        struct ext2_xattr_handle *attrs = NULL;
        check(ext2fs_xattrs_open(fs, ino, &attrs), path);
        check(ext2fs_xattrs_read(attrs), path);
        check(ext2fs_xattr_set(attrs, "security.selinux", label, strlen(label)+1), path);
        check(ext2fs_xattrs_close(&attrs), path);
        freecon(label);
        count++;
    } else {
        fprintf(stderr, "Unmapped path %s\n", path);
        exit(4);
    }
    if (S_ISDIR(inode.i_mode))
        check(ext2fs_dir_iterate2(fs, ino, 0, NULL, member, (void *)path), path);
}

int main(void) {
    struct stat st;
    if (!geteuid() || lstat("base.raw", &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1)
        return 1;
    struct selinux_opt opt[] = { {SELABEL_OPT_PATH, "file_contexts"} };
    labels = selabel_open(SELABEL_CTX_FILE, opt, 1);
    if (!labels) {
        perror("file_contexts");
        return 2;
    }
    check(ext2fs_open("base.raw", EXT2_FLAG_64BITS | EXT2_FLAG_RW, 0, 0,
                      unix_io_manager, &fs), "base.raw");
    check(ext2fs_read_bitmaps(fs), "bitmaps");
    seen = calloc((size_t)fs->super->s_inodes_count+1, 1);
    if (!seen)
        return 3;
    visit(EXT2_ROOT_INO, "");
    check(ext2fs_close(fs), "close");
    printf("Labeled %lu inodes\n", count);
    selabel_close(labels);
    free(seen);
}
