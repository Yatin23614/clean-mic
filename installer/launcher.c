/* CleanMic.exe: starts the app with the Python that is installed next to it. A second start shows the open window. */
#include <windows.h>

typedef int (*PyMain)(int, wchar_t **);

static int fail(const wchar_t *text) {
    MessageBoxW(NULL, text, L"Clean Mic", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE self, HINSTANCE unused, PWSTR command, int show) {
    static wchar_t exe[32768], folder[32768], library[32768];

    /* The installer looks for this name too, so it never replaces files that are in use. */
    CreateMutexW(NULL, FALSE, L"Local\\CleanMicRunning");
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        HWND open = FindWindowW(NULL, L"Clean Mic");
        if (open) {
            ShowWindow(open, SW_RESTORE);
            SetForegroundWindow(open);
        }
        return 0;
    }

    DWORD length = GetModuleFileNameW(NULL, exe, 32768);
    if (!length || length >= 32700) return fail(L"Clean Mic is installed in a folder it can't use.");
    lstrcpyW(folder, exe);
    while (length && folder[length - 1] != L'\\') length--;
    folder[length] = 0;
    SetCurrentDirectoryW(folder);
    lstrcpyW(library, folder);
    lstrcatW(library, L"python312.dll");

    /* There is no console; leftover handles from whoever started us would stop Python from starting. */
    SetStdHandle(STD_INPUT_HANDLE, NULL);
    SetStdHandle(STD_OUTPUT_HANDLE, NULL);
    SetStdHandle(STD_ERROR_HANDLE, NULL);

    HMODULE python = LoadLibraryExW(library, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    PyMain run = python ? (PyMain)(void *)GetProcAddress(python, "Py_Main") : NULL;
    if (!run) return fail(L"Some of Clean Mic's files are missing. Please install it again.");

    wchar_t *arguments[] = {exe, L"-m", L"clean_mic", NULL};
    int code = run(3, arguments);
    if (code != 0 && code != 3) /* 3: the app has already explained the problem */
        return fail(L"Clean Mic couldn't start. Please install it again.\n\nIf that doesn't help, install the latest "
                    L"Windows updates.");
    return code;
}
