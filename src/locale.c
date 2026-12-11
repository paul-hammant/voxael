#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#else
#define _GNU_SOURCE
#endif
#include <locale.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef _WIN32
#include <windows.h>
#include <wchar.h>

static int weekday_for(int year, int month, int day) {
    static const int offsets[] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
    if (month < 3) year--;
    return (year + year / 4 - year / 100 + year / 400 + offsets[month - 1] + day) % 7;
}

char *voxel_uppercase_utf8(const char *text) {
    wchar_t input[256];
    int length = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, -1,
                                    input, (int)(sizeof(input) / sizeof(input[0])));
    if (length <= 0) return NULL;
    wchar_t expanded[512];
    size_t used = 0;
    for (int i = 0; i < length - 1; i++) {
        if (input[i] == L'\u00df') {
            expanded[used++] = L'S';
            expanded[used++] = L'S';
        } else {
            expanded[used++] = input[i];
        }
    }
    expanded[used] = L'\0';
    wchar_t upper[512];
    length = LCMapStringEx(LOCALE_NAME_INVARIANT, LCMAP_UPPERCASE, expanded, -1,
                           upper, (int)(sizeof(upper) / sizeof(upper[0])),
                           NULL, NULL, 0);
    if (length <= 0 || length > (int)(sizeof(upper) / sizeof(upper[0]))) return NULL;
    int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, upper, -1,
                                    NULL, 0, NULL, NULL);
    if (bytes <= 1) return NULL;
    char *result = (char *)malloc((size_t)bytes);
    if (!result) return NULL;
    if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, upper, -1,
                             result, bytes, NULL, NULL)) {
        free(result);
        return NULL;
    }
    return result;
}

char *voxel_localized_date(int year, int month, int day) {
    static const int month_days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (year < 1601 || year > 9999 || month < 1 || month > 12 || day < 1) return NULL;
    int maximum_day = month_days[month - 1];
    if (month == 2 && ((year % 4 == 0 && year % 100 != 0) || year % 400 == 0)) maximum_day++;
    if (day > maximum_day) return NULL;
    SYSTEMTIME date = {0};
    date.wYear = (WORD)year;
    date.wMonth = (WORD)month;
    date.wDay = (WORD)day;
    date.wDayOfWeek = (WORD)weekday_for(year, month, day);

    wchar_t localized[128];
    int length = GetDateFormatEx(LOCALE_NAME_USER_DEFAULT, 0, &date,
                                 L"ddd  d  MMM", localized,
                                 (int)(sizeof(localized) / sizeof(localized[0])), NULL);
    if (length <= 1) return NULL;
    int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, localized, -1,
                                    NULL, 0, NULL, NULL);
    if (bytes <= 1) return NULL;
    char *formatted = (char *)malloc((size_t)bytes);
    if (!formatted) return NULL;
    if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, localized, -1,
                             formatted, bytes, NULL, NULL)) {
        free(formatted);
        return NULL;
    }
    char *result = voxel_uppercase_utf8(formatted);
    free(formatted);
    return result;
}

#else
#include <wchar.h>
#include <wctype.h>
#ifdef __APPLE__
#include <xlocale.h>
#endif

static int weekday_for(int year, int month, int day) {
    static const int offsets[] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
    if (month < 3) year--;
    return (year + year / 4 - year / 100 + year / 400 + offsets[month - 1] + day) % 7;
}

static int append_utf8(char *output, size_t capacity, size_t *used, uint32_t codepoint) {
    unsigned char bytes[4];
    size_t count;
    if (codepoint <= 0x7f) {
        bytes[0] = (unsigned char)codepoint;
        count = 1;
    } else if (codepoint <= 0x7ff) {
        bytes[0] = (unsigned char)(0xc0 | (codepoint >> 6));
        bytes[1] = (unsigned char)(0x80 | (codepoint & 0x3f));
        count = 2;
    } else if (codepoint <= 0xffff && (codepoint < 0xd800 || codepoint > 0xdfff)) {
        bytes[0] = (unsigned char)(0xe0 | (codepoint >> 12));
        bytes[1] = (unsigned char)(0x80 | ((codepoint >> 6) & 0x3f));
        bytes[2] = (unsigned char)(0x80 | (codepoint & 0x3f));
        count = 3;
    } else if (codepoint <= 0x10ffff) {
        bytes[0] = (unsigned char)(0xf0 | (codepoint >> 18));
        bytes[1] = (unsigned char)(0x80 | ((codepoint >> 12) & 0x3f));
        bytes[2] = (unsigned char)(0x80 | ((codepoint >> 6) & 0x3f));
        bytes[3] = (unsigned char)(0x80 | (codepoint & 0x3f));
        count = 4;
    } else {
        return 0;
    }
    if (*used + count + 1 > capacity) return 0;
    memcpy(output + *used, bytes, count);
    *used += count;
    return 1;
}

