# Cross-compiles the Windows x64 target on a Linux host: clang and lld-link against Microsoft's CRT
# and Windows SDK, downloaded and laid out by xwin (https://github.com/Jake-Shadle/xwin).
# One-time setup, then the windows-cross preset:
#   cargo install xwin --locked
#   xwin --accept-license --arch x86_64 --cache-dir ~/.cache/xwin \
#       splat --use-winsysroot-style --preserve-ms-arch-notation --output ~/.cache/xwin/sysroot
# XWIN_DIR, as a cache or environment variable, points elsewhere.
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_VERSION 10.0)
set(CMAKE_SYSTEM_PROCESSOR AMD64)

if(NOT XWIN_DIR)
    if(DEFINED ENV{XWIN_DIR})
        set(XWIN_DIR "$ENV{XWIN_DIR}")
    else()
        set(XWIN_DIR "$ENV{HOME}/.cache/xwin/sysroot")
    endif()
endif()
set(XWIN_DIR "${XWIN_DIR}" CACHE PATH "xwin splat output in the /winsysroot layout (VC/Tools/MSVC, Windows Kits/10)")
if(NOT IS_DIRECTORY "${XWIN_DIR}/VC/Tools/MSVC" OR NOT IS_DIRECTORY "${XWIN_DIR}/Windows Kits/10/Lib")
    message(FATAL_ERROR "XWIN_DIR=\"${XWIN_DIR}\" is not an xwin splat made with --use-winsysroot-style "
        "--preserve-ms-arch-notation (see the top of ${CMAKE_CURRENT_LIST_FILE})")
endif()
# try_compile projects re-read this file without the cache
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES XWIN_DIR)
# xwin lays out the release CRT only (no msvcrtd.lib), so CMake's own test programs must not be Debug
set(CMAKE_TRY_COMPILE_CONFIGURATION Release)

# The LLVM folder is the one that holds lld-link: the first on PATH, else the newest /usr/lib/llvm-<version>/bin, where
# Debian and Ubuntu install LLVM without putting it on PATH. Every tool comes from that folder, so a clang of another
# version that is earlier on PATH (Homebrew's, which has no lld-link) is not mixed in. When lld-link is a link, as
# /usr/bin/lld-link is on Debian and Ubuntu, the folder of the file it points to is searched first, for the same reason.
# lld-link, not link.exe: it keeps the recompiled weak functions overridable by the host ones.
file(GLOB XWIN_LLVM_DIRS /usr/lib/llvm-*/bin)
list(SORT XWIN_LLVM_DIRS COMPARE NATURAL ORDER DESCENDING)
find_program(CMAKE_LINKER lld-link PATHS ${XWIN_LLVM_DIRS} REQUIRED)
get_filename_component(XWIN_LLD_LINK "${CMAKE_LINKER}" REALPATH)
get_filename_component(XWIN_LLVM_BIN "${XWIN_LLD_LINK}" DIRECTORY)
get_filename_component(XWIN_LLVM_LINK_BIN "${CMAKE_LINKER}" DIRECTORY)
list(APPEND XWIN_LLVM_BIN "${XWIN_LLVM_LINK_BIN}")
# clang and clang++, the drivers build.bat uses on a Windows PC, not clang-cl: the SDK passes its options in their
# form (-fuse-ld=lld, -Wl,/delayload), and lld-link ignores those when clang-cl hands them over unchanged
find_program(CMAKE_C_COMPILER clang HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
find_program(CMAKE_CXX_COMPILER clang++ HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
find_program(CMAKE_AR llvm-ar HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
find_program(CMAKE_RANLIB llvm-ranlib HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
find_program(CMAKE_RC_COMPILER llvm-rc HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
find_program(CMAKE_MT llvm-mt HINTS ${XWIN_LLVM_BIN} NO_DEFAULT_PATH REQUIRED)
set(CMAKE_C_COMPILER_TARGET x86_64-pc-windows-msvc)
set(CMAKE_CXX_COMPILER_TARGET x86_64-pc-windows-msvc)

# The _INIT forms: CMake appends its own defaults to these, where setting CMAKE_<LANG>_FLAGS itself would replace
# them. clang reads the sysroot option when it compiles and again when it links, and CMake passes these flags to
# both. -march matches the native Windows presets.
set(CMAKE_C_FLAGS_INIT "-Xmicrosoft-windows-sys-root \"${XWIN_DIR}\" -march=x86-64-v2")
set(CMAKE_CXX_FLAGS_INIT "-Xmicrosoft-windows-sys-root \"${XWIN_DIR}\" -march=x86-64-v2")

# CMake preprocesses .rc files without the C flags. Give llvm-rc the newest headers in clang's search order.
file(GLOB XWIN_MSVC_INCLUDES "${XWIN_DIR}/VC/Tools/MSVC/[0-9]*/include")
file(GLOB XWIN_SDK_INCLUDES "${XWIN_DIR}/Windows Kits/10/Include/[0-9]*")
list(SORT XWIN_MSVC_INCLUDES COMPARE NATURAL ORDER DESCENDING)
list(SORT XWIN_SDK_INCLUDES COMPARE NATURAL ORDER DESCENDING)
list(GET XWIN_MSVC_INCLUDES 0 XWIN_MSVC_INCLUDE)
list(GET XWIN_SDK_INCLUDES 0 XWIN_SDK_INCLUDE)
set(CMAKE_RC_FLAGS_INIT "-I \"${XWIN_MSVC_INCLUDE}\"")
foreach(folder ucrt shared um winrt cppwinrt)
    string(APPEND CMAKE_RC_FLAGS_INIT " -I \"${XWIN_SDK_INCLUDE}/${folder}\"")
endforeach()

# headers and libraries come from the Windows sysroot only; programs (the host tools) from this machine
set(CMAKE_FIND_ROOT_PATH "${XWIN_DIR}")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
