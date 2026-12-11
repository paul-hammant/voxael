#ifdef _WIN32
#include <windows.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <wchar.h>

typedef void *RexxAE;
typedef RexxAE (*CreateFn)(const char *);
typedef void (*DestroyFn)(RexxAE);
typedef int32_t (*StepFn)(RexxAE, int32_t);
typedef int32_t (*ReplyValueFn)(RexxAE, const char *, const char *);
typedef const char *(*TextFn)(RexxAE);
typedef int32_t (*LineFn)(RexxAE);
typedef int32_t (*RegisterFn)(RexxAE, const char *, int32_t, int32_t);

typedef struct {
    HMODULE library;
    CreateFn create;
    DestroyFn destroy;
    StepFn step;
    ReplyValueFn reply_value;
    TextFn text;
    TextFn address;
    TextFn error;
    LineFn line;
    LineFn exit_code;
    RegisterFn register_function;
    TextFn function;
    TextFn arguments_json;
} RexxApi;

static RexxApi api;
static int attempted;

static int resolve(RexxApi *out, const wchar_t *path) {
    out->library = LoadLibraryW(path);
    if (!out->library) return 0;
#define REXX_SYM(field, type, name) \
    out->field = (type)GetProcAddress(out->library, name); \
    if (!out->field) goto failed
    REXX_SYM(create, CreateFn, "aether_rexxae_create");
    REXX_SYM(destroy, DestroyFn, "aether_rexxae_destroy");
    REXX_SYM(step, StepFn, "aether_rexxae_step");
    REXX_SYM(reply_value, ReplyValueFn, "aether_rexxae_reply_value");
    REXX_SYM(text, TextFn, "aether_rexxae_text");
    REXX_SYM(address, TextFn, "aether_rexxae_address");
    REXX_SYM(error, TextFn, "aether_rexxae_error");
    REXX_SYM(line, LineFn, "aether_rexxae_line");
    REXX_SYM(exit_code, LineFn, "aether_rexxae_exit_code");
    REXX_SYM(register_function, RegisterFn, "aether_rexxae_register_function");
    REXX_SYM(function, TextFn, "aether_rexxae_function");
    REXX_SYM(arguments_json, TextFn, "aether_rexxae_arguments_json");
#undef REXX_SYM
    return 1;
failed:
    FreeLibrary(out->library);
    ZeroMemory(out, sizeof(*out));
    return 0;
}

static int load_api(void) {
    if (attempted) return api.library != NULL;
    attempted = 1;
    wchar_t path[32768];
    DWORD length = GetModuleFileNameW(NULL, path, (DWORD)(sizeof(path) / sizeof(path[0])));
    if (!length || length >= sizeof(path) / sizeof(path[0])) return 0;
    wchar_t *slash = wcsrchr(path, L'\\');
    wchar_t *forward = wcsrchr(path, L'/');
    if (!slash || (forward && forward > slash)) slash = forward;
    if (!slash) return 0;
    static const wchar_t name[] = L"rexxae.dll";
    size_t prefix = (size_t)(slash + 1 - path);
    size_t name_length = sizeof(name) / sizeof(name[0]);
    if (prefix + name_length > sizeof(path) / sizeof(path[0])) return 0;
    memcpy(path + prefix, name, sizeof(name));
    return resolve(&api, path);
}

void *voxel_rexxae_create(const char *source) {
    return load_api() ? api.create(source) : NULL;
}
void voxel_rexxae_destroy(void *ctx) { if (load_api()) api.destroy(ctx); }
int32_t voxel_rexxae_step(void *ctx, int32_t budget) {
    return load_api() ? api.step(ctx, budget) : -1;
}
int32_t voxel_rexxae_reply_value(void *ctx, const char *value, const char *error) {
    return load_api() ? api.reply_value(ctx, value, error) : -1;
}
const char *voxel_rexxae_text(void *ctx) { return load_api() ? api.text(ctx) : ""; }
const char *voxel_rexxae_address(void *ctx) { return load_api() ? api.address(ctx) : ""; }
const char *voxel_rexxae_error(void *ctx) { return load_api() ? api.error(ctx) : "RexxAE DLL unavailable"; }
int32_t voxel_rexxae_line(void *ctx) { return load_api() ? api.line(ctx) : 0; }
int32_t voxel_rexxae_exit_code(void *ctx) { return load_api() ? api.exit_code(ctx) : 1; }
int32_t voxel_rexxae_register_function(void *ctx, const char *name,
    int32_t minimum, int32_t maximum) {
    return load_api() ? api.register_function(ctx, name, minimum, maximum) : -1;
}
const char *voxel_rexxae_function(void *ctx) { return load_api() ? api.function(ctx) : ""; }
const char *voxel_rexxae_arguments_json(void *ctx) {
    return load_api() ? api.arguments_json(ctx) : "[]";
}
#else
int voxel_rexxae_loader_requires_windows(void) { return 0; }
#endif
