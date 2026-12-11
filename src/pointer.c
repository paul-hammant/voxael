#include <stdint.h>

#ifdef _WIN32
#include <windows.h>

extern void *aether_ui_get_widget(int handle);
#endif

/* Win32 Aether UI stores its canvas hover callback without dispatching it. */
intptr_t voxel_canvas_pointer(intptr_t handle, double *x, double *y) {
#ifdef _WIN32
    HWND canvas = (HWND)aether_ui_get_widget((int)handle);
    POINT point;
    if (!canvas || !GetCursorPos(&point) || WindowFromPoint(point) != canvas ||
        !ScreenToClient(canvas, &point)) {
        return 0;
    }
    *x = point.x;
    *y = point.y;
    return 1;
#else
    (void)handle;
    (void)x;
    (void)y;
    return -1;
#endif
}
