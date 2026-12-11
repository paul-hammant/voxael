#include <stdio.h>
#include <stdlib.h>
#include <string.h>

char *voxel_localized_date(int year, int month, int day);
char *voxel_uppercase_utf8(const char *text);

int main(int argc, char **argv) {
    if (argc != 2 && argc != 3) {
        fprintf(stderr, "usage: localized-date EXPECTED [EXPECTED-SECOND-DATE]\n");
        return 2;
    }
    char *upper = voxel_uppercase_utf8("i \xc3\x9f");
    if (!upper || strcmp(upper, "I SS") != 0) {
        fprintf(stderr, "locale-independent uppercase failed: [%s]\n",
                upper ? upper : "null");
        free(upper);
        return 1;
    }
    free(upper);
    char *actual = voxel_localized_date(2026, 12, 10);
    if (!actual) {
        fprintf(stderr, "date formatting failed for the active locale\n");
        return 1;
    }
    int matches = strcmp(actual, argv[1]) == 0;
    if (!matches) fprintf(stderr, "expected [%s], got [%s]\n", argv[1], actual);
    free(actual);
    if (!matches) return 1;
    if (argc == 3) {
        actual = voxel_localized_date(2026, 10, 5);
        if (!actual) {
            fprintf(stderr, "date formatting failed for the second test date\n");
            return 1;
        }
        matches = strcmp(actual, argv[2]) == 0;
        if (!matches) fprintf(stderr, "expected [%s], got [%s]\n", argv[2], actual);
        free(actual);
        if (!matches) return 1;
    }
    if (voxel_localized_date(2026, 2, 30) != NULL) {
        fprintf(stderr, "invalid civil date was accepted\n");
        return 1;
    }
    puts("Localized date names, uppercase UTF-8, spacing, and invalid-date handling passed.");
    return 0;
}
