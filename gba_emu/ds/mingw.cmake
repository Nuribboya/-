# 리눅스에서 윈도우용 만들기: cmake -S ds -B build-win -DCMAKE_TOOLCHAIN_FILE=ds/mingw.cmake -DMELONDS=... -DSDL2_DIR=<SDL2>/x86_64-w64-mingw32/lib/cmake/SDL2
# (이 파일의 경로는 절대 경로로 준다)
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc-posix)
set(CMAKE_CXX_COMPILER x86_64-w64-mingw32-g++-posix)
set(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_EXE_LINKER_FLAGS_INIT "-static -mconsole")