char *voxel_uppercase_utf8(const char *text) {
    locale_t locale = newlocale(LC_CTYPE_MASK, "", (locale_t)0);
    if (!locale) return NULL;
    locale_t invariant = newlocale(LC_CTYPE_MASK, "C.UTF-8", (locale_t)0);
    if (!invariant) invariant = newlocale(LC_CTYPE_MASK, "C.utf8", (locale_t)0);

    char *result = (char *)malloc(512);
    if (!result) {
        if (invariant) freelocale(invariant);
        freelocale(locale);
        return NULL;
    }
    size_t input = 0, output = 0, raw_length = strlen(text);
    int valid = 1;
    while (input < raw_length) {
        const unsigned char *bytes = (const unsigned char *)text;
        uint32_t character = bytes[input++];
        uint32_t minimum = 0;
        int trailing = 0;
        if (character <= 0x7f) {
            // ASCII is already decoded.
        } else if (character >= 0xc2 && character <= 0xdf) {
            character &= 0x1f;
            minimum = 0x80;
            trailing = 1;
        } else if (character >= 0xe0 && character <= 0xef) {
            character &= 0x0f;
            minimum = 0x800;
            trailing = 2;
        } else if (character >= 0xf0 && character <= 0xf4) {
            character &= 0x07;
            minimum = 0x10000;
            trailing = 3;
        } else {
            valid = 0;
            break;
        }
        if ((size_t)trailing > raw_length - input) {
            valid = 0;
            break;
        }
        for (int i = 0; i < trailing; i++) {
            unsigned char continuation = bytes[input++];
            if ((continuation & 0xc0) != 0x80) {
                valid = 0;
                break;
            }
            character = (character << 6) | (continuation & 0x3f);
        }
        if (!valid || character < minimum || character > 0x10ffff ||
            (character >= 0xd800 && character <= 0xdfff)) {
            valid = 0;
            break;
        }
        if (character == 0x00df) {
            if (!append_utf8(result, 512, &output, 'S') ||
                !append_utf8(result, 512, &output, 'S')) valid = 0;
        } else {
            uint32_t upper = character == 'i' ? 'I' : (uint32_t)towupper_l(
                (wint_t)character, invariant ? invariant : locale);
            if (!append_utf8(result, 512, &output, upper)) valid = 0;
        }
        if (!valid) break;
    }
    if (invariant) freelocale(invariant);
    freelocale(locale);
    if (!valid) {
        free(result);
        return NULL;
    }
    result[output] = '\0';
    return result;
}

char *voxel_localized_date(int year, int month, int day) {
    static const int month_days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (year < 1 || year > 9999 || month < 1 || month > 12 || day < 1) return NULL;
    int maximum_day = month_days[month - 1];
    if (month == 2 && ((year % 4 == 0 && year % 100 != 0) || year % 400 == 0)) maximum_day++;
    if (day > maximum_day) return NULL;

    locale_t locale = newlocale(LC_ALL_MASK, "", (locale_t)0);
    if (!locale) return NULL;
    struct tm date = {0};
    date.tm_year = year - 1900;
    date.tm_mon = month - 1;
    date.tm_mday = day;
    date.tm_wday = weekday_for(year, month, day);

    char weekday[128], month_name[128], raw[384];
    size_t weekday_size = strftime_l(weekday, sizeof(weekday), "%a", &date, locale);
    size_t month_size = strftime_l(month_name, sizeof(month_name), "%b", &date, locale);
    if (!weekday_size || !month_size) {
        freelocale(locale);
        return NULL;
    }
    int raw_size = snprintf(raw, sizeof(raw), "%s  %d  %s", weekday, day, month_name);
    if (raw_size < 0 || (size_t)raw_size >= sizeof(raw)) {
        freelocale(locale);
        return NULL;
    }

    char *result = voxel_uppercase_utf8(raw);
    freelocale(locale);
    return result;
}
#endif
